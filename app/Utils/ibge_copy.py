"""Copy IBGE/CNAE hierarchy between Azure SQL databases via two connections.

Azure SQL Database (single-db) rejects cross-database three-part names
(``[other].dbo.table``) with error 40515. This module reads from the live
engine and writes into the staging engine instead of ``05_copy_ibge_from_live.sql``.
"""

from __future__ import annotations

import logging
from typing import Sequence

from sqlalchemy import Engine, MetaData, Table, insert, text

logger = logging.getLogger(__name__)

# Dependency order for INSERT (parents before children).
_IBGE_COPY_SPECS: list[tuple[str, tuple[str, ...]]] = [
    ("pais_ibge", ("codigo_ibge", "nome")),
    ("macrorregioes_ibge", ("codigo_ibge", "nome", "codigo_pais")),
    ("uf_ibge", ("codigo_ibge", "nome", "sigla", "codigo_macro")),
    ("mesorregioes_ibge", ("codigo_ibge", "nome", "codigo_uf")),
    ("microrregioes_ibge", ("codigo_ibge", "nome", "codigo_uf", "codigo_meso")),
    ("regioes_intermediarias_ibge", ("codigo_ibge", "nome", "codigo_uf")),
    ("regioes_imediatas_ibge", ("codigo_ibge", "nome", "codigo_intermediaria")),
    (
        "municipios_ibge",
        (
            "codigo_ibge",
            "nome",
            "codigo_tom",
            "codigo_tse",
            "codigo_meso",
            "codigo_micro",
            "codigo_imediata",
            "codigo_rgint",
            "prefeito",
            "partido",
            "populacao",
            "pib",
            "latitude",
            "longitude",
        ),
    ),
    ("municipios_alteracoes", ("codigo_ibge", "nome_anterior", "nome_atual")),
    (
        "localidades_ibge",
        (
            "cd_localidade",
            "nome",
            "categoria",
            "subcategoria",
            "codigo_municipio",
            "latitude",
            "longitude",
        ),
    ),
    ("Secao_cnae", ("id", "descricao")),
    ("Divisao_cnae", ("id", "descricao", "secao_id")),
    ("Grupo_cnae", ("id", "descricao", "divisao_id")),
    ("Classe_cnae", ("id", "descricao", "grupo_id")),
    ("Subclasse_cnae", ("id", "descricao", "classe_id")),
    ("SubclasseAtividade_cnae", ("subclasse_id", "descricao")),
]

_CLEAR_ORDER: tuple[str, ...] = (
    "localidades_ibge",
    "municipios_alteracoes",
    "municipios_ibge",
    "regioes_imediatas_ibge",
    "regioes_intermediarias_ibge",
    "microrregioes_ibge",
    "mesorregioes_ibge",
    "uf_ibge",
    "macrorregioes_ibge",
    "pais_ibge",
    "SubclasseAtividade_cnae",
    "Subclasse_cnae",
    "Classe_cnae",
    "Grupo_cnae",
    "Divisao_cnae",
    "Secao_cnae",
)

_NOCHECK_TABLES: tuple[str, ...] = (
    "macrorregioes_ibge",
    "uf_ibge",
    "mesorregioes_ibge",
    "microrregioes_ibge",
    "regioes_intermediarias_ibge",
    "regioes_imediatas_ibge",
    "municipios_ibge",
    "municipios_alteracoes",
    "localidades_ibge",
    "Divisao_cnae",
    "Grupo_cnae",
    "Classe_cnae",
    "Subclasse_cnae",
    "SubclasseAtividade_cnae",
)

_CHUNK = 2_000


def _table_columns(engine: Engine, table: str) -> set[str]:
    sql = text(
        """
        SELECT COLUMN_NAME
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = :t
        """
    )
    with engine.connect() as conn:
        return {str(r[0]) for r in conn.execute(sql, {"t": table})}


def _require_columns(
    live: Engine,
    staging: Engine,
    table: str,
    columns: Sequence[str],
) -> None:
    live_cols = _table_columns(live, table)
    staging_cols = _table_columns(staging, table)
    if not live_cols:
        raise RuntimeError(
            f"Tabela dbo.{table} ausente no live. "
            "Conclua um yearly + cutover antes do monthly, "
            "ou use --skip ibge."
        )
    if not staging_cols:
        raise RuntimeError(f"Tabela dbo.{table} ausente no staging")
    missing_live = [c for c in columns if c not in live_cols]
    missing_stg = [c for c in columns if c not in staging_cols]
    if missing_live or missing_stg:
        parts: list[str] = []
        if missing_live:
            parts.append(f"live falta {missing_live}")
        if missing_stg:
            parts.append(f"staging falta {missing_stg}")
        raise RuntimeError(
            f"Schema IBGE incompatível em {table}: {'; '.join(parts)}. "
            "Live ainda sem o modelo de 4 geografias — rode yearly no staging "
            "ou --skip ibge no monthly."
        )


def _set_nocheck(conn, enabled: bool) -> None:
    verb = "NOCHECK" if enabled else "WITH CHECK CHECK"
    for table in _NOCHECK_TABLES:
        conn.execute(text(f"ALTER TABLE dbo.[{table}] {verb} CONSTRAINT ALL"))


def copy_ibge_from_live(staging: Engine, live: Engine) -> None:
    """Clear staging IBGE/CNAE tables and reload from the live database."""
    for table, columns in _IBGE_COPY_SPECS:
        _require_columns(live, staging, table, columns)

    logger.info("Clearing staging IBGE/CNAE tables before live copy")
    with staging.begin() as conn:
        _set_nocheck(conn, True)
        for table in _CLEAR_ORDER:
            conn.execute(text(f"DELETE FROM dbo.[{table}]"))

    metadata = MetaData(schema="dbo")
    for table, columns in _IBGE_COPY_SPECS:
        col_list = ", ".join(f"[{c}]" for c in columns)
        select_sql = text(f"SELECT {col_list} FROM dbo.[{table}]")
        with live.connect() as live_conn:
            rows = live_conn.execute(select_sql).mappings().all()
        if not rows:
            logger.info("Copy %s: 0 row(s)", table)
            continue

        target = Table(table, metadata, autoload_with=staging)
        payload = [{c: row[c] for c in columns} for row in rows]
        inserted = 0
        with staging.begin() as stg_conn:
            for i in range(0, len(payload), _CHUNK):
                chunk = payload[i : i + _CHUNK]
                stg_conn.execute(insert(target), chunk)
                inserted += len(chunk)
        logger.info("Copy %s: %s row(s)", table, inserted)

    with staging.begin() as conn:
        _set_nocheck(conn, False)
    logger.info("IBGE/CNAE copy from live finished")
