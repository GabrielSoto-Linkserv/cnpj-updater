-- =============================================================================
-- 05_copy_ibge_from_live.sql
-- REFERENCE ONLY for SQL Server / Managed Instance that support three-part names.
--
-- Azure SQL Database (single database) REJECTS cross-database references
-- such as [tiprocnpjdb].dbo.pais_ibge with error 40515.
-- The monthly orchestrator therefore copies via Python dual connection:
--   app.Utils.ibge_copy.copy_ibge_from_live(staging_engine, live_engine)
--
-- Live must already have the four-geography schema (yearly cutover first).
-- Placeholder: {{LIVE_DB}}
-- =============================================================================
-- LIVE_DB placeholder: {{LIVE_DB}}  /  $(LIVE_DB)
-- =============================================================================

SET NOCOUNT ON;
SET XACT_ABORT ON;

BEGIN TRANSACTION;

-- Disable FKs on target tables (order-independent truncate/insert)
ALTER TABLE macrorregioes_ibge NOCHECK CONSTRAINT ALL;
ALTER TABLE uf_ibge NOCHECK CONSTRAINT ALL;
ALTER TABLE mesorregioes_ibge NOCHECK CONSTRAINT ALL;
ALTER TABLE microrregioes_ibge NOCHECK CONSTRAINT ALL;
ALTER TABLE regioes_intermediarias_ibge NOCHECK CONSTRAINT ALL;
ALTER TABLE regioes_imediatas_ibge NOCHECK CONSTRAINT ALL;
ALTER TABLE municipios_ibge NOCHECK CONSTRAINT ALL;
ALTER TABLE municipios_alteracoes NOCHECK CONSTRAINT ALL;
ALTER TABLE localidades_ibge NOCHECK CONSTRAINT ALL;
ALTER TABLE Divisao_cnae NOCHECK CONSTRAINT ALL;
ALTER TABLE Grupo_cnae NOCHECK CONSTRAINT ALL;
ALTER TABLE Classe_cnae NOCHECK CONSTRAINT ALL;
ALTER TABLE Subclasse_cnae NOCHECK CONSTRAINT ALL;
ALTER TABLE SubclasseAtividade_cnae NOCHECK CONSTRAINT ALL;

-- Clear in reverse dependency order
DELETE FROM localidades_ibge;
DELETE FROM municipios_alteracoes;
DELETE FROM municipios_ibge;
DELETE FROM regioes_imediatas_ibge;
DELETE FROM regioes_intermediarias_ibge;
DELETE FROM microrregioes_ibge;
DELETE FROM mesorregioes_ibge;
DELETE FROM uf_ibge;
DELETE FROM macrorregioes_ibge;
DELETE FROM pais_ibge;

DELETE FROM SubclasseAtividade_cnae;
DELETE FROM Subclasse_cnae;
DELETE FROM Classe_cnae;
DELETE FROM Grupo_cnae;
DELETE FROM Divisao_cnae;
DELETE FROM Secao_cnae;

-- Insert in dependency order from live DB
INSERT INTO pais_ibge (codigo_ibge, nome)
SELECT codigo_ibge, nome
FROM [{{LIVE_DB}}].dbo.pais_ibge;

INSERT INTO macrorregioes_ibge (codigo_ibge, nome, codigo_pais)
SELECT codigo_ibge, nome, codigo_pais
FROM [{{LIVE_DB}}].dbo.macrorregioes_ibge;

INSERT INTO uf_ibge (codigo_ibge, nome, sigla, codigo_macro)
SELECT codigo_ibge, nome, sigla, codigo_macro
FROM [{{LIVE_DB}}].dbo.uf_ibge;

INSERT INTO mesorregioes_ibge (codigo_ibge, nome, codigo_uf)
SELECT codigo_ibge, nome, codigo_uf
FROM [{{LIVE_DB}}].dbo.mesorregioes_ibge;

INSERT INTO microrregioes_ibge (codigo_ibge, nome, codigo_uf, codigo_meso)
SELECT codigo_ibge, nome, codigo_uf, codigo_meso
FROM [{{LIVE_DB}}].dbo.microrregioes_ibge;

INSERT INTO regioes_intermediarias_ibge (codigo_ibge, nome, codigo_uf)
SELECT codigo_ibge, nome, codigo_uf
FROM [{{LIVE_DB}}].dbo.regioes_intermediarias_ibge;

INSERT INTO regioes_imediatas_ibge (codigo_ibge, nome, codigo_intermediaria)
SELECT codigo_ibge, nome, codigo_intermediaria
FROM [{{LIVE_DB}}].dbo.regioes_imediatas_ibge;

INSERT INTO municipios_ibge (
    codigo_ibge, nome, codigo_tom, codigo_tse,
    codigo_meso, codigo_micro, codigo_imediata, codigo_rgint,
    prefeito, partido, populacao, pib, latitude, longitude
)
SELECT
    codigo_ibge, nome, codigo_tom, codigo_tse,
    codigo_meso, codigo_micro, codigo_imediata, codigo_rgint,
    prefeito, partido, populacao, pib, latitude, longitude
FROM [{{LIVE_DB}}].dbo.municipios_ibge;

INSERT INTO municipios_alteracoes (codigo_ibge, nome_anterior, nome_atual)
SELECT codigo_ibge, nome_anterior, nome_atual
FROM [{{LIVE_DB}}].dbo.municipios_alteracoes;

INSERT INTO localidades_ibge (
    cd_localidade, nome, categoria, subcategoria,
    codigo_municipio, latitude, longitude
)
SELECT
    cd_localidade, nome, categoria, subcategoria,
    codigo_municipio, latitude, longitude
FROM [{{LIVE_DB}}].dbo.localidades_ibge;

INSERT INTO Secao_cnae (id, descricao)
SELECT id, descricao
FROM [{{LIVE_DB}}].dbo.Secao_cnae;

INSERT INTO Divisao_cnae (id, descricao, secao_id)
SELECT id, descricao, secao_id
FROM [{{LIVE_DB}}].dbo.Divisao_cnae;

INSERT INTO Grupo_cnae (id, descricao, divisao_id)
SELECT id, descricao, divisao_id
FROM [{{LIVE_DB}}].dbo.Grupo_cnae;

INSERT INTO Classe_cnae (id, descricao, grupo_id)
SELECT id, descricao, grupo_id
FROM [{{LIVE_DB}}].dbo.Classe_cnae;

INSERT INTO Subclasse_cnae (id, descricao, classe_id)
SELECT id, descricao, classe_id
FROM [{{LIVE_DB}}].dbo.Subclasse_cnae;

INSERT INTO SubclasseAtividade_cnae (subclasse_id, descricao)
SELECT subclasse_id, descricao
FROM [{{LIVE_DB}}].dbo.SubclasseAtividade_cnae;

-- Re-enable and check FKs
ALTER TABLE macrorregioes_ibge WITH CHECK CHECK CONSTRAINT ALL;
ALTER TABLE uf_ibge WITH CHECK CHECK CONSTRAINT ALL;
ALTER TABLE mesorregioes_ibge WITH CHECK CHECK CONSTRAINT ALL;
ALTER TABLE microrregioes_ibge WITH CHECK CHECK CONSTRAINT ALL;
ALTER TABLE regioes_intermediarias_ibge WITH CHECK CHECK CONSTRAINT ALL;
ALTER TABLE regioes_imediatas_ibge WITH CHECK CHECK CONSTRAINT ALL;
ALTER TABLE municipios_ibge WITH CHECK CHECK CONSTRAINT ALL;
ALTER TABLE municipios_alteracoes WITH CHECK CHECK CONSTRAINT ALL;
ALTER TABLE localidades_ibge WITH CHECK CHECK CONSTRAINT ALL;
ALTER TABLE Divisao_cnae WITH CHECK CHECK CONSTRAINT ALL;
ALTER TABLE Grupo_cnae WITH CHECK CHECK CONSTRAINT ALL;
ALTER TABLE Classe_cnae WITH CHECK CHECK CONSTRAINT ALL;
ALTER TABLE Subclasse_cnae WITH CHECK CHECK CONSTRAINT ALL;
ALTER TABLE SubclasseAtividade_cnae WITH CHECK CHECK CONSTRAINT ALL;

COMMIT TRANSACTION;
GO
