-- IBGE
CREATE UNIQUE INDEX idx_pais_ibge_codigo ON pais_ibge(codigo_ibge);
CREATE UNIQUE INDEX idx_macrorregioes_ibge_codigo ON macrorregioes_ibge(codigo_ibge);
CREATE UNIQUE INDEX idx_uf_ibge_codigo ON uf_ibge(codigo_ibge);
CREATE UNIQUE INDEX idx_microrregioes_ibge_codigo ON microrregioes_ibge(codigo_ibge);
CREATE UNIQUE INDEX idx_municipios_ibge_codigo ON municipios_ibge(codigo_ibge);
CREATE UNIQUE INDEX idx_municipios_alteracoes_codigo ON municipios_alteracoes(codigo_ibge);

-- CNAE
CREATE UNIQUE INDEX idx_secao_id ON Secao_cnae(id);
CREATE UNIQUE INDEX idx_divisao_id ON Divisao_cnae(id);
CREATE UNIQUE INDEX idx_grupo_id ON Grupo_cnae(id);
CREATE UNIQUE INDEX idx_classe_id ON Classe_cnae(id);
CREATE UNIQUE INDEX idx_subclasse_id ON Subclasse_cnae(id);
CREATE INDEX idx_subclasseAtividade_subclasse_id ON SubclasseAtividade_cnae(subclasse_id);

-- UASG
ALTER TABLE uasg ADD FOREIGN KEY (cnpjCpfOrgao) REFERENCES estabelecimento (cnpj);
CREATE UNIQUE INDEX idx_uasg_id ON uasg(codigoUasg);
CREATE INDEX idx_uasg_cnpj_origem ON uasg(cnpjCpfOrgao);
CREATE INDEX idx_uasg_cnpj_vinculado ON uasg(cnpjCpfOrgaoVinculado);
CREATE INDEX idx_uasg_cnpj_superior ON uasg(cnpjCpfOrgaoSuperior);
CREATE INDEX idx_uasg_municipio_ibge ON uasg(codigoMunicipioIbge);
CREATE INDEX idx_uasg_uf ON uasg(siglaUf);