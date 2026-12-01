-- CRIACAO DAS TABELAS POR FONTE

-- DADOS RECEITA = DADOS DE CNPJ PROVENIENTES DA RECEITA FEDERAL
IF OBJECT_ID('empresas', 'U') IS NULL
CREATE TABLE empresas (
    cnpj_basico NVARCHAR(8) NOT NULL,
    razao_social NVARCHAR(200),
    natureza_juridica NVARCHAR(4),
    qualificacao_responsavel NVARCHAR(2),
    capital_social_str NVARCHAR(20),
    porte_empresa NVARCHAR(2),
    ente_federativo_responsavel NVARCHAR(50)
);

IF OBJECT_ID('estabelecimento', 'U') IS NULL
CREATE TABLE estabelecimento (
     cnpj_basico NVARCHAR(8) NOT NULL,
     cnpj_ordem NVARCHAR(4),
     cnpj_dv NVARCHAR(2),
     matriz_filial NVARCHAR(1),
     nome_fantasia NVARCHAR(200),
     situacao_cadastral NVARCHAR(2),
     data_situacao_cadastral NVARCHAR(8),
     motivo_situacao_cadastral NVARCHAR(2),
     nome_cidade_exterior NVARCHAR(200),
     pais NVARCHAR(3),
     data_inicio_atividades NVARCHAR(8),
     cnae_fiscal NVARCHAR(7),
     cnae_fiscal_secundaria NVARCHAR(1000),
     tipo_logradouro NVARCHAR(20),
     logradouro NVARCHAR(200),
     numero NVARCHAR(10),
     complemento NVARCHAR(200),
     bairro NVARCHAR(200),
     cep NVARCHAR(8),
     uf NVARCHAR(2),
     municipio NVARCHAR(4),
     ddd1 NVARCHAR(4),
     telefone1 NVARCHAR(8),
     ddd2 NVARCHAR(4),
     telefone2 NVARCHAR(8),
     ddd_fax NVARCHAR(4),
     fax NVARCHAR(8),
     correio_eletronico NVARCHAR(200),
     situacao_especial NVARCHAR(200),
     data_situacao_especial NVARCHAR(8)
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

IF OBJECT_ID('municipio', 'U') IS NULL
CREATE TABLE municipio (
    codigo NVARCHAR(4) NOT NULL,
    descricao NVARCHAR(200)
);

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
    codigo VARCHAR(2) NOT NULL,
    descricao NVARCHAR(50) NOT NULL
);

IF OBJECT_ID('natureza_juridica', 'U') IS NULL
CREATE TABLE natureza_juridica (
    codigo VARCHAR(4) NOT NULL,
    descricao NVARCHAR(200) NOT NULL
);

IF OBJECT_ID('matriz_filial', 'U') IS NULL
CREATE TABLE matriz_filial (
    codigo VARCHAR(2) NOT NULL,
    descricao NVARCHAR(100) NOT NULL
);

-- IBGE
-- LOCALIDADES = DADOS DE MUNICIPIOS, MICRORREGIOES, UF, PAIS, ETC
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

IF OBJECT_ID('microrregioes_ibge', 'U') IS NULL
CREATE TABLE microrregioes_ibge (
    codigo_ibge VARCHAR(6) PRIMARY KEY NOT NULL,
    nome VARCHAR(100) NOT NULL,
    codigo_uf VARCHAR(2),
    FOREIGN KEY (codigo_uf) REFERENCES uf_ibge(codigo_ibge)
);

IF OBJECT_ID('municipios_ibge', 'U') IS NULL
CREATE TABLE municipios_ibge (
    codigo_ibge VARCHAR(7) PRIMARY KEY NOT NULL,
    nome VARCHAR(100) NOT NULL,
    codigo_tom VARCHAR(5),
    codigo_tse VARCHAR(6),
    codigo_micro VARCHAR(6),
    prefeito VARCHAR(255),
    partido VARCHAR(100),
    populacao INT,
    pib DECIMAL(19, 4),
    FOREIGN KEY (codigo_micro) REFERENCES microrregioes_ibge(codigo_ibge)
);

-- ALTERACOES TOPONIMICAS MUNICIPAIS
IF OBJECT_ID('municipios_alteracoes', 'U') IS NULL
CREATE TABLE municipios_alteracoes (
    codigo_ibge VARCHAR(7) PRIMARY KEY NOT NULL,
    nome_anterior VARCHAR(100) NOT NULL,
    nome_atual VARCHAR(100) NOT NULL,
    FOREIGN KEY (codigo_ibge) REFERENCES municipios_ibge(codigo_ibge)
);

-- CNAE = TABELA MAIS COMPLETA EM RELACAO AO CNAE, COM HIERARQUIA E ATIVIDADES DESCRITAS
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

-- DADOS ABERTOS COMPRAS GOV
-- UASG = RELACAO UASG -> CNPJ
IF OBJECT_ID('uasg', 'U') IS NULL
CREATE TABLE uasg (
    codigoUasg VARCHAR(6) PRIMARY KEY NOT NULL,
    nomeUasg VARCHAR(255),
    siglaUf VARCHAR(2),
    codigoMunicipio VARCHAR(5),
    codigoMunicipioIbge VARCHAR(7),
    nomeMunicipioIbge VARCHAR(255),
    codigoUnidadePolo VARCHAR(6),
    nomeUnidadePolo VARCHAR(255),
    codigoOrgao VARCHAR(5),
    cnpjCpfOrgao VARCHAR(14) NOT NULL,
    cnpjCpfOrgaoVinculado VARCHAR(14),
    cnpjCpfOrgaoSuperior VARCHAR(14)
);