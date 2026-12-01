-- =============================================================================
-- 02b_backfill_api_indexes.sql
-- ONE-SHOT (SSMS) — indexes that the previous 02/03 omitted vs live tiprocnpjdb.
-- Not run by the orchestrator. Next full pipeline creates these from 02 + 03.
--
-- Use this on staging that already finished the old 02/03/04 (PKs + full-text).
-- Do NOT run 01b or a Receita reload. Do NOT re-run the whole 02/03 for this:
--   * orchestrator --skip receita skips 02
--   * 02 still scans lookups; 03 drops/recreates UASG CNPJ indexes every time
--
-- Each CREATE is IF NOT EXISTS (safe to re-run if SSMS disconnects).
-- Large builds use ONLINE = ON (Azure SQL). If the SKU rejects ONLINE, drop
-- the WITH clause on that statement and re-run — already-created indexes skip.
-- Expect hours on estabelecimento/empresas/socios covering at full volume.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- P0 — API covering (Receita)
-- -----------------------------------------------------------------------------

IF OBJECT_ID('estabelecimento', 'U') IS NOT NULL
   AND COL_LENGTH('estabelecimento', 'cnpj') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('estabelecimento')
         AND name = 'idx_estab_cnpj_cover'
   )
BEGIN
    PRINT CONVERT(varchar(30), SYSDATETIME(), 126) + ' Creating idx_estab_cnpj_cover';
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
    )
    WITH (ONLINE = ON);
    PRINT CONVERT(varchar(30), SYSDATETIME(), 126) + ' Done idx_estab_cnpj_cover';
END
ELSE
    PRINT 'Skip idx_estab_cnpj_cover';
GO

IF OBJECT_ID('empresas', 'U') IS NOT NULL
   AND COL_LENGTH('empresas', 'capital_social') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('empresas')
         AND name = 'idx_empresas_cnpj_basico_cover'
   )
BEGIN
    PRINT CONVERT(varchar(30), SYSDATETIME(), 126) + ' Creating idx_empresas_cnpj_basico_cover';
    CREATE INDEX idx_empresas_cnpj_basico_cover ON empresas(cnpj_basico)
    INCLUDE (
        razao_social,
        ente_federativo_responsavel,
        natureza_juridica,
        porte_empresa,
        capital_social
    )
    WITH (ONLINE = ON);
    PRINT CONVERT(varchar(30), SYSDATETIME(), 126) + ' Done idx_empresas_cnpj_basico_cover';
END
ELSE
    PRINT 'Skip idx_empresas_cnpj_basico_cover';
GO

IF OBJECT_ID('socios', 'U') IS NOT NULL
   AND COL_LENGTH('socios', 'cnpj') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('socios')
         AND name = 'idx_socios_cnpj_cover'
   )
BEGIN
    PRINT CONVERT(varchar(30), SYSDATETIME(), 126) + ' Creating idx_socios_cnpj_cover';
    CREATE INDEX idx_socios_cnpj_cover ON socios(cnpj)
    INCLUDE (nome_socio, qualificacao_socio)
    WITH (ONLINE = ON);
    PRINT CONVERT(varchar(30), SYSDATETIME(), 126) + ' Done idx_socios_cnpj_cover';
END
ELSE
    PRINT 'Skip idx_socios_cnpj_cover';
GO

-- -----------------------------------------------------------------------------
-- P1 — filters omitted from the first 02
-- -----------------------------------------------------------------------------

IF OBJECT_ID('estabelecimento', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('estabelecimento')
         AND name = 'idx_estab_uf'
   )
BEGIN
    PRINT CONVERT(varchar(30), SYSDATETIME(), 126) + ' Creating idx_estab_uf';
    CREATE INDEX idx_estab_uf ON estabelecimento(uf)
    WITH (ONLINE = ON);
    PRINT CONVERT(varchar(30), SYSDATETIME(), 126) + ' Done idx_estab_uf';
END
ELSE
    PRINT 'Skip idx_estab_uf';
GO

IF OBJECT_ID('simples', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('simples')
         AND name = 'idx_simples_cnpj_mei'
   )
BEGIN
    PRINT CONVERT(varchar(30), SYSDATETIME(), 126) + ' Creating idx_simples_cnpj_mei';
    CREATE INDEX idx_simples_cnpj_mei ON simples(cnpj_basico)
    INCLUDE (opcao_mei)
    WITH (ONLINE = ON);
    PRINT CONVERT(varchar(30), SYSDATETIME(), 126) + ' Done idx_simples_cnpj_mei';
END
ELSE
    PRINT 'Skip idx_simples_cnpj_mei';
GO

-- -----------------------------------------------------------------------------
-- P2
-- -----------------------------------------------------------------------------

IF OBJECT_ID('empresas', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('empresas')
         AND name = 'idx_empresas_porte'
   )
BEGIN
    PRINT CONVERT(varchar(30), SYSDATETIME(), 126) + ' Creating idx_empresas_porte';
    CREATE INDEX idx_empresas_porte ON empresas(porte_empresa)
    WITH (ONLINE = ON);
    PRINT CONVERT(varchar(30), SYSDATETIME(), 126) + ' Done idx_empresas_porte';
END
ELSE
    PRINT 'Skip idx_empresas_porte';
GO

IF OBJECT_ID('uasg', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('uasg') AND name = 'idx_uasg_cnpj_cover'
   )
BEGIN
    PRINT CONVERT(varchar(30), SYSDATETIME(), 126) + ' Creating idx_uasg_cnpj_cover';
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
    PRINT CONVERT(varchar(30), SYSDATETIME(), 126) + ' Done idx_uasg_cnpj_cover';
END
ELSE
    PRINT 'Skip idx_uasg_cnpj_cover';
GO

-- -----------------------------------------------------------------------------
-- P3 — CNAE hierarchy FK indexes (tiny)
-- -----------------------------------------------------------------------------

IF OBJECT_ID('Divisao_cnae', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('Divisao_cnae')
         AND name = 'idx_divisao_secao'
   )
    CREATE INDEX idx_divisao_secao ON Divisao_cnae(secao_id);
ELSE
    PRINT 'Skip idx_divisao_secao';
GO

IF OBJECT_ID('Grupo_cnae', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('Grupo_cnae')
         AND name = 'idx_grupo_divisao'
   )
    CREATE INDEX idx_grupo_divisao ON Grupo_cnae(divisao_id);
ELSE
    PRINT 'Skip idx_grupo_divisao';
GO

IF OBJECT_ID('Classe_cnae', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('Classe_cnae')
         AND name = 'idx_classe_grupo'
   )
    CREATE INDEX idx_classe_grupo ON Classe_cnae(grupo_id);
ELSE
    PRINT 'Skip idx_classe_grupo';
GO

IF OBJECT_ID('Subclasse_cnae', 'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM sys.indexes
       WHERE object_id = OBJECT_ID('Subclasse_cnae')
         AND name = 'idx_subclasse_classe'
   )
    CREATE INDEX idx_subclasse_classe ON Subclasse_cnae(classe_id);
ELSE
    PRINT 'Skip idx_subclasse_classe';
GO

PRINT CONVERT(varchar(30), SYSDATETIME(), 126) + ' 02b_backfill_api_indexes finished';
GO
