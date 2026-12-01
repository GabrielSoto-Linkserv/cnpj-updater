--ESTABELECIMENTO
ALTER TABLE estabelecimento ADD cnpj AS (cnpj_basico + cnpj_ordem + cnpj_dv) PERSISTED NOT NULL;

SELECT *
INTO estabelecimento_copy
FROM estabelecimento
WHERE 1 = 0;

ALTER TABLE estabelecimento_copy ADD PRIMARY KEY (cnpj);
CREATE UNIQUE INDEX idx_estab_cnpj ON estabelecimento_copy(cnpj);
CREATE INDEX idx_estab_cnpj_basico ON estabelecimento_copy(cnpj_basico);
CREATE INDEX idx_estab_uf ON estabelecimento_copy(uf);
CREATE INDEX idx_estab_municipio ON estabelecimento_copy(municipio);
CREATE INDEX idx_estab_cnae_fiscal ON estabelecimento_copy(cnae_fiscal);

INSERT INTO estabelecimento_copy
SELECT *
FROM estabelecimento;

DROP TABLE estabelecimento;
EXEC sp_rename 'estabelecimento_copy', 'estabelecimento';

-- EMPRESAS
ALTER TABLE empresas ADD capital_social DECIMAL(18,2);
UPDATE empresas
SET capital_social = TRY_CAST(REPLACE(capital_social_str, ',', '.') AS DECIMAL(18,2));
ALTER TABLE empresas DROP COLUMN capital_social_str;

SELECT *
INTO empresas_copy
FROM empresas
WHERE 1 = 0;

ALTER TABLE empresas_copy ALTER COLUMN cnpj_basico VARCHAR(8) NOT NULL;
ALTER TABLE empresas_copy ADD PRIMARY KEY (cnpj_basico);

CREATE UNIQUE INDEX idx_empresas_cnpj_basico ON empresas_copy(cnpj_basico);
CREATE INDEX idx_empresas_razao_social ON empresas_copy(razao_social);
CREATE INDEX idx_empresas_natureza ON empresas_copy(natureza_juridica);
CREATE INDEX idx_empresas_porte ON empresas_copy(porte_empresa);

INSERT INTO empresas_copy
SELECT *
FROM empresas;

drop table empresas
EXEC sp_rename 'empresas_copy', 'empresas';


-- SIMPLES
SELECT *
INTO simples_copy
FROM simples
WHERE 1 = 0;

ALTER TABLE simples_copy ALTER COLUMN cnpj_basico VARCHAR(8) NOT NULL;
ALTER TABLE simples_copy ADD PRIMARY KEY (cnpj_basico);
CREATE UNIQUE INDEX idx_simples_copy_cnpj ON simples_copy(cnpj_basico);
CREATE INDEX idx_simples_opcao_simples ON simples_copy(opcao_simples);
CREATE INDEX idx_simples_opcao_mei ON simples_copy(opcao_mei);

INSERT INTO simples_copy
SELECT *
FROM simples;

DROP TABLE simples;
EXEC sp_rename 'simples_copy', 'simples';

-- SOCIOS
SELECT *
INTO socios
FROM socios_original
WHERE 1 = 0;

ALTER TABLE socios ADD cnpj VARCHAR(14);
CREATE INDEX idx_socios_cnpj_basico ON socios(cnpj_basico);
CREATE INDEX idx_socios_cnpj ON socios(cnpj);

IF OBJECT_ID('socios', 'U') IS NULL
INSERT INTO socios
SELECT s.*, e.cnpj
FROM socios_original s
JOIN estabelecimento e ON e.cnpj_basico = s.cnpj_basico
WHERE e.matriz_filial = '1';

DROP TABLE socios_original;
EXEC sp_rename 'socios_original', 'socios';

-- AUXILIARES
ALTER TABLE cnae ADD PRIMARY KEY (codigo);
CREATE UNIQUE INDEX idx_cnae_codigo ON cnae(codigo);
ALTER TABLE municipio ADD PRIMARY KEY (codigo);
CREATE UNIQUE INDEX idx_municipio_codigo ON municipio(codigo);
ALTER TABLE motivo ADD PRIMARY KEY (codigo);
CREATE UNIQUE INDEX idx_motivo_codigo ON motivo(codigo);
ALTER TABLE natureza_juridica ADD PRIMARY KEY (codigo);
CREATE UNIQUE INDEX idx_natureza_codigo ON natureza_juridica(codigo);
ALTER TABLE pais ADD PRIMARY KEY (codigo);
CREATE UNIQUE INDEX idx_pais_codigo ON pais(codigo);
ALTER TABLE qualificacao_socio ADD PRIMARY KEY (codigo);
CREATE UNIQUE INDEX idx_qualificacao_codigo ON qualificacao_socio(codigo);
ALTER TABLE porte_empresa ADD PRIMARY KEY (codigo);
CREATE UNIQUE INDEX idx_porte_empresa_codigo ON porte_empresa(codigo);
ALTER TABLE matriz_filial ADD PRIMARY KEY (codigo);
CREATE UNIQUE INDEX idx_matriz_filial_codigo ON porte_empresa(codigo);