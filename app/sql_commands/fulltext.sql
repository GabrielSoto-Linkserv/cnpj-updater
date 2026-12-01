CREATE FULLTEXT CATALOG ft_catalog AS DEFAULT;

CREATE FULLTEXT INDEX ON empresas (
    razao_social LANGUAGE 1046
)
KEY INDEX idx_empresas_cnpj_basico
WITH STOPLIST = SYSTEM;

CREATE FULLTEXT INDEX ON empresas (
    nome_fantasia LANGUAGE 1046
)
KEY INDEX idx_estabelecimento
WITH STOPLIST = SYSTEM;
