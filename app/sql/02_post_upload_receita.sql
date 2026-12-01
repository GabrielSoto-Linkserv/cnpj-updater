-- =============================================================================
-- 02_post_upload_receita.sql
-- In-place post-BCP: computed CNPJ, PKs, indexes and socios reshape
-- NO SELECT INTO copy/rename of huge tables
-- Guarded for reasonable re-runs
-- Next BCP run prepares CSV v2 heaps / drops cnpj via 01b_prepare_bcp_heaps.sql
-- =============================================================================

-- CSV v2 loads capital_social directly; refuse legacy raw schemas.
IF COL_LENGTH('empresas', 'capital_social_str') IS NOT NULL
    OR COL_LENGTH('empresas', 'capital_social') IS NULL
    THROW 51001, 'Regenerate Receita CSV v2 and reload before post-processing.', 1;
GO

-- -----------------------------------------------------------------------------
-- ESTABELECIMENTO
-- -----------------------------------------------------------------------------

IF COL_LENGTH('estabelecimento', 'cnpj') IS NULL
BEGIN
    ALTER TABLE estabelecimento
    ADD cnpj AS (CAST(cnpj_basico + cnpj_ordem + cnpj_dv AS NVARCHAR(14))) PERSISTED NOT NULL;
END
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.key_constraints
    WHERE parent_object_id = OBJECT_ID('estabelecimento')
      AND type = 'PK'
)
BEGIN
    ALTER TABLE estabelecimento ADD CONSTRAINT PK_estabelecimento PRIMARY KEY (cnpj);
END
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE object_id = OBJECT_ID('estabelecimento')
      AND name = 'idx_estab_cnpj_basico'
)
    CREATE INDEX idx_estab_cnpj_basico ON estabelecimento(cnpj_basico, cnpj);
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE object_id = OBJECT_ID('estabelecimento')
      AND name = 'idx_estab_municipio'
)
    CREATE INDEX idx_estab_municipio ON estabelecimento(municipio);
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE object_id = OBJECT_ID('estabelecimento')
      AND name = 'idx_estab_cep'
)
    CREATE INDEX idx_estab_cep ON estabelecimento(cep, cnpj);
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE object_id = OBJECT_ID('estabelecimento')
      AND name = 'idx_estab_cnae_fiscal'
)
    CREATE INDEX idx_estab_cnae_fiscal ON estabelecimento(cnae_fiscal);
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE object_id = OBJECT_ID('estabelecimento')
      AND name = 'idx_estab_uf'
)
    CREATE INDEX idx_estab_uf ON estabelecimento(uf);
GO

-- Covering used by the live API (tiprocnpjdb). 01b drops it with cnpj.
IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE object_id = OBJECT_ID('estabelecimento')
      AND name = 'idx_estab_cnpj_cover'
)
    CREATE INDEX idx_estab_cnpj_cover ON estabelecimento(cnpj)
    INCLUDE (
        cnpj_basico,
        cnae_fiscal,
        municipio,
        uf,
        ddd1,
        telefone1,
        ddd2,
        telefone2,
        correio_eletronico,
        tipo_logradouro,
        logradouro,
        numero,
        pais,
        motivo_situacao_cadastral,
        matriz_filial
    );
GO

-- -----------------------------------------------------------------------------
-- EMPRESAS
-- -----------------------------------------------------------------------------


IF EXISTS (
    SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('empresas')
      AND name = 'cnpj_basico'
      AND is_nullable = 1
)
BEGIN
    DECLARE @sql_emp nvarchar(max);

    SET @sql_emp = N'';
    SELECT @sql_emp = @sql_emp
        + N'ALTER TABLE dbo.empresas DROP CONSTRAINT '
        + QUOTENAME(kc.name) + N';'
    FROM sys.key_constraints kc
    WHERE kc.parent_object_id = OBJECT_ID('dbo.empresas')
      AND kc.type IN ('PK', 'UQ');
    IF LEN(@sql_emp) > 0
        EXEC sp_executesql @sql_emp;

    SET @sql_emp = N'';
    SELECT @sql_emp = @sql_emp
        + N'DROP INDEX '
        + QUOTENAME(i.name)
        + N' ON dbo.empresas;'
    FROM sys.indexes i
    WHERE i.object_id = OBJECT_ID('dbo.empresas')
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
            AND c.name = 'cnpj_basico'
      );
    IF LEN(@sql_emp) > 0
        EXEC sp_executesql @sql_emp;

    ALTER TABLE empresas ALTER COLUMN cnpj_basico NVARCHAR(8) NOT NULL;

    IF NOT EXISTS (
        SELECT 1 FROM sys.key_constraints
        WHERE parent_object_id = OBJECT_ID('empresas') AND type = 'PK'
    )
        ALTER TABLE empresas ADD CONSTRAINT PK_empresas PRIMARY KEY (cnpj_basico);
END
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.key_constraints
    WHERE parent_object_id = OBJECT_ID('empresas')
      AND type = 'PK'
)
BEGIN
    ALTER TABLE empresas ADD CONSTRAINT PK_empresas PRIMARY KEY (cnpj_basico);
END
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE object_id = OBJECT_ID('empresas')
      AND name = 'idx_empresas_natureza'
)
    CREATE INDEX idx_empresas_natureza ON empresas(natureza_juridica, cnpj_basico);
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE object_id = OBJECT_ID('empresas')
      AND name = 'idx_empresas_porte'
)
    CREATE INDEX idx_empresas_porte ON empresas(porte_empresa);
GO

IF COL_LENGTH('empresas', 'capital_social') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('empresas')
         AND name = 'idx_empresas_cnpj_basico_cover'
   )
    CREATE INDEX idx_empresas_cnpj_basico_cover ON empresas(cnpj_basico)
    INCLUDE (
        razao_social,
        ente_federativo_responsavel,
        natureza_juridica,
        porte_empresa,
        capital_social
    );
GO

-- -----------------------------------------------------------------------------
-- SIMPLES
-- -----------------------------------------------------------------------------

IF NOT EXISTS (
    SELECT 1 FROM sys.key_constraints
    WHERE parent_object_id = OBJECT_ID('simples')
      AND type = 'PK'
)
BEGIN
    ALTER TABLE simples ADD CONSTRAINT PK_simples PRIMARY KEY (cnpj_basico);
END
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE object_id = OBJECT_ID('simples')
      AND name = 'idx_simples_cnpj_mei'
)
    CREATE INDEX idx_simples_cnpj_mei ON simples(cnpj_basico)
    INCLUDE (opcao_mei);
GO

-- -----------------------------------------------------------------------------
-- SOCIOS (matriz only; drop socios_original after)
-- -----------------------------------------------------------------------------

IF OBJECT_ID('socios', 'U') IS NULL
   AND OBJECT_ID('socios_original', 'U') IS NOT NULL
BEGIN
    SELECT
        s.*,
        e.cnpj
    INTO socios
    FROM socios_original s
    INNER JOIN estabelecimento e
        ON e.cnpj_basico = s.cnpj_basico
    WHERE e.matriz_filial = '1';
END
GO

IF OBJECT_ID('socios', 'U') IS NOT NULL
   AND OBJECT_ID('socios_original', 'U') IS NOT NULL
BEGIN
    DROP TABLE socios_original;
END
GO

IF OBJECT_ID('socios', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('socios')
         AND name = 'idx_socios_cnpj'
   )
    CREATE INDEX idx_socios_cnpj ON socios(cnpj);
GO

IF OBJECT_ID('socios', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('socios')
         AND name = 'idx_socios_cnpj_basico'
   )
    CREATE INDEX idx_socios_cnpj_basico ON socios(cnpj_basico);
GO

IF OBJECT_ID('socios', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('socios')
         AND name = 'idx_socios_cnpj_cover'
   )
    CREATE INDEX idx_socios_cnpj_cover ON socios(cnpj)
    INCLUDE (nome_socio, qualificacao_socio);
GO

-- -----------------------------------------------------------------------------
-- ESTABELECIMENTO_CNAE: loaded from locally expanded CSV; only build indexes.
-- -----------------------------------------------------------------------------

IF OBJECT_ID('estabelecimento_cnae', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('estabelecimento_cnae')
         AND name = 'UQ_estabelecimento_cnae'
   )
    CREATE UNIQUE INDEX UQ_estabelecimento_cnae
        ON estabelecimento_cnae(cnpj, codigo_cnae);
GO

IF OBJECT_ID('estabelecimento_cnae', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('estabelecimento_cnae')
         AND name = 'idx_estabelecimento_cnae_codigo'
   )
    CREATE INDEX idx_estabelecimento_cnae_codigo
        ON estabelecimento_cnae(codigo_cnae, cnpj);
GO

-- -----------------------------------------------------------------------------
-- LOOKUPS — dedupe then PK on codigo (separate GO so ADD PK errors surface)
-- (BCP append / reexecução pode deixar codigo duplicado no heap)
-- -----------------------------------------------------------------------------

IF OBJECT_ID('cnae', 'U') IS NOT NULL
BEGIN
    ;WITH d AS (
        SELECT codigo,
               ROW_NUMBER() OVER (PARTITION BY codigo ORDER BY (SELECT NULL)) AS rn
        FROM cnae
    )
    DELETE FROM d WHERE rn > 1;
END
GO

IF OBJECT_ID('cnae', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.key_constraints
       WHERE parent_object_id = OBJECT_ID('cnae') AND type = 'PK'
   )
    ALTER TABLE cnae ADD CONSTRAINT PK_cnae PRIMARY KEY (codigo);
GO

IF OBJECT_ID('motivo', 'U') IS NOT NULL
BEGIN
    ;WITH d AS (
        SELECT codigo,
               ROW_NUMBER() OVER (PARTITION BY codigo ORDER BY (SELECT NULL)) AS rn
        FROM motivo
    )
    DELETE FROM d WHERE rn > 1;
END
GO

IF OBJECT_ID('motivo', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.key_constraints
       WHERE parent_object_id = OBJECT_ID('motivo') AND type = 'PK'
   )
    ALTER TABLE motivo ADD CONSTRAINT PK_motivo PRIMARY KEY (codigo);
GO

IF OBJECT_ID('municipio', 'U') IS NOT NULL
BEGIN
    ;WITH d AS (
        SELECT codigo,
               ROW_NUMBER() OVER (PARTITION BY codigo ORDER BY (SELECT NULL)) AS rn
        FROM municipio
    )
    DELETE FROM d WHERE rn > 1;
END
GO

IF OBJECT_ID('municipio', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.key_constraints
       WHERE parent_object_id = OBJECT_ID('municipio') AND type = 'PK'
   )
    ALTER TABLE municipio ADD CONSTRAINT PK_municipio PRIMARY KEY (codigo);
GO

IF OBJECT_ID('natureza_juridica', 'U') IS NOT NULL
BEGIN
    ;WITH d AS (
        SELECT codigo,
               ROW_NUMBER() OVER (PARTITION BY codigo ORDER BY (SELECT NULL)) AS rn
        FROM natureza_juridica
    )
    DELETE FROM d WHERE rn > 1;
END
GO

IF OBJECT_ID('natureza_juridica', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.key_constraints
       WHERE parent_object_id = OBJECT_ID('natureza_juridica') AND type = 'PK'
   )
    ALTER TABLE natureza_juridica ADD CONSTRAINT PK_natureza_juridica PRIMARY KEY (codigo);
GO

IF OBJECT_ID('pais', 'U') IS NOT NULL
BEGIN
    ;WITH d AS (
        SELECT codigo,
               ROW_NUMBER() OVER (PARTITION BY codigo ORDER BY (SELECT NULL)) AS rn
        FROM pais
    )
    DELETE FROM d WHERE rn > 1;
END
GO

IF OBJECT_ID('pais', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.key_constraints
       WHERE parent_object_id = OBJECT_ID('pais') AND type = 'PK'
   )
    ALTER TABLE pais ADD CONSTRAINT PK_pais PRIMARY KEY (codigo);
GO

IF OBJECT_ID('qualificacao_socio', 'U') IS NOT NULL
BEGIN
    ;WITH d AS (
        SELECT codigo,
               ROW_NUMBER() OVER (PARTITION BY codigo ORDER BY (SELECT NULL)) AS rn
        FROM qualificacao_socio
    )
    DELETE FROM d WHERE rn > 1;
END
GO

IF OBJECT_ID('qualificacao_socio', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.key_constraints
       WHERE parent_object_id = OBJECT_ID('qualificacao_socio') AND type = 'PK'
   )
    ALTER TABLE qualificacao_socio ADD CONSTRAINT PK_qualificacao_socio PRIMARY KEY (codigo);
GO

IF OBJECT_ID('porte_empresa', 'U') IS NOT NULL
BEGIN
    ;WITH d AS (
        SELECT codigo,
               ROW_NUMBER() OVER (PARTITION BY codigo ORDER BY (SELECT NULL)) AS rn
        FROM porte_empresa
    )
    DELETE FROM d WHERE rn > 1;
END
GO

IF OBJECT_ID('porte_empresa', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.key_constraints
       WHERE parent_object_id = OBJECT_ID('porte_empresa') AND type = 'PK'
   )
    ALTER TABLE porte_empresa ADD CONSTRAINT PK_porte_empresa PRIMARY KEY (codigo);
GO

IF OBJECT_ID('matriz_filial', 'U') IS NOT NULL
BEGIN
    ;WITH d AS (
        SELECT codigo,
               ROW_NUMBER() OVER (PARTITION BY codigo ORDER BY (SELECT NULL)) AS rn
        FROM matriz_filial
    )
    DELETE FROM d WHERE rn > 1;
END
GO

IF OBJECT_ID('matriz_filial', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.key_constraints
       WHERE parent_object_id = OBJECT_ID('matriz_filial') AND type = 'PK'
   )
    ALTER TABLE matriz_filial ADD CONSTRAINT PK_matriz_filial PRIMARY KEY (codigo);
GO
