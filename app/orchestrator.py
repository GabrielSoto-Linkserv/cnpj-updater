"""Dual-cadence CNPJ database pipeline (monthly / yearly)."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from sqlalchemy import Engine

from app.Extractors.ibge_extractor import IbgeExtractor
from app.Extractors.receita_extractor import ReceitaExtractor
from app.Extractors.uasg_extractor import UasgExtractor
from app.Utils.bcp import LARGE_TABLES, LOOKUP_TABLES, load_csv_manifest
from app.Utils.blob_bulk import (
    run_blob_bulk,
    run_blob_load_only,
    run_blob_upload_only,
)
from app.Utils.db import get_engine, load_db_settings
from app.Utils.ibge_copy import copy_ibge_from_live
from app.Utils.paths import SQL_DIR, ensure_dirs
from app.Utils.post_indexes import drop_pipeline_post_indexes
from app.Utils.seed import seed_lookups
from app.Utils.sql_runner import run_sql_file

logger = logging.getLogger(__name__)

Cadence = Literal["monthly", "yearly"]

SKIP_CHOICES: frozenset[str] = frozenset(
    {
        "schema",
        "ibge",
        "ibge_api",
        "ibge_cnae",
        "ibge_enrich",
        "ibge_kml",
        "receita",
        "uasg",
        "post",
    }
)


def _default_month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def _parse_month(month: str) -> str:
    if not month or len(month) != 7 or month[4] != "-":
        raise ValueError(f"month must look like 'YYYY-MM', got {month!r}")
    try:
        datetime.strptime(month, "%Y-%m")
    except ValueError as exc:
        raise ValueError(f"invalid month {month!r}") from exc
    return month


def _arg_month(month: str) -> str:
    try:
        return _parse_month(month)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _parse_skip(raw: list[str] | None) -> set[str]:
    """Parse --skip values (comma-separated and/or repeated flags)."""
    result: set[str] = set()
    for item in raw or []:
        for part in item.split(","):
            token = part.strip().lower()
            if not token:
                continue
            if token not in SKIP_CHOICES:
                raise argparse.ArgumentTypeError(
                    f"invalid --skip {token!r}; choices: "
                    + ", ".join(sorted(SKIP_CHOICES))
                )
            result.add(token)
    return result


def _validate_skip(skip: set[str]) -> None:
    """Reject or warn on skip combinations that leave schema/constraints inconsistent.

    Schema may ALTER COLUMN / clear IBGE geography codes; post creates PKs,
    FKs and type-aligns UASG. Skipping the dependent step while running the
    mutating step is unsafe.
    """
    errors: list[str] = []

    # Receita BULK INSERT leaves heaps; post adds computed cnpj, PKs, FKs
    if "receita" not in skip and "post" in skip:
        errors.append(
            "--skip post after Receita bulk load leaves tables without PK/FK "
            "(and estabelecimento.cnpj). Omit --skip post, or also "
            "--skip receita if you only want schema/IBGE/UASG."
        )

    # Fine-grained IBGE skips require the yearly IBGE block to run
    ibge_parts = {"ibge_api", "ibge_cnae", "ibge_enrich", "ibge_kml"}
    if skip & ibge_parts and "ibge" in skip:
        errors.append(
            "--skip ibge already skips all IBGE steps; do not combine with "
            + ", ".join(sorted(skip & ibge_parts))
        )

    if errors:
        raise ValueError("Unsafe --skip combination:\n- " + "\n- ".join(errors))

    # Soft warnings (idempotent after first migration, but easy to misuse)
    if "schema" not in skip and "ibge" in skip:
        logger.warning(
            "--skip ibge with schema enabled: 01_create_tables may still "
            "ALTER/clear IBGE geography if microrregiao width is wrong. "
            "Prefer --skip schema,ibge when IBGE data must stay untouched."
        )
    if "uasg" not in skip and "post" in skip:
        logger.warning(
            "--skip post with UASG load: FK_uasg_estabelecimento is not created "
            "until post (03). Re-run without --skip post when estabelecimento "
            "is ready."
        )


def _sql(name: str) -> Path:
    path = SQL_DIR / name
    if not path.is_file():
        raise FileNotFoundError(f"SQL file not found: {path}")
    return path


def _require_live_database() -> str:
    settings = load_db_settings()
    live = (settings.live_database or "").strip()
    if not live:
        raise RuntimeError(
            "DB_LIVE_DATABASE (live_database) is required for monthly IBGE copy"
        )
    return live


def _scalar_int(engine: Engine, sql: str) -> int:
    with engine.connect() as conn:
        value = conn.exec_driver_sql(sql).scalar()
    return int(value or 0)


def _table_rowcount(engine: Engine, table: str) -> int:
    return _scalar_int(engine, f"SELECT COUNT_BIG(*) FROM dbo.[{table}]")


def _has_pk(engine: Engine, table: str, constraint: str) -> bool:
    sql = (
        "SELECT COUNT(*) FROM sys.key_constraints "
        f"WHERE parent_object_id = OBJECT_ID('dbo.{table}') "
        f"AND type = 'PK' AND name = '{constraint}'"
    )
    return _scalar_int(engine, sql) > 0


def _orphan_ratio_limit() -> float:
    raw = os.getenv("RECEITA_ORPHAN_RATIO_LIMIT", "0.01")
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(
            "RECEITA_ORPHAN_RATIO_LIMIT must be a number, "
            f"got {raw!r}"
        ) from exc
    if value < 0:
        raise ValueError("RECEITA_ORPHAN_RATIO_LIMIT must be >= 0")
    return value


def _assert_ratio(
    count: int,
    total: int,
    *,
    label: str,
    limit: float,
) -> None:
    ratio = (count / total) if total else 0.0
    logger.info("%s=%s total=%s ratio=%.4f limit=%.4f", label, count, total, ratio, limit)
    if total > 0 and ratio > limit:
        raise RuntimeError(
            f"{label} {count:,}/{total:,} ({ratio:.2%}) exceeds "
            f"RECEITA_ORPHAN_RATIO_LIMIT={limit:.2%}"
        )


def _assert_receita_loaded(engine: Engine, month: str) -> None:
    """Fail the pipeline if Blob/BULK INSERT did not load every CSV row."""
    manifest = load_csv_manifest(month)
    known = set(LOOKUP_TABLES) | set(LARGE_TABLES)
    missing_required = [name for name in ("empresas", "estabelecimento") if name not in manifest.tables]
    if missing_required:
        raise RuntimeError(
            "CSV manifest is missing required table(s): "
            + ", ".join(missing_required)
        )
    mismatches: list[str] = []
    dropped_after_02 = {"socios_original"}
    for table, item in manifest.tables.items():
        if table not in known:
            continue
        exists = _scalar_int(
            engine,
            "SELECT CASE WHEN OBJECT_ID("
            f"'dbo.{table}', 'U') IS NULL THEN 0 ELSE 1 END",
        )
        if not exists:
            if table in dropped_after_02:
                logger.info(
                    "Receita table %s absent after 02 (expected; rebuilt as socios)",
                    table,
                )
                continue
            mismatches.append(f"{table} missing from database")
            continue
        actual = _table_rowcount(engine, table)
        logger.info(
            "Receita rowcount %s: db=%s expected=%s",
            table,
            f"{actual:,}",
            f"{item.rows:,}",
        )
        if actual != item.rows:
            mismatches.append(
                f"{table} db={actual:,} expected={item.rows:,}"
            )
    if mismatches:
        raise RuntimeError(
            "Receita Blob/BULK INSERT row counts diverge from the CSV "
            "manifest: " + "; ".join(mismatches)
        )


def _assert_receita_integrity(engine: Engine) -> None:
    """Fail when PKs, orphans or secondary CNAE explode look truncated."""
    required_pks = (
        ("empresas", "PK_empresas"),
        ("estabelecimento", "PK_estabelecimento"),
        ("simples", "PK_simples"),
    )
    missing_pk = [
        f"{table}.{constraint}"
        for table, constraint in required_pks
        if not _has_pk(engine, table, constraint)
    ]
    if missing_pk:
        raise RuntimeError(
            "Post-upload 02 did not create required PKs: "
            + ", ".join(missing_pk)
        )

    limit = _orphan_ratio_limit()
    empresas = _table_rowcount(engine, "empresas")
    estabelecimento = _table_rowcount(engine, "estabelecimento")
    simples = _table_rowcount(engine, "simples")

    empresas_sem_matriz = _scalar_int(
        engine,
        "SELECT COUNT_BIG(*) FROM dbo.empresas e "
        "WHERE NOT EXISTS ("
        "  SELECT 1 FROM dbo.estabelecimento s "
        "  WHERE s.cnpj_basico = e.cnpj_basico AND s.matriz_filial = '1'"
        ")",
    )
    estab_sem_empresa = _scalar_int(
        engine,
        "SELECT COUNT_BIG(*) FROM dbo.estabelecimento s "
        "WHERE NOT EXISTS ("
        "  SELECT 1 FROM dbo.empresas e WHERE e.cnpj_basico = s.cnpj_basico"
        ")",
    )
    simples_sem_empresa = _scalar_int(
        engine,
        "SELECT COUNT_BIG(*) FROM dbo.simples sm "
        "WHERE NOT EXISTS ("
        "  SELECT 1 FROM dbo.empresas e WHERE e.cnpj_basico = sm.cnpj_basico"
        ")",
    )
    _assert_ratio(
        empresas_sem_matriz, empresas, label="empresas_sem_matriz", limit=limit
    )
    _assert_ratio(
        estab_sem_empresa,
        estabelecimento,
        label="estabelecimento_sem_empresa",
        limit=limit,
    )
    _assert_ratio(
        simples_sem_empresa, simples, label="simples_sem_empresa", limit=limit
    )

    if _scalar_int(
        engine,
        "SELECT CASE WHEN OBJECT_ID('dbo.socios', 'U') IS NULL THEN 0 ELSE 1 END",
    ):
        socios = _table_rowcount(engine, "socios")
        socios_sem_estab = _scalar_int(
            engine,
            "SELECT COUNT_BIG(*) FROM dbo.socios so "
            "WHERE NOT EXISTS ("
            "  SELECT 1 FROM dbo.estabelecimento s "
            "  WHERE s.cnpj_basico = so.cnpj_basico"
            ")",
        )
        _assert_ratio(
            socios_sem_estab,
            socios,
            label="socios_sem_estabelecimento",
            limit=limit,
        )

    with_secundaria = _scalar_int(
        engine,
        "SELECT COUNT_BIG(*) FROM dbo.estabelecimento "
        "WHERE cnae_fiscal_secundaria IS NOT NULL "
        "AND LTRIM(RTRIM(cnae_fiscal_secundaria)) <> ''",
    )
    cnae_secundario = _scalar_int(
        engine,
        "SELECT COUNT_BIG(*) FROM dbo.estabelecimento_cnae "
        "WHERE is_primario = 0",
    )
    logger.info(
        "CNAE explode: estabelecimentos_com_secundaria=%s "
        "estabelecimento_cnae_secundario=%s",
        with_secundaria,
        cnae_secundario,
    )
    if with_secundaria > 0 and cnae_secundario < 1:
        raise RuntimeError(
            "estabelecimento_cnae has no secondary rows but "
            f"{with_secundaria:,} estabelecimentos have cnae_fiscal_secundaria. "
            "The 02 secondary INSERT likely failed (duplicate codes)."
        )


def _run_post_sql(engine: Engine, *, receita_loaded: bool, month: str) -> None:
    """02/04 only after a successful Receita load; 04 uses autocommit."""
    if receita_loaded:
        logger.info("Post-upload Receita (02_post_upload_receita.sql)")
        run_sql_file(engine, _sql("02_post_upload_receita.sql"))
        _assert_receita_integrity(engine)
    else:
        logger.info("Skipping 02_post_upload_receita (Receita not loaded this run)")

    logger.info("Post-upload indexes / UASG FK (03_post_upload_indexes.sql)")
    run_sql_file(engine, _sql("03_post_upload_indexes.sql"))

    has_pks = _has_pk(engine, "empresas", "PK_empresas") and _has_pk(
        engine, "estabelecimento", "PK_estabelecimento"
    )
    if receita_loaded and has_pks:
        logger.info("Full-text (04_fulltext.sql, autocommit)")
        run_sql_file(engine, _sql("04_fulltext.sql"), autocommit=True)
    else:
        logger.info(
            "Skipping 04_fulltext (receita_loaded=%s pks=%s)",
            receita_loaded,
            has_pks,
        )

    logger.info("Validate (06_validate.sql)")
    run_sql_file(engine, _sql("06_validate.sql"))
    if receita_loaded:
        _assert_receita_loaded(engine, month)


def _run_receita(month: str, *, skip_download: bool) -> None:
    receita = ReceitaExtractor(month)
    if not skip_download:
        logger.info("Downloading Receita zips for %s", month)
        receita.download()
    else:
        logger.info("Skipping Receita download (--skip-download)")
    logger.info("Preparing normalized Receita CSVs for %s", month)
    tables = receita.prepare_csvs()
    logger.info("Uploading CSVs to Blob and loading them with Azure SQL BULK INSERT")
    run_blob_bulk(month, tables)


def run_pipeline(
    cadence: Cadence,
    month: str,
    *,
    skip_download: bool = False,
    retry_blob_upload: bool = False,
    continue_after_blob_upload: bool = False,
    post_only: bool = False,
    skip: set[str] | None = None,
) -> None:
    """
    Run the staging (nome_2) load pipeline.

    Monthly: copy IBGE from live DB via two connections (Azure SQL safe).
    Yearly: IbgeExtractor.first_run() after seed (fail-fast before Receita load).
    Cutover remains MANUAL — see app/sql/07_cutover.md.
    """
    month = _parse_month(month)
    skip = {s.lower() for s in (skip or set())}
    exclusive_modes = [
        name
        for name, enabled in (
            ("--retry-blob-upload", retry_blob_upload),
            ("--continue-after-blob-upload", continue_after_blob_upload),
            ("--post-only", post_only),
        )
        if enabled
    ]
    if len(exclusive_modes) > 1:
        raise ValueError(
            " and ".join(exclusive_modes) + " are mutually exclusive"
        )
    if post_only:
        if skip:
            raise ValueError("--post-only cannot be combined with --skip")
        logger.info(
            "Post-only %s month=%s: drop 02/03 indexes then 02 → 03 → 04 → 06 "
            "(no schema, IBGE, Receita bulk, or UASG)",
            cadence,
            month,
        )
        engine = get_engine()
        drop_pipeline_post_indexes(engine)
        _run_post_sql(engine, receita_loaded=True, month=month)
        logger.info("Post-only finished. Cutover is MANUAL — see app/sql/07_cutover.md.")
        return
    _validate_skip(skip)
    if retry_blob_upload:
        if skip:
            raise ValueError(
                "--retry-blob-upload is upload-only and cannot be combined "
                "with --skip"
            )
        logger.info(
            "Retrying Blob upload from existing Receita CSVs only; "
            "no schema, IBGE, SQL load, UASG or post-SQL will run"
        )
        run_blob_upload_only(month)
        return
    if continue_after_blob_upload:
        if skip:
            raise ValueError(
                "--continue-after-blob-upload is a continuation mode and "
                "cannot be combined with --skip"
            )
        logger.info(
            "Continuing from existing Blob files: load Receita, UASG, "
            "post-SQL and validation only"
        )
        engine = get_engine()
        run_blob_load_only(month)
        _assert_receita_loaded(engine, month)
        logger.info("Loading UASG")
        UasgExtractor(engine).run()
        _run_post_sql(engine, receita_loaded=True, month=month)
        logger.info("Continuation after Blob upload finished")
        return
    settings = load_db_settings()
    logger.info(
        "Starting %s pipeline month=%s staging_db=%s skip_download=%s skip=%s",
        cadence,
        month,
        settings.database,
        skip_download,
        sorted(skip) or "[]",
    )

    ensure_dirs()
    engine = get_engine()

    if "schema" not in skip:
        logger.info("Creating tables (01_create_tables.sql)")
        run_sql_file(engine, _sql("01_create_tables.sql"))
        logger.info("Seeding porte_empresa / matriz_filial")
        seed_lookups(engine)
    else:
        logger.info("Skipping schema create + seed (--skip schema)")

    if "ibge" not in skip:
        if cadence == "monthly":
            live_db = _require_live_database()
            logger.info(
                "Copying IBGE from live DB %s via dual connection "
                "(Azure SQL does not allow cross-database SQL)",
                live_db,
            )
            copy_ibge_from_live(engine, get_engine(live_db))
        else:
            logger.info(
                "Yearly IBGE first_run (before Receita load). "
                "Primeira carga em schema novo deve ser yearly."
            )
            IbgeExtractor(engine).first_run(skip=skip)
    else:
        logger.info("Skipping IBGE (--skip ibge)")

    if "receita" not in skip:
        _run_receita(month, skip_download=skip_download)
        _assert_receita_loaded(engine, month)
        receita_loaded = True
    else:
        logger.info("Skipping Receita (--skip receita)")
        receita_loaded = False

    if "uasg" not in skip:
        logger.info("Loading UASG")
        UasgExtractor(engine).run()
    else:
        logger.info("Skipping UASG (--skip uasg)")

    if "post" not in skip:
        logger.info("Post-upload SQL (02 if Receita loaded → 03 → 04 autocommit → 06)")
        _run_post_sql(engine, receita_loaded=receita_loaded, month=month)
    else:
        logger.info("Skipping post-SQL (--skip post)")

    logger.info(
        "Pipeline finished. Cutover is MANUAL — see app/sql/07_cutover.md. "
        "Do not drop the live database from this orchestrator."
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="CnpjDatabase dual-cadence orchestrator (staging nome_2).",
    )
    parser.add_argument(
        "--cadence",
        required=True,
        choices=("monthly", "yearly"),
        help="monthly: copy IBGE from live; yearly: IbgeExtractor.first_run",
    )
    parser.add_argument(
        "--month",
        type=_arg_month,
        default=_default_month(),
        help="Receita reference month YYYY-MM (default: current UTC year-month)",
    )
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Skip Receita zip download; use existing local zips",
    )
    parser.add_argument(
        "--retry-blob-upload",
        action="store_true",
        help=(
            "Upload existing Receita CSVs from csv_bcp/<month> only; "
            "does not connect to SQL or rerun any pipeline stage"
        ),
    )
    parser.add_argument(
        "--continue-after-blob-upload",
        action="store_true",
        help=(
            "Load existing Receita blobs without re-uploading, then run "
            "UASG, post-SQL and validation"
        ),
    )
    parser.add_argument(
        "--post-only",
        action="store_true",
        help=(
            "After a completed Receita bulk load: drop 02/03 named indexes if "
            "present, then run 02 → 03 → 04 → 06. Does not run 01b, TRUNCATE, "
            "schema, IBGE, Blob/BULK INSERT, or UASG. Cannot combine with "
            "--skip, --retry-blob-upload, or --continue-after-blob-upload"
        ),
    )
    parser.add_argument(
        "--skip",
        action="append",
        default=[],
        metavar="CATEGORY",
        help=(
            "Skip pipeline categories (repeatable or comma-separated). "
            f"Choices: {', '.join(sorted(SKIP_CHOICES))}. "
            "Unsafe combos are rejected (e.g. --skip ibge without --skip schema; "
            "--skip post after Receita). "
            "To rebuild indexes after bulk without reloading, use --post-only "
            "instead of --skip schema,ibge,receita,uasg (that skip skips 02/04)"
        ),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        skip = _parse_skip(args.skip)
        run_pipeline(
            args.cadence,
            args.month,
            skip_download=args.skip_download,
            retry_blob_upload=args.retry_blob_upload,
            continue_after_blob_upload=args.continue_after_blob_upload,
            post_only=args.post_only,
            skip=skip,
        )
    except Exception:
        logger.exception("Pipeline failed")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
