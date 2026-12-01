-- =============================================================================
-- 03_post_upload_indexes.sql
-- IBGE supporting indexes + CNAE hierarchy FK indexes + UASG FK/indexes
-- (after estabelecimento.cnpj exists)
-- =============================================================================

-- -----------------------------------------------------------------------------
-- IBGE / localidades supporting indexes (PKs already at create)
-- -----------------------------------------------------------------------------

IF OBJECT_ID('localidades_ibge', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('localidades_ibge')
         AND name = 'idx_localidades_ibge_municipio'
   )
    CREATE INDEX idx_localidades_ibge_municipio
        ON localidades_ibge(codigo_municipio);
GO

IF OBJECT_ID('municipios_ibge', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('municipios_ibge')
         AND name = 'idx_municipios_ibge_tom'
   )
    CREATE INDEX idx_municipios_ibge_tom
        ON municipios_ibge(codigo_tom);
GO

-- -----------------------------------------------------------------------------
-- CNAE hierarchy FK indexes (live tiprocnpjdb; SQL Server does not index FKs)
-- -----------------------------------------------------------------------------

IF OBJECT_ID('Divisao_cnae', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('Divisao_cnae')
         AND name = 'idx_divisao_secao'
   )
    CREATE INDEX idx_divisao_secao ON Divisao_cnae(secao_id);
GO

IF OBJECT_ID('Grupo_cnae', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('Grupo_cnae')
         AND name = 'idx_grupo_divisao'
   )
    CREATE INDEX idx_grupo_divisao ON Grupo_cnae(divisao_id);
GO

IF OBJECT_ID('Classe_cnae', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('Classe_cnae')
         AND name = 'idx_classe_grupo'
   )
    CREATE INDEX idx_classe_grupo ON Classe_cnae(grupo_id);
GO

IF OBJECT_ID('Subclasse_cnae', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('Subclasse_cnae')
         AND name = 'idx_subclasse_classe'
   )
    CREATE INDEX idx_subclasse_classe ON Subclasse_cnae(classe_id);
GO

-- -----------------------------------------------------------------------------
-- UASG — align CNPJ/CPF types to estabelecimento.cnpj (NVARCHAR(14)), then FK
-- -----------------------------------------------------------------------------

IF OBJECT_ID('uasg', 'U') IS NOT NULL
BEGIN
    IF EXISTS (
        SELECT 1
        FROM sys.foreign_keys
        WHERE name = 'FK_uasg_estabelecimento'
          AND parent_object_id = OBJECT_ID('uasg')
    )
        ALTER TABLE uasg DROP CONSTRAINT FK_uasg_estabelecimento;

    IF EXISTS (
        SELECT 1 FROM sys.indexes
        WHERE object_id = OBJECT_ID('uasg') AND name = 'idx_uasg_cnpj_origem'
    )
        DROP INDEX idx_uasg_cnpj_origem ON uasg;

    IF EXISTS (
        SELECT 1 FROM sys.indexes
        WHERE object_id = OBJECT_ID('uasg') AND name = 'idx_uasg_cnpj_vinculado'
    )
        DROP INDEX idx_uasg_cnpj_vinculado ON uasg;

    IF EXISTS (
        SELECT 1 FROM sys.indexes
        WHERE object_id = OBJECT_ID('uasg') AND name = 'idx_uasg_cnpj_superior'
    )
        DROP INDEX idx_uasg_cnpj_superior ON uasg;

    IF EXISTS (
        SELECT 1 FROM sys.indexes
        WHERE object_id = OBJECT_ID('uasg') AND name = 'idx_uasg_cnpj_cover'
    )
        DROP INDEX idx_uasg_cnpj_cover ON uasg;
END
GO

IF OBJECT_ID('uasg', 'U') IS NOT NULL
BEGIN
    IF COL_LENGTH('dbo.uasg', 'cnpjCpfUasg') IS NOT NULL
       AND EXISTS (
           SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
           WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'uasg'
             AND COLUMN_NAME = 'cnpjCpfUasg' AND DATA_TYPE = 'varchar'
       )
        ALTER TABLE dbo.uasg ALTER COLUMN cnpjCpfUasg NVARCHAR(14) NULL;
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
END
GO

IF OBJECT_ID('uasg', 'U') IS NOT NULL
   AND OBJECT_ID('estabelecimento', 'U') IS NOT NULL
   AND COL_LENGTH('estabelecimento', 'cnpj') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1
       FROM sys.foreign_keys
       WHERE name = 'FK_uasg_estabelecimento'
         AND parent_object_id = OBJECT_ID('uasg')
   )
BEGIN
    -- NOCHECK: UASG pode ter CPF ou CNPJ ausente na Receita
    ALTER TABLE uasg WITH NOCHECK
    ADD CONSTRAINT FK_uasg_estabelecimento
        FOREIGN KEY (cnpjCpfOrgao) REFERENCES estabelecimento(cnpj);
END
GO

-- codigoUasg is already PK at create; indexes on lookup columns
IF OBJECT_ID('uasg', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('uasg') AND name = 'idx_uasg_cnpj_origem'
   )
    CREATE INDEX idx_uasg_cnpj_origem ON uasg(cnpjCpfOrgao);
GO

IF OBJECT_ID('uasg', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('uasg') AND name = 'idx_uasg_cnpj_vinculado'
   )
    CREATE INDEX idx_uasg_cnpj_vinculado ON uasg(cnpjCpfOrgaoVinculado);
GO

IF OBJECT_ID('uasg', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('uasg') AND name = 'idx_uasg_cnpj_superior'
   )
    CREATE INDEX idx_uasg_cnpj_superior ON uasg(cnpjCpfOrgaoSuperior);
GO

IF OBJECT_ID('uasg', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('uasg') AND name = 'idx_uasg_municipio_ibge'
   )
    CREATE INDEX idx_uasg_municipio_ibge ON uasg(codigoMunicipioIbge);
GO

IF OBJECT_ID('uasg', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('uasg') AND name = 'idx_uasg_uf'
   )
    CREATE INDEX idx_uasg_uf ON uasg(siglaUf);
GO

IF OBJECT_ID('uasg', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('uasg') AND name = 'idx_uasg_cnpj_cover'
   )
    CREATE INDEX idx_uasg_cnpj_cover ON uasg(cnpjCpfOrgao)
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
