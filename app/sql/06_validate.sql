-- =============================================================================
-- 06_validate.sql
-- SELECT-only validation / smoke checks (printable)
-- socios / computed cnpj may be absent if 02 was skipped
-- =============================================================================

-- Receita + UASG + IBGE geo (tables from 01)
SELECT 'empresas' AS tabela, COUNT(*) AS qtd FROM empresas
UNION ALL
SELECT 'estabelecimento', COUNT(*) FROM estabelecimento
UNION ALL
SELECT 'simples', COUNT(*) FROM simples
UNION ALL
SELECT 'estabelecimento_cnae', COUNT(*) FROM estabelecimento_cnae
UNION ALL
SELECT 'uasg', COUNT(*) FROM uasg
UNION ALL
SELECT 'cnae', COUNT(*) FROM cnae
UNION ALL
SELECT 'motivo', COUNT(*) FROM motivo
UNION ALL
SELECT 'municipio', COUNT(*) FROM municipio
UNION ALL
SELECT 'natureza_juridica', COUNT(*) FROM natureza_juridica
UNION ALL
SELECT 'pais', COUNT(*) FROM pais
UNION ALL
SELECT 'qualificacao_socio', COUNT(*) FROM qualificacao_socio
UNION ALL
SELECT 'porte_empresa', COUNT(*) FROM porte_empresa
UNION ALL
SELECT 'matriz_filial', COUNT(*) FROM matriz_filial
UNION ALL
SELECT 'pais_ibge', COUNT(*) FROM pais_ibge
UNION ALL
SELECT 'macrorregioes_ibge', COUNT(*) FROM macrorregioes_ibge
UNION ALL
SELECT 'uf_ibge', COUNT(*) FROM uf_ibge
UNION ALL
SELECT 'municipios_ibge', COUNT(*) FROM municipios_ibge
UNION ALL
SELECT 'mesorregioes_ibge', COUNT(*) FROM mesorregioes_ibge
UNION ALL
SELECT 'microrregioes_ibge', COUNT(*) FROM microrregioes_ibge
UNION ALL
SELECT 'regioes_intermediarias_ibge', COUNT(*) FROM regioes_intermediarias_ibge
UNION ALL
SELECT 'regioes_imediatas_ibge', COUNT(*) FROM regioes_imediatas_ibge
UNION ALL
SELECT 'municipios_alteracoes', COUNT(*) FROM municipios_alteracoes
UNION ALL
SELECT 'localidades_ibge', COUNT(*) FROM localidades_ibge
UNION ALL
SELECT 'Secao_cnae', COUNT(*) FROM Secao_cnae
UNION ALL
SELECT 'Divisao_cnae', COUNT(*) FROM Divisao_cnae
UNION ALL
SELECT 'Grupo_cnae', COUNT(*) FROM Grupo_cnae
UNION ALL
SELECT 'Classe_cnae', COUNT(*) FROM Classe_cnae
UNION ALL
SELECT 'Subclasse_cnae', COUNT(*) FROM Subclasse_cnae
UNION ALL
SELECT 'SubclasseAtividade_cnae', COUNT(*) FROM SubclasseAtividade_cnae;
GO

IF OBJECT_ID('socios', 'U') IS NOT NULL
    SELECT 'socios' AS tabela, COUNT(*) AS qtd FROM socios;
ELSE
    SELECT 'socios' AS tabela, CAST(NULL AS INT) AS qtd;
GO

-- Municipios missing geography FKs / coordinates
SELECT
    SUM(CASE WHEN codigo_meso IS NULL THEN 1 ELSE 0 END) AS sem_meso,
    SUM(CASE WHEN codigo_micro IS NULL THEN 1 ELSE 0 END) AS sem_micro,
    SUM(CASE WHEN codigo_imediata IS NULL THEN 1 ELSE 0 END) AS sem_imediata,
    SUM(CASE WHEN codigo_rgint IS NULL THEN 1 ELSE 0 END) AS sem_rgint,
    SUM(CASE WHEN latitude IS NULL THEN 1 ELSE 0 END) AS sem_lat,
    SUM(CASE WHEN longitude IS NULL THEN 1 ELSE 0 END) AS sem_lon
FROM municipios_ibge;
GO

-- Primary CNAE rows vs estabelecimento (0 if post 02 skipped)
SELECT
    (SELECT COUNT(*) FROM estabelecimento_cnae WHERE is_primario = 1) AS cnae_primario,
    (SELECT COUNT(*) FROM estabelecimento) AS estabelecimento;
GO

IF COL_LENGTH('estabelecimento', 'cnpj') IS NOT NULL
    SELECT TOP 1 cnpj FROM estabelecimento;
ELSE
    SELECT CAST(NULL AS NVARCHAR(14)) AS cnpj;
GO

SELECT
    (SELECT COUNT(*) FROM localidades_ibge) AS localidades,
    (SELECT COUNT(*) FROM municipios_ibge) AS municipios;
GO

IF COL_LENGTH('estabelecimento', 'cnpj') IS NOT NULL
    SELECT TOP 5 cnpj
    FROM estabelecimento
    WHERE cnpj > '00000000000000'
    ORDER BY cnpj;
ELSE
    SELECT CAST(NULL AS NVARCHAR(14)) AS cnpj
    WHERE 1 = 0;
GO

-- Referential completeness (truncated BULK INSERT leaves prefix-only heaps)
SELECT
    (SELECT COUNT_BIG(*) FROM empresas e
     WHERE NOT EXISTS (
         SELECT 1 FROM estabelecimento s
         WHERE s.cnpj_basico = e.cnpj_basico AND s.matriz_filial = '1'
     )) AS empresas_sem_matriz,
    (SELECT COUNT_BIG(*) FROM estabelecimento s
     WHERE NOT EXISTS (
         SELECT 1 FROM empresas e WHERE e.cnpj_basico = s.cnpj_basico
     )) AS estabelecimento_sem_empresa,
    (SELECT COUNT_BIG(*) FROM simples sm
     WHERE NOT EXISTS (
         SELECT 1 FROM empresas e WHERE e.cnpj_basico = sm.cnpj_basico
     )) AS simples_sem_empresa;
GO

IF OBJECT_ID('socios', 'U') IS NOT NULL
    SELECT COUNT_BIG(*) AS socios_sem_estabelecimento
    FROM socios so
    WHERE NOT EXISTS (
        SELECT 1 FROM estabelecimento s WHERE s.cnpj_basico = so.cnpj_basico
    );
ELSE
    SELECT CAST(NULL AS BIGINT) AS socios_sem_estabelecimento;
GO

SELECT
    SUM(CASE WHEN is_primario = 1 THEN 1 ELSE 0 END) AS cnae_primario,
    SUM(CASE WHEN is_primario = 0 THEN 1 ELSE 0 END) AS cnae_secundario,
    (SELECT COUNT_BIG(*) FROM estabelecimento
     WHERE cnae_fiscal_secundaria IS NOT NULL
       AND LTRIM(RTRIM(cnae_fiscal_secundaria)) <> '') AS estab_com_secundaria
FROM estabelecimento_cnae;
GO

SELECT
    CASE WHEN EXISTS (
        SELECT 1 FROM sys.key_constraints
        WHERE parent_object_id = OBJECT_ID('empresas')
          AND type = 'PK' AND name = 'PK_empresas'
    ) THEN 1 ELSE 0 END AS pk_empresas,
    CASE WHEN EXISTS (
        SELECT 1 FROM sys.key_constraints
        WHERE parent_object_id = OBJECT_ID('estabelecimento')
          AND type = 'PK' AND name = 'PK_estabelecimento'
    ) THEN 1 ELSE 0 END AS pk_estabelecimento,
    CASE WHEN EXISTS (
        SELECT 1 FROM sys.key_constraints
        WHERE parent_object_id = OBJECT_ID('simples')
          AND type = 'PK' AND name = 'PK_simples'
    ) THEN 1 ELSE 0 END AS pk_simples;
GO
