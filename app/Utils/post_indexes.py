"""Named indexes created by 02/03; --post-only drops them before recreate.

PKs and full-text are not in this list. 02 adds missing PKs; 04 drops and
rebuilds FT. ALTER INDEX REBUILD is not used: a leftover index from a failed
pipeline may be incomplete, so DROP + CREATE is the rebuild.
"""

from __future__ import annotations

import logging

from sqlalchemy import Engine

logger = logging.getLogger(__name__)

# (table, index) as created in 02_post_upload_receita.sql / 03_post_upload_indexes.sql.
PIPELINE_POST_INDEXES: tuple[tuple[str, str], ...] = (
    ("estabelecimento", "idx_estab_cnpj_basico"),
    ("estabelecimento", "idx_estab_municipio"),
    ("estabelecimento", "idx_estab_cep"),
    ("estabelecimento", "idx_estab_cnae_fiscal"),
    ("estabelecimento", "idx_estab_uf"),
    ("estabelecimento", "idx_estab_cnpj_cover"),
    ("empresas", "idx_empresas_natureza"),
    ("empresas", "idx_empresas_porte"),
    ("empresas", "idx_empresas_cnpj_basico_cover"),
    ("simples", "idx_simples_cnpj_mei"),
    ("socios", "idx_socios_cnpj"),
    ("socios", "idx_socios_cnpj_basico"),
    ("socios", "idx_socios_cnpj_cover"),
    ("estabelecimento_cnae", "UQ_estabelecimento_cnae"),
    ("estabelecimento_cnae", "idx_estabelecimento_cnae_codigo"),
    ("localidades_ibge", "idx_localidades_ibge_municipio"),
    ("municipios_ibge", "idx_municipios_ibge_tom"),
    ("Divisao_cnae", "idx_divisao_secao"),
    ("Grupo_cnae", "idx_grupo_divisao"),
    ("Classe_cnae", "idx_classe_grupo"),
    ("Subclasse_cnae", "idx_subclasse_classe"),
    ("uasg", "idx_uasg_cnpj_origem"),
    ("uasg", "idx_uasg_cnpj_vinculado"),
    ("uasg", "idx_uasg_cnpj_superior"),
    ("uasg", "idx_uasg_municipio_ibge"),
    ("uasg", "idx_uasg_uf"),
    ("uasg", "idx_uasg_cnpj_cover"),
)


def _quoted_identifier(value: str) -> str:
    return "[" + value.replace("]", "]]") + "]"


def drop_pipeline_post_indexes(engine: Engine) -> None:
    """Drop 02/03 named indexes when present so the next 02/03 recreate them."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        for table, index_name in PIPELINE_POST_INDEXES:
            table_ident = _quoted_identifier(table)
            index_ident = _quoted_identifier(index_name)
            logger.info("Post-only: DROP INDEX IF EXISTS %s ON %s", index_name, table)
            conn.exec_driver_sql(
                f"DROP INDEX IF EXISTS {index_ident} ON dbo.{table_ident}"
            )
