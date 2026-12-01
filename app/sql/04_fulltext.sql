-- =============================================================================
-- 04_fulltext.sql
-- Full-text catalog + indexes (Portuguese 1046)
-- MUST run outside a user transaction (Azure SQL / SQL Server).
-- FT on empresas(razao_social) and estabelecimento(nome_fantasia) only
-- Do NOT put nome_fantasia on empresas; no FT on socios.nome_socio
-- =============================================================================

-- Drop existing FT indexes first (DROP FULLTEXT INDEX cannot run in a transaction)
IF EXISTS (
    SELECT 1 FROM sys.fulltext_indexes
    WHERE object_id = OBJECT_ID('empresas')
)
    DROP FULLTEXT INDEX ON empresas;
GO

IF EXISTS (
    SELECT 1 FROM sys.fulltext_indexes
    WHERE object_id = OBJECT_ID('estabelecimento')
)
    DROP FULLTEXT INDEX ON estabelecimento;
GO

-- Azure SQL may already have a default catalog with another name
IF NOT EXISTS (SELECT 1 FROM sys.fulltext_catalogs)
BEGIN
    CREATE FULLTEXT CATALOG ft_catalog AS DEFAULT;
END
ELSE IF NOT EXISTS (SELECT 1 FROM sys.fulltext_catalogs WHERE name = 'ft_catalog')
BEGIN
    PRINT 'Using existing full-text catalog (Azure default); skip CREATE ft_catalog';
END
GO

-- empresas: KEY INDEX must be the PK on cnpj_basico
IF OBJECT_ID('empresas', 'U') IS NULL
    PRINT 'Skipping FT empresas: table missing';
ELSE IF NOT EXISTS (
    SELECT 1 FROM sys.key_constraints
    WHERE parent_object_id = OBJECT_ID('empresas')
      AND type = 'PK'
      AND name = 'PK_empresas'
)
    PRINT 'Skipping FT empresas: PK_empresas missing (run 02 after Receita BCP)';
ELSE IF NOT EXISTS (
    SELECT 1 FROM sys.fulltext_indexes
    WHERE object_id = OBJECT_ID('empresas')
)
BEGIN
    DECLARE @cat_emp sysname;
    DECLARE @sql_emp nvarchar(max);

    SELECT @cat_emp = name FROM sys.fulltext_catalogs WHERE name = N'ft_catalog';
    IF @cat_emp IS NULL
        SELECT TOP (1) @cat_emp = name
        FROM sys.fulltext_catalogs
        ORDER BY is_default DESC, name;

    IF @cat_emp IS NULL
        PRINT 'Skipping FT empresas: no full-text catalog';
    ELSE
    BEGIN
        SET @sql_emp = N'CREATE FULLTEXT INDEX ON empresas (
            razao_social LANGUAGE 1046
        )
        KEY INDEX PK_empresas
        ON ' + QUOTENAME(@cat_emp) + N'
        WITH STOPLIST = SYSTEM;';
        EXEC sp_executesql @sql_emp;
    END
END
GO

-- estabelecimento: KEY INDEX = PK on cnpj
IF OBJECT_ID('estabelecimento', 'U') IS NULL
    PRINT 'Skipping FT estabelecimento: table missing';
ELSE IF NOT EXISTS (
    SELECT 1 FROM sys.key_constraints
    WHERE parent_object_id = OBJECT_ID('estabelecimento')
      AND type = 'PK'
      AND name = 'PK_estabelecimento'
)
    PRINT 'Skipping FT estabelecimento: PK_estabelecimento missing (run 02 after Receita BCP)';
ELSE IF NOT EXISTS (
    SELECT 1 FROM sys.fulltext_indexes
    WHERE object_id = OBJECT_ID('estabelecimento')
)
BEGIN
    DECLARE @cat_est sysname;
    DECLARE @sql_est nvarchar(max);

    SELECT @cat_est = name FROM sys.fulltext_catalogs WHERE name = N'ft_catalog';
    IF @cat_est IS NULL
        SELECT TOP (1) @cat_est = name
        FROM sys.fulltext_catalogs
        ORDER BY is_default DESC, name;

    IF @cat_est IS NULL
        PRINT 'Skipping FT estabelecimento: no full-text catalog';
    ELSE
    BEGIN
        SET @sql_est = N'CREATE FULLTEXT INDEX ON estabelecimento (
            nome_fantasia LANGUAGE 1046
        )
        KEY INDEX PK_estabelecimento
        ON ' + QUOTENAME(@cat_est) + N'
        WITH STOPLIST = SYSTEM;';
        EXEC sp_executesql @sql_est;
    END
END
GO
