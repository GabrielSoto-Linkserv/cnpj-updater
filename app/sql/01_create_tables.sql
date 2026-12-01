-- =============================================================================
-- 01_create_tables.sql
-- Azure SQL (T-SQL) — heap tables for BCP + IBGE/CNAE/UASG with PKs where small
-- Large Receita tables: NO PK / indexes / FKs at create time
-- =============================================================================

-- -----------------------------------------------------------------------------
-- RECEITA (heaps — PKs/indexes added in 02_post_upload_receita.sql)
-- -----------------------------------------------------------------------------

IF OBJECT_ID('empresas', 'U') IS NULL
CREATE TABLE empresas (
    cnpj_basico NVARCHAR(8) NOT NULL,
    razao_social NVARCHAR(300),
    natureza_juridica NVARCHAR(4),
    qualificacao_responsavel NVARCHAR(2),
    capital_social DECIMAL(18, 2),
    porte_empresa NVARCHAR(2),
    ente_federativo_responsavel NVARCHAR(100)
);

IF OBJECT_ID('estabelecimento', 'U') IS NULL
CREATE TABLE estabelecimento (
    cnpj_basico NVARCHAR(8) NOT NULL,
    cnpj_ordem NVARCHAR(4),
    cnpj_dv NVARCHAR(2),
    matriz_filial NVARCHAR(1),
    nome_fantasia NVARCHAR(300),
    situacao_cadastral NVARCHAR(2),
    data_situacao_cadastral NVARCHAR(8),
    motivo_situacao_cadastral NVARCHAR(2),
    nome_cidade_exterior NVARCHAR(200),
    pais NVARCHAR(3),
    data_inicio_atividades NVARCHAR(8),
    cnae_fiscal NVARCHAR(7),
    cnae_fiscal_secundaria NVARCHAR(4000),
    tipo_logradouro NVARCHAR(100),
    logradouro NVARCHAR(300),
    numero NVARCHAR(20),
    complemento NVARCHAR(400),
    bairro NVARCHAR(200),
    cep NVARCHAR(8),
    uf NVARCHAR(2),
    municipio NVARCHAR(4),
    ddd1 NVARCHAR(4),
    telefone1 NVARCHAR(20),
    ddd2 NVARCHAR(4),
    telefone2 NVARCHAR(20),
    ddd_fax NVARCHAR(4),
    fax NVARCHAR(20),
    correio_eletronico NVARCHAR(320),
    situacao_especial NVARCHAR(200),
    data_situacao_especial NVARCHAR(16)
    -- cnpj computed column added post-BCP in 02_post_upload_receita.sql
);

IF OBJECT_ID('socios_original', 'U') IS NULL
CREATE TABLE socios_original (
    cnpj_basico NVARCHAR(8),
    identificador_de_socio NVARCHAR(1),
    nome_socio NVARCHAR(200),
    cnpj_cpf_socio NVARCHAR(14),
    qualificacao_socio NVARCHAR(2),
    data_entrada_sociedade NVARCHAR(8),
    pais NVARCHAR(3),
    representante_legal NVARCHAR(11),
    nome_representante NVARCHAR(200),
    qualificacao_representante_legal NVARCHAR(2),
    faixa_etaria NVARCHAR(1)
);

IF OBJECT_ID('simples', 'U') IS NULL
CREATE TABLE simples (
    cnpj_basico NVARCHAR(8) NOT NULL,
    opcao_simples NVARCHAR(1),
    data_opcao_simples NVARCHAR(8),
    data_exclusao_simples NVARCHAR(8),
    opcao_mei NVARCHAR(1),
    data_opcao_mei NVARCHAR(8),
    data_exclusao_mei NVARCHAR(8)
);

-- Lookup heaps (PKs added post-BCP)
IF OBJECT_ID('cnae', 'U') IS NULL
CREATE TABLE cnae (
    codigo NVARCHAR(7) NOT NULL,
    descricao NVARCHAR(200)
);

IF OBJECT_ID('motivo', 'U') IS NULL
CREATE TABLE motivo (
    codigo NVARCHAR(2) NOT NULL,
    descricao NVARCHAR(200)
);

-- TOM municipio code = 4 digits
IF OBJECT_ID('municipio', 'U') IS NULL
CREATE TABLE municipio (
    codigo NVARCHAR(4) NOT NULL,
    descricao NVARCHAR(200)
);

-- ONE definition only (legado had a duplicate)
IF OBJECT_ID('natureza_juridica', 'U') IS NULL
CREATE TABLE natureza_juridica (
    codigo NVARCHAR(4) NOT NULL,
    descricao NVARCHAR(200)
);

IF OBJECT_ID('pais', 'U') IS NULL
CREATE TABLE pais (
    codigo NVARCHAR(3) NOT NULL,
    descricao NVARCHAR(200)
);

IF OBJECT_ID('qualificacao_socio', 'U') IS NULL
CREATE TABLE qualificacao_socio (
    codigo NVARCHAR(2) NOT NULL,
    descricao NVARCHAR(200)
);

IF OBJECT_ID('porte_empresa', 'U') IS NULL
CREATE TABLE porte_empresa (
    codigo NVARCHAR(2) NOT NULL,
    descricao NVARCHAR(50)
);
GO

-- Align legacy VARCHAR(2) codigo to NVARCHAR(2); drop PK/indexes first
IF OBJECT_ID('porte_empresa', 'U') IS NOT NULL
   AND EXISTS (
       SELECT 1
       FROM INFORMATION_SCHEMA.COLUMNS
       WHERE TABLE_SCHEMA = 'dbo'
         AND TABLE_NAME = 'porte_empresa'
         AND COLUMN_NAME = 'codigo'
         AND DATA_TYPE = 'varchar'
   )
BEGIN
    DECLARE @sql_porte nvarchar(max);

    -- Unique constraints on codigo (not plain indexes)
    SET @sql_porte = N'';
    SELECT @sql_porte = @sql_porte
        + N'ALTER TABLE dbo.porte_empresa DROP CONSTRAINT '
        + QUOTENAME(kc.name) + N';'
    FROM sys.key_constraints kc
    WHERE kc.parent_object_id = OBJECT_ID('dbo.porte_empresa')
      AND kc.type IN ('PK', 'UQ');
    IF LEN(@sql_porte) > 0
        EXEC sp_executesql @sql_porte;

    -- Non-constraint indexes that include codigo
    SET @sql_porte = N'';
    SELECT @sql_porte = @sql_porte
        + N'DROP INDEX '
        + QUOTENAME(i.name)
        + N' ON dbo.porte_empresa;'
    FROM sys.indexes i
    WHERE i.object_id = OBJECT_ID('dbo.porte_empresa')
      AND i.is_primary_key = 0
      AND i.is_unique_constraint = 0
      AND i.is_hypothetical = 0
      AND i.name IS NOT NULL
      AND EXISTS (
          SELECT 1
          FROM sys.index_columns ic
          INNER JOIN sys.columns c
              ON c.object_id = ic.object_id AND c.column_id = ic.column_id
          WHERE ic.object_id = i.object_id
            AND ic.index_id = i.index_id
            AND c.name = 'codigo'
      );
    IF LEN(@sql_porte) > 0
        EXEC sp_executesql @sql_porte;

    ALTER TABLE dbo.porte_empresa ALTER COLUMN codigo NVARCHAR(2) NOT NULL;

    IF NOT EXISTS (
        SELECT 1 FROM sys.key_constraints
        WHERE parent_object_id = OBJECT_ID('dbo.porte_empresa') AND type = 'PK'
    )
        ALTER TABLE dbo.porte_empresa
            ADD CONSTRAINT PK_porte_empresa PRIMARY KEY (codigo);
END
GO

IF OBJECT_ID('matriz_filial', 'U') IS NULL
CREATE TABLE matriz_filial (
    codigo NVARCHAR(2) NOT NULL,
    descricao NVARCHAR(100)
);
GO

IF OBJECT_ID('matriz_filial', 'U') IS NOT NULL
   AND EXISTS (
       SELECT 1
       FROM INFORMATION_SCHEMA.COLUMNS
       WHERE TABLE_SCHEMA = 'dbo'
         AND TABLE_NAME = 'matriz_filial'
         AND COLUMN_NAME = 'codigo'
         AND DATA_TYPE = 'varchar'
   )
BEGIN
    DECLARE @sql_matriz nvarchar(max);

    SET @sql_matriz = N'';
    SELECT @sql_matriz = @sql_matriz
        + N'ALTER TABLE dbo.matriz_filial DROP CONSTRAINT '
        + QUOTENAME(kc.name) + N';'
    FROM sys.key_constraints kc
    WHERE kc.parent_object_id = OBJECT_ID('dbo.matriz_filial')
      AND kc.type IN ('PK', 'UQ');
    IF LEN(@sql_matriz) > 0
        EXEC sp_executesql @sql_matriz;

    SET @sql_matriz = N'';
    SELECT @sql_matriz = @sql_matriz
        + N'DROP INDEX '
        + QUOTENAME(i.name)
        + N' ON dbo.matriz_filial;'
    FROM sys.indexes i
    WHERE i.object_id = OBJECT_ID('dbo.matriz_filial')
      AND i.is_primary_key = 0
      AND i.is_unique_constraint = 0
      AND i.is_hypothetical = 0
      AND i.name IS NOT NULL
      AND EXISTS (
          SELECT 1
          FROM sys.index_columns ic
          INNER JOIN sys.columns c
              ON c.object_id = ic.object_id AND c.column_id = ic.column_id
          WHERE ic.object_id = i.object_id
            AND ic.index_id = i.index_id
            AND c.name = 'codigo'
      );
    IF LEN(@sql_matriz) > 0
        EXEC sp_executesql @sql_matriz;

    ALTER TABLE dbo.matriz_filial ALTER COLUMN codigo NVARCHAR(2) NOT NULL;

    IF NOT EXISTS (
        SELECT 1 FROM sys.key_constraints
        WHERE parent_object_id = OBJECT_ID('dbo.matriz_filial') AND type = 'PK'
    )
        ALTER TABLE dbo.matriz_filial
            ADD CONSTRAINT PK_matriz_filial PRIMARY KEY (codigo);
END
GO

-- Heap loaded from locally expanded estabelecimento_cnae.csv (format version 2).
IF OBJECT_ID('estabelecimento_cnae', 'U') IS NULL
CREATE TABLE estabelecimento_cnae (
    cnpj NVARCHAR(14) NOT NULL,
    codigo_cnae NVARCHAR(7) NOT NULL,
    is_primario BIT NOT NULL
);

-- -----------------------------------------------------------------------------
-- IBGE (small; PKs/FKs OK at create time)
-- -----------------------------------------------------------------------------

IF OBJECT_ID('pais_ibge', 'U') IS NULL
CREATE TABLE pais_ibge (
    codigo_ibge VARCHAR(3) PRIMARY KEY,
    nome VARCHAR(100) NOT NULL
);

IF OBJECT_ID('macrorregioes_ibge', 'U') IS NULL
CREATE TABLE macrorregioes_ibge (
    codigo_ibge VARCHAR(1) PRIMARY KEY,
    nome VARCHAR(100) NOT NULL,
    codigo_pais VARCHAR(3),
    FOREIGN KEY (codigo_pais) REFERENCES pais_ibge(codigo_ibge)
);

IF OBJECT_ID('uf_ibge', 'U') IS NULL
CREATE TABLE uf_ibge (
    codigo_ibge VARCHAR(2) PRIMARY KEY NOT NULL,
    nome VARCHAR(100) NOT NULL,
    sigla VARCHAR(2) NOT NULL UNIQUE,
    codigo_macro VARCHAR(1),
    FOREIGN KEY (codigo_macro) REFERENCES macrorregioes_ibge(codigo_ibge)
);

-- Região intermediária (RGINT) — modelo vigente, código 4
IF OBJECT_ID('regioes_intermediarias_ibge', 'U') IS NULL
CREATE TABLE regioes_intermediarias_ibge (
    codigo_ibge VARCHAR(4) PRIMARY KEY,
    nome VARCHAR(100) NOT NULL,
    codigo_uf VARCHAR(2),
    FOREIGN KEY (codigo_uf) REFERENCES uf_ibge(codigo_ibge)
);

-- Mesorregião — modelo legado, código 4 (tabela distinta da intermediária)
IF OBJECT_ID('mesorregioes_ibge', 'U') IS NULL
CREATE TABLE mesorregioes_ibge (
    codigo_ibge VARCHAR(4) PRIMARY KEY NOT NULL,
    nome VARCHAR(100) NOT NULL,
    codigo_uf VARCHAR(2),
    FOREIGN KEY (codigo_uf) REFERENCES uf_ibge(codigo_ibge)
);

-- Microrregião — modelo legado, código 5
IF OBJECT_ID('microrregioes_ibge', 'U') IS NULL
CREATE TABLE microrregioes_ibge (
    codigo_ibge VARCHAR(5) PRIMARY KEY NOT NULL,
    nome VARCHAR(100) NOT NULL,
    codigo_uf VARCHAR(2),
    codigo_meso VARCHAR(4),
    FOREIGN KEY (codigo_uf) REFERENCES uf_ibge(codigo_ibge),
    FOREIGN KEY (codigo_meso) REFERENCES mesorregioes_ibge(codigo_ibge)
);

-- Região imediata (RGI) — modelo vigente, código 6
IF OBJECT_ID('regioes_imediatas_ibge', 'U') IS NULL
CREATE TABLE regioes_imediatas_ibge (
    codigo_ibge VARCHAR(6) PRIMARY KEY NOT NULL,
    nome VARCHAR(100) NOT NULL,
    codigo_intermediaria VARCHAR(4),
    FOREIGN KEY (codigo_intermediaria) REFERENCES regioes_intermediarias_ibge(codigo_ibge)
);

IF OBJECT_ID('municipios_ibge', 'U') IS NULL
CREATE TABLE municipios_ibge (
    codigo_ibge VARCHAR(7) PRIMARY KEY NOT NULL,
    nome VARCHAR(100) NOT NULL,
    codigo_tom VARCHAR(5),
    codigo_tse VARCHAR(6),
    codigo_meso VARCHAR(4),
    codigo_micro VARCHAR(5),
    codigo_imediata VARCHAR(6),
    codigo_rgint VARCHAR(4) NULL,
    prefeito VARCHAR(255),
    partido VARCHAR(100),
    populacao INT,
    pib DECIMAL(19, 4),
    latitude DECIMAL(10, 7) NULL,
    longitude DECIMAL(10, 7) NULL,
    FOREIGN KEY (codigo_meso) REFERENCES mesorregioes_ibge(codigo_ibge),
    FOREIGN KEY (codigo_micro) REFERENCES microrregioes_ibge(codigo_ibge),
    FOREIGN KEY (codigo_imediata) REFERENCES regioes_imediatas_ibge(codigo_ibge),
    FOREIGN KEY (codigo_rgint) REFERENCES regioes_intermediarias_ibge(codigo_ibge)
);

IF OBJECT_ID('municipios_alteracoes', 'U') IS NULL
CREATE TABLE municipios_alteracoes (
    codigo_ibge VARCHAR(7) PRIMARY KEY NOT NULL,
    nome_anterior VARCHAR(100) NOT NULL,
    nome_atual VARCHAR(100) NOT NULL,
    FOREIGN KEY (codigo_ibge) REFERENCES municipios_ibge(codigo_ibge)
);

IF OBJECT_ID('localidades_ibge', 'U') IS NULL
CREATE TABLE localidades_ibge (
    cd_localidade VARCHAR(15) PRIMARY KEY,
    nome VARCHAR(150) NOT NULL,
    categoria VARCHAR(50),
    subcategoria VARCHAR(100),
    codigo_municipio VARCHAR(7) NOT NULL,
    latitude DECIMAL(10, 7),
    longitude DECIMAL(10, 7),
    FOREIGN KEY (codigo_municipio) REFERENCES municipios_ibge(codigo_ibge)
);
GO

-- -----------------------------------------------------------------------------
-- Idempotent ALTERs for DBs created before the four-geography model
-- -----------------------------------------------------------------------------

IF COL_LENGTH('dbo.municipios_ibge', 'codigo_meso') IS NULL
    ALTER TABLE dbo.municipios_ibge ADD codigo_meso VARCHAR(4) NULL;

IF COL_LENGTH('dbo.municipios_ibge', 'codigo_imediata') IS NULL
    ALTER TABLE dbo.municipios_ibge ADD codigo_imediata VARCHAR(6) NULL;

IF COL_LENGTH('dbo.microrregioes_ibge', 'codigo_meso') IS NULL
    ALTER TABLE dbo.microrregioes_ibge ADD codigo_meso VARCHAR(4) NULL;
GO

-- Shrink microrregiao PK / municipio.codigo_micro from VARCHAR(6) (imediata)
-- to VARCHAR(5) (true microrregião). Wrong 6-digit values are cleared.
DECLARE @sql nvarchar(max);
DECLARE @micro_len int;

SELECT @micro_len = CHARACTER_MAXIMUM_LENGTH
FROM INFORMATION_SCHEMA.COLUMNS
WHERE TABLE_SCHEMA = 'dbo'
  AND TABLE_NAME = 'microrregioes_ibge'
  AND COLUMN_NAME = 'codigo_ibge';

IF @micro_len IS NOT NULL AND @micro_len > 5
BEGIN
    -- Drop FKs that reference microrregioes_ibge
    SET @sql = N'';
    SELECT @sql = @sql
        + N'ALTER TABLE '
        + QUOTENAME(OBJECT_SCHEMA_NAME(fk.parent_object_id))
        + N'.' + QUOTENAME(OBJECT_NAME(fk.parent_object_id))
        + N' DROP CONSTRAINT ' + QUOTENAME(fk.name) + N';'
    FROM sys.foreign_keys fk
    WHERE fk.referenced_object_id = OBJECT_ID('dbo.microrregioes_ibge');
    IF LEN(@sql) > 0
        EXEC sp_executesql @sql;

    -- Drop non-PK / non-UQ indexes on municipios_ibge.codigo_micro
    SET @sql = N'';
    SELECT @sql = @sql
        + N'DROP INDEX ' + QUOTENAME(i.name)
        + N' ON dbo.municipios_ibge;'
    FROM sys.indexes i
    WHERE i.object_id = OBJECT_ID('dbo.municipios_ibge')
      AND i.is_primary_key = 0
      AND i.is_unique_constraint = 0
      AND i.is_hypothetical = 0
      AND i.name IS NOT NULL
      AND EXISTS (
          SELECT 1
          FROM sys.index_columns ic
          INNER JOIN sys.columns c
              ON c.object_id = ic.object_id AND c.column_id = ic.column_id
          WHERE ic.object_id = i.object_id
            AND ic.index_id = i.index_id
            AND c.name = 'codigo_micro'
      );
    IF LEN(@sql) > 0
        EXEC sp_executesql @sql;

    -- Drop non-PK / non-UQ indexes on microrregioes_ibge.codigo_ibge
    SET @sql = N'';
    SELECT @sql = @sql
        + N'DROP INDEX ' + QUOTENAME(i.name)
        + N' ON dbo.microrregioes_ibge;'
    FROM sys.indexes i
    WHERE i.object_id = OBJECT_ID('dbo.microrregioes_ibge')
      AND i.is_primary_key = 0
      AND i.is_unique_constraint = 0
      AND i.is_hypothetical = 0
      AND i.name IS NOT NULL
      AND EXISTS (
          SELECT 1
          FROM sys.index_columns ic
          INNER JOIN sys.columns c
              ON c.object_id = ic.object_id AND c.column_id = ic.column_id
          WHERE ic.object_id = i.object_id
            AND ic.index_id = i.index_id
            AND c.name = 'codigo_ibge'
      );
    IF LEN(@sql) > 0
        EXEC sp_executesql @sql;

    SET @sql = N'';
    SELECT @sql = @sql
        + N'ALTER TABLE dbo.microrregioes_ibge DROP CONSTRAINT '
        + QUOTENAME(kc.name) + N';'
    FROM sys.key_constraints kc
    WHERE kc.parent_object_id = OBJECT_ID('dbo.microrregioes_ibge')
      AND kc.type IN ('PK', 'UQ');
    IF LEN(@sql) > 0
        EXEC sp_executesql @sql;

    UPDATE dbo.municipios_ibge SET codigo_micro = NULL;
    DELETE FROM dbo.microrregioes_ibge;

    ALTER TABLE dbo.microrregioes_ibge ALTER COLUMN codigo_ibge VARCHAR(5) NOT NULL;
    ALTER TABLE dbo.municipios_ibge ALTER COLUMN codigo_micro VARCHAR(5) NULL;

    ALTER TABLE dbo.microrregioes_ibge
        ADD CONSTRAINT PK_microrregioes_ibge PRIMARY KEY (codigo_ibge);
END
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.foreign_keys
    WHERE parent_object_id = OBJECT_ID('dbo.microrregioes_ibge')
      AND referenced_object_id = OBJECT_ID('dbo.mesorregioes_ibge')
)
    ALTER TABLE dbo.microrregioes_ibge
        ADD CONSTRAINT FK_microrregioes_ibge_meso
        FOREIGN KEY (codigo_meso) REFERENCES dbo.mesorregioes_ibge(codigo_ibge);

IF NOT EXISTS (
    SELECT 1 FROM sys.foreign_keys
    WHERE parent_object_id = OBJECT_ID('dbo.regioes_imediatas_ibge')
      AND referenced_object_id = OBJECT_ID('dbo.regioes_intermediarias_ibge')
)
    ALTER TABLE dbo.regioes_imediatas_ibge
        ADD CONSTRAINT FK_imediatas_ibge_intermediaria
        FOREIGN KEY (codigo_intermediaria)
        REFERENCES dbo.regioes_intermediarias_ibge(codigo_ibge);

IF NOT EXISTS (
    SELECT 1 FROM sys.foreign_keys
    WHERE parent_object_id = OBJECT_ID('dbo.municipios_ibge')
      AND referenced_object_id = OBJECT_ID('dbo.mesorregioes_ibge')
)
    ALTER TABLE dbo.municipios_ibge
        ADD CONSTRAINT FK_municipios_ibge_meso
        FOREIGN KEY (codigo_meso) REFERENCES dbo.mesorregioes_ibge(codigo_ibge);

IF NOT EXISTS (
    SELECT 1 FROM sys.foreign_keys
    WHERE parent_object_id = OBJECT_ID('dbo.municipios_ibge')
      AND referenced_object_id = OBJECT_ID('dbo.microrregioes_ibge')
)
    ALTER TABLE dbo.municipios_ibge
        ADD CONSTRAINT FK_municipios_ibge_micro
        FOREIGN KEY (codigo_micro) REFERENCES dbo.microrregioes_ibge(codigo_ibge);

IF NOT EXISTS (
    SELECT 1 FROM sys.foreign_keys
    WHERE parent_object_id = OBJECT_ID('dbo.municipios_ibge')
      AND referenced_object_id = OBJECT_ID('dbo.regioes_imediatas_ibge')
)
    ALTER TABLE dbo.municipios_ibge
        ADD CONSTRAINT FK_municipios_ibge_imediata
        FOREIGN KEY (codigo_imediata) REFERENCES dbo.regioes_imediatas_ibge(codigo_ibge);
GO

-- -----------------------------------------------------------------------------
-- CNAE hierarchy (names preserved from legado)
-- -----------------------------------------------------------------------------

IF OBJECT_ID('Secao_cnae', 'U') IS NULL
CREATE TABLE Secao_cnae (
    id CHAR(1) PRIMARY KEY,
    descricao VARCHAR(255)
);

IF OBJECT_ID('Divisao_cnae', 'U') IS NULL
CREATE TABLE Divisao_cnae (
    id CHAR(2) PRIMARY KEY,
    descricao VARCHAR(255),
    secao_id CHAR(1) NOT NULL,
    FOREIGN KEY (secao_id) REFERENCES Secao_cnae(id)
);

IF OBJECT_ID('Grupo_cnae', 'U') IS NULL
CREATE TABLE Grupo_cnae (
    id CHAR(3) PRIMARY KEY,
    descricao VARCHAR(255),
    divisao_id CHAR(2) NOT NULL,
    FOREIGN KEY (divisao_id) REFERENCES Divisao_cnae(id)
);

IF OBJECT_ID('Classe_cnae', 'U') IS NULL
CREATE TABLE Classe_cnae (
    id CHAR(5) PRIMARY KEY,
    descricao VARCHAR(255),
    grupo_id CHAR(3) NOT NULL,
    FOREIGN KEY (grupo_id) REFERENCES Grupo_cnae(id)
);

IF OBJECT_ID('Subclasse_cnae', 'U') IS NULL
CREATE TABLE Subclasse_cnae (
    id CHAR(7) PRIMARY KEY,
    descricao VARCHAR(MAX),
    classe_id CHAR(5) NOT NULL,
    FOREIGN KEY (classe_id) REFERENCES Classe_cnae(id)
);

IF OBJECT_ID('SubclasseAtividade_cnae', 'U') IS NULL
CREATE TABLE SubclasseAtividade_cnae (
    subclasse_id CHAR(7) NOT NULL,
    descricao VARCHAR(2000) NOT NULL,
    PRIMARY KEY (subclasse_id, descricao),
    FOREIGN KEY (subclasse_id) REFERENCES Subclasse_cnae(id)
);

-- -----------------------------------------------------------------------------
-- UASG (FK to estabelecimento.cnpj added in 03_post_upload_indexes.sql)
-- -----------------------------------------------------------------------------

IF OBJECT_ID('uasg', 'U') IS NULL
CREATE TABLE uasg (
    codigoUasg VARCHAR(6) PRIMARY KEY NOT NULL,
    nomeUasg VARCHAR(255),
    usoSisg BIT NULL,
    adesaoSiasg BIT NULL,
    siglaUf VARCHAR(2),
    codigoMunicipio VARCHAR(5),
    codigoMunicipioIbge VARCHAR(7),
    nomeMunicipioIbge VARCHAR(255),
    codigoUnidadePolo VARCHAR(6),
    nomeUnidadePolo VARCHAR(255),
    codigoUnidadeEspelho VARCHAR(6),
    nomeUnidadeEspelho VARCHAR(255),
    uasgCadastradora BIT NULL,
    cnpjCpfUasg NVARCHAR(14) NULL,
    codigoOrgao VARCHAR(5),
    cnpjCpfOrgao NVARCHAR(14) NULL,
    cnpjCpfOrgaoVinculado NVARCHAR(14) NULL,
    cnpjCpfOrgaoSuperior NVARCHAR(14) NULL,
    codigoSiorg VARCHAR(8),
    statusUasg BIT NULL,
    dataImplantacaoSidec NVARCHAR(40),
    dataHoraMovimento NVARCHAR(40)
);
GO

-- API may omit CNPJ; align type with estabelecimento.cnpj (NVARCHAR).
-- Drop FK/indexes that block ALTER COLUMN, then alter only if still VARCHAR.
IF OBJECT_ID('dbo.uasg', 'U') IS NOT NULL
BEGIN
    IF EXISTS (
        SELECT 1 FROM sys.foreign_keys
        WHERE name = 'FK_uasg_estabelecimento'
          AND parent_object_id = OBJECT_ID('dbo.uasg')
    )
        ALTER TABLE dbo.uasg DROP CONSTRAINT FK_uasg_estabelecimento;

    IF EXISTS (
        SELECT 1 FROM sys.indexes
        WHERE object_id = OBJECT_ID('dbo.uasg') AND name = 'idx_uasg_cnpj_origem'
    )
        DROP INDEX idx_uasg_cnpj_origem ON dbo.uasg;
    IF EXISTS (
        SELECT 1 FROM sys.indexes
        WHERE object_id = OBJECT_ID('dbo.uasg') AND name = 'idx_uasg_cnpj_vinculado'
    )
        DROP INDEX idx_uasg_cnpj_vinculado ON dbo.uasg;
    IF EXISTS (
        SELECT 1 FROM sys.indexes
        WHERE object_id = OBJECT_ID('dbo.uasg') AND name = 'idx_uasg_cnpj_superior'
    )
        DROP INDEX idx_uasg_cnpj_superior ON dbo.uasg;
    IF EXISTS (
        SELECT 1 FROM sys.indexes
        WHERE object_id = OBJECT_ID('dbo.uasg') AND name = 'idx_uasg_cnpj_cover'
    )
        DROP INDEX idx_uasg_cnpj_cover ON dbo.uasg;
END
GO

IF COL_LENGTH('dbo.uasg', 'cnpjCpfOrgao') IS NOT NULL
   AND EXISTS (
       SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
       WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'uasg'
         AND COLUMN_NAME = 'cnpjCpfOrgao' AND DATA_TYPE = 'varchar'
   )
    ALTER TABLE dbo.uasg ALTER COLUMN cnpjCpfOrgao NVARCHAR(14) NULL;

IF COL_LENGTH('dbo.uasg', 'cnpjCpfOrgaoVinculado') IS NOT NULL
   AND EXISTS (
       SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
       WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'uasg'
         AND COLUMN_NAME = 'cnpjCpfOrgaoVinculado' AND DATA_TYPE = 'varchar'
   )
    ALTER TABLE dbo.uasg ALTER COLUMN cnpjCpfOrgaoVinculado NVARCHAR(14) NULL;

IF COL_LENGTH('dbo.uasg', 'cnpjCpfOrgaoSuperior') IS NOT NULL
   AND EXISTS (
       SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
       WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'uasg'
         AND COLUMN_NAME = 'cnpjCpfOrgaoSuperior' AND DATA_TYPE = 'varchar'
   )
    ALTER TABLE dbo.uasg ALTER COLUMN cnpjCpfOrgaoSuperior NVARCHAR(14) NULL;

IF COL_LENGTH('dbo.uasg', 'usoSisg') IS NULL
    ALTER TABLE dbo.uasg ADD usoSisg BIT NULL;
IF COL_LENGTH('dbo.uasg', 'adesaoSiasg') IS NULL
    ALTER TABLE dbo.uasg ADD adesaoSiasg BIT NULL;
IF COL_LENGTH('dbo.uasg', 'codigoUnidadeEspelho') IS NULL
    ALTER TABLE dbo.uasg ADD codigoUnidadeEspelho VARCHAR(6) NULL;
IF COL_LENGTH('dbo.uasg', 'nomeUnidadeEspelho') IS NULL
    ALTER TABLE dbo.uasg ADD nomeUnidadeEspelho VARCHAR(255) NULL;
IF COL_LENGTH('dbo.uasg', 'uasgCadastradora') IS NULL
    ALTER TABLE dbo.uasg ADD uasgCadastradora BIT NULL;
IF COL_LENGTH('dbo.uasg', 'cnpjCpfUasg') IS NULL
    ALTER TABLE dbo.uasg ADD cnpjCpfUasg NVARCHAR(14) NULL;
ELSE IF EXISTS (
    SELECT 1
    FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_SCHEMA = 'dbo'
      AND TABLE_NAME = 'uasg'
      AND COLUMN_NAME = 'cnpjCpfUasg'
      AND DATA_TYPE = 'varchar'
)
    ALTER TABLE dbo.uasg ALTER COLUMN cnpjCpfUasg NVARCHAR(14) NULL;
IF COL_LENGTH('dbo.uasg', 'codigoSiorg') IS NULL
    ALTER TABLE dbo.uasg ADD codigoSiorg VARCHAR(8) NULL;
IF COL_LENGTH('dbo.uasg', 'statusUasg') IS NULL
    ALTER TABLE dbo.uasg ADD statusUasg BIT NULL;
IF COL_LENGTH('dbo.uasg', 'dataImplantacaoSidec') IS NULL
    ALTER TABLE dbo.uasg ADD dataImplantacaoSidec NVARCHAR(40) NULL;
IF COL_LENGTH('dbo.uasg', 'dataHoraMovimento') IS NULL
    ALTER TABLE dbo.uasg ADD dataHoraMovimento NVARCHAR(40) NULL;
GO

-- Recreate UASG CNPJ indexes dropped above (FK recreated in 03 after estabelecimento.cnpj)
IF OBJECT_ID('dbo.uasg', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('dbo.uasg') AND name = 'idx_uasg_cnpj_origem'
   )
    CREATE INDEX idx_uasg_cnpj_origem ON dbo.uasg(cnpjCpfOrgao);

IF OBJECT_ID('dbo.uasg', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('dbo.uasg') AND name = 'idx_uasg_cnpj_vinculado'
   )
    CREATE INDEX idx_uasg_cnpj_vinculado ON dbo.uasg(cnpjCpfOrgaoVinculado);

IF OBJECT_ID('dbo.uasg', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('dbo.uasg') AND name = 'idx_uasg_cnpj_superior'
   )
    CREATE INDEX idx_uasg_cnpj_superior ON dbo.uasg(cnpjCpfOrgaoSuperior);

IF OBJECT_ID('dbo.uasg', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('dbo.uasg') AND name = 'idx_uasg_cnpj_cover'
   )
    CREATE INDEX idx_uasg_cnpj_cover ON dbo.uasg(cnpjCpfOrgao)
    INCLUDE (
        codigoUasg,
        nomeUasg,
        siglaUf,
        codigoMunicipio,
        codigoMunicipioIbge,
        nomeMunicipioIbge,
        codigoUnidadePolo,
        nomeUnidadePolo,
        codigoOrgao,
        cnpjCpfOrgaoVinculado,
        cnpjCpfOrgaoSuperior
    );
GO
