-- =============================================================================
-- 01b_prepare_bcp_heaps.sql
-- Restore Receita heaps to the BCP CSV column order BEFORE load.
-- Must run autocommit (DROP FULLTEXT INDEX cannot run in a user transaction).
--
-- Full reload only: empty targets before removing all indexes/constraints.
-- empresas CSV field 5 is normalized DECIMAL(18,2), format version 2.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Full-text (blocks DROP COLUMN / DROP TABLE)
-- -----------------------------------------------------------------------------

IF EXISTS (
    SELECT 1 FROM sys.fulltext_indexes
    WHERE object_id = OBJECT_ID('dbo.empresas')
)
    DROP FULLTEXT INDEX ON empresas;
GO

IF EXISTS (
    SELECT 1 FROM sys.fulltext_indexes
    WHERE object_id = OBJECT_ID('dbo.estabelecimento')
)
    DROP FULLTEXT INDEX ON estabelecimento;
GO

-- -----------------------------------------------------------------------------
-- FKs pointing at estabelecimento (UASG) — blocks DROP COLUMN cnpj
-- -----------------------------------------------------------------------------

DECLARE @sql_fk nvarchar(max) = N'';
SELECT @sql_fk = @sql_fk
    + N'ALTER TABLE '
    + QUOTENAME(OBJECT_SCHEMA_NAME(fk.parent_object_id))
    + N'.'
    + QUOTENAME(OBJECT_NAME(fk.parent_object_id))
    + N' DROP CONSTRAINT '
    + QUOTENAME(fk.name)
    + N';'
FROM sys.foreign_keys fk
WHERE fk.referenced_object_id IN (
    OBJECT_ID('dbo.estabelecimento'),
    OBJECT_ID('dbo.empresas'),
    OBJECT_ID('dbo.simples'),
    OBJECT_ID('dbo.socios_original'),
    OBJECT_ID('dbo.estabelecimento_cnae')
);
IF LEN(@sql_fk) > 0
    EXEC sp_executesql @sql_fk;
GO

-- Empty before dropping clustered indexes: avoid converting populated tables.
-- An unexpected blocker must abort, never silently DELETE millions of rows.
DECLARE @targets TABLE (object_id int, table_name sysname);
INSERT INTO @targets
SELECT object_id, name FROM sys.tables
WHERE schema_id = SCHEMA_ID(N'dbo') AND name IN
    (N'empresas', N'estabelecimento', N'simples', N'socios_original',
     N'estabelecimento_cnae');
DECLARE @sql nvarchar(max) = N'';
SELECT @sql = @sql + N'TRUNCATE TABLE dbo.' + QUOTENAME(table_name) + N';'
FROM @targets;
EXEC sp_executesql @sql;

-- Remove secondary indexes first, including disabled indexes. Constraints last.
SET @sql = N'';
SELECT @sql = @sql + N'DROP INDEX ' + QUOTENAME(i.name)
    + N' ON dbo.' + QUOTENAME(t.table_name) + N';'
FROM sys.indexes i JOIN @targets t ON t.object_id = i.object_id
WHERE i.index_id > 0 AND i.is_primary_key = 0 AND i.is_unique_constraint = 0
ORDER BY CASE WHEN i.type = 1 THEN 1 ELSE 0 END, i.index_id DESC;
EXEC sp_executesql @sql;
SET @sql = N'';
SELECT @sql = @sql + N'ALTER TABLE dbo.' + QUOTENAME(t.table_name)
    + N' DROP CONSTRAINT ' + QUOTENAME(k.name) + N';'
FROM sys.key_constraints k JOIN @targets t ON t.object_id = k.parent_object_id
ORDER BY CASE WHEN k.type = 'PK' THEN 1 ELSE 0 END;
EXEC sp_executesql @sql;
GO

-- Computed CNPJ remains part of the final API schema, added after loading.
IF COL_LENGTH('dbo.estabelecimento', 'cnpj') IS NOT NULL
    ALTER TABLE dbo.estabelecimento DROP COLUMN cnpj;
GO

-- -----------------------------------------------------------------------------
-- empresas: rebuild heap if 5th insertable column is not capital_social
-- -----------------------------------------------------------------------------

DECLARE @col5 sysname = NULL;
IF OBJECT_ID('dbo.empresas', 'U') IS NOT NULL
    SELECT @col5 = name
    FROM (
        SELECT c.name,
               ROW_NUMBER() OVER (ORDER BY c.column_id) AS rn
        FROM sys.columns c
        WHERE c.object_id = OBJECT_ID('dbo.empresas')
          AND c.is_computed = 0
    ) x
    WHERE rn = 5;

IF OBJECT_ID('dbo.empresas', 'U') IS NOT NULL
   AND (@col5 IS NULL OR @col5 <> N'capital_social' OR NOT EXISTS (
       SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID('dbo.empresas')
       AND name = 'capital_social' AND TYPE_NAME(system_type_id) = 'decimal'
       AND precision = 18 AND scale = 2))
BEGIN
    PRINT 'Rebuilding empresas heap for BCP; 5th column was ' + ISNULL(@col5, N'<none>');
    DROP TABLE dbo.empresas;
END
GO

IF OBJECT_ID('dbo.empresas', 'U') IS NULL
CREATE TABLE dbo.empresas (
    cnpj_basico NVARCHAR(8) NOT NULL,
    razao_social NVARCHAR(300),
    natureza_juridica NVARCHAR(4),
    qualificacao_responsavel NVARCHAR(2),
    capital_social DECIMAL(18, 2),
    porte_empresa NVARCHAR(2),
    ente_federativo_responsavel NVARCHAR(100)
);
GO

-- -----------------------------------------------------------------------------
-- Widen BCP string columns (empty table after truncate/rebuild is cheap)
-- -----------------------------------------------------------------------------

IF OBJECT_ID('dbo.empresas', 'U') IS NOT NULL
BEGIN
    IF EXISTS (
        SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'empresas'
          AND COLUMN_NAME = 'razao_social'
          AND CHARACTER_MAXIMUM_LENGTH < 300
    )
        ALTER TABLE dbo.empresas ALTER COLUMN razao_social NVARCHAR(300);
    IF EXISTS (
        SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'empresas'
          AND COLUMN_NAME = 'ente_federativo_responsavel'
          AND CHARACTER_MAXIMUM_LENGTH < 100
    )
        ALTER TABLE dbo.empresas ALTER COLUMN ente_federativo_responsavel NVARCHAR(100);
END
GO

IF OBJECT_ID('dbo.estabelecimento', 'U') IS NOT NULL
BEGIN
    IF EXISTS (
        SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'estabelecimento'
          AND COLUMN_NAME = 'nome_fantasia'
          AND CHARACTER_MAXIMUM_LENGTH < 300
    )
        ALTER TABLE dbo.estabelecimento ALTER COLUMN nome_fantasia NVARCHAR(300);
    IF EXISTS (
        SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'estabelecimento'
          AND COLUMN_NAME = 'cnae_fiscal_secundaria'
          AND (CHARACTER_MAXIMUM_LENGTH < 4000 AND CHARACTER_MAXIMUM_LENGTH <> -1)
    )
        ALTER TABLE dbo.estabelecimento ALTER COLUMN cnae_fiscal_secundaria NVARCHAR(4000);
    IF EXISTS (
        SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'estabelecimento'
          AND COLUMN_NAME = 'tipo_logradouro'
          AND CHARACTER_MAXIMUM_LENGTH < 100
    )
        ALTER TABLE dbo.estabelecimento ALTER COLUMN tipo_logradouro NVARCHAR(100);
    IF EXISTS (
        SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'estabelecimento'
          AND COLUMN_NAME = 'logradouro'
          AND CHARACTER_MAXIMUM_LENGTH < 300
    )
        ALTER TABLE dbo.estabelecimento ALTER COLUMN logradouro NVARCHAR(300);
    IF EXISTS (
        SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'estabelecimento'
          AND COLUMN_NAME = 'numero'
          AND CHARACTER_MAXIMUM_LENGTH < 20
    )
        ALTER TABLE dbo.estabelecimento ALTER COLUMN numero NVARCHAR(20);
    IF EXISTS (
        SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'estabelecimento'
          AND COLUMN_NAME = 'complemento'
          AND CHARACTER_MAXIMUM_LENGTH < 400
    )
        ALTER TABLE dbo.estabelecimento ALTER COLUMN complemento NVARCHAR(400);
    IF EXISTS (
        SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'estabelecimento'
          AND COLUMN_NAME = 'telefone1'
          AND CHARACTER_MAXIMUM_LENGTH < 20
    )
        ALTER TABLE dbo.estabelecimento ALTER COLUMN telefone1 NVARCHAR(20);
    IF EXISTS (
        SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'estabelecimento'
          AND COLUMN_NAME = 'telefone2'
          AND CHARACTER_MAXIMUM_LENGTH < 20
    )
        ALTER TABLE dbo.estabelecimento ALTER COLUMN telefone2 NVARCHAR(20);
    IF EXISTS (
        SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'estabelecimento'
          AND COLUMN_NAME = 'fax'
          AND CHARACTER_MAXIMUM_LENGTH < 20
    )
        ALTER TABLE dbo.estabelecimento ALTER COLUMN fax NVARCHAR(20);
    IF EXISTS (
        SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'estabelecimento'
          AND COLUMN_NAME = 'correio_eletronico'
          AND CHARACTER_MAXIMUM_LENGTH < 320
    )
        ALTER TABLE dbo.estabelecimento ALTER COLUMN correio_eletronico NVARCHAR(320);
    -- NVARCHAR(8) + row terminator from BCP → 8152 on situacao_especial rows
    IF EXISTS (
        SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'estabelecimento'
          AND COLUMN_NAME = 'data_situacao_especial'
          AND CHARACTER_MAXIMUM_LENGTH < 16
    )
        ALTER TABLE dbo.estabelecimento ALTER COLUMN data_situacao_especial NVARCHAR(16);
END
GO

-- 02 drops socios_original after creating socios; restore the raw heap for a
-- full reload. Drop the derived table too, otherwise 02 may keep stale socios
-- from the previous month instead of rebuilding it from the new raw data.
IF OBJECT_ID('dbo.socios', 'U') IS NOT NULL
    DROP TABLE dbo.socios;
GO

IF OBJECT_ID('dbo.socios_original', 'U') IS NULL
CREATE TABLE dbo.socios_original (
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
GO

-- Fail before loading if any large target still has indexes (even disabled).
IF EXISTS (
    SELECT 1 FROM sys.indexes i JOIN sys.tables t ON t.object_id = i.object_id
    WHERE t.schema_id = SCHEMA_ID(N'dbo') AND t.name IN
        (N'empresas', N'estabelecimento', N'simples', N'socios_original',
         N'estabelecimento_cnae') AND i.index_id > 0
)
    THROW 51000, 'Receita load targets must be heaps without secondary indexes.', 1;
GO
