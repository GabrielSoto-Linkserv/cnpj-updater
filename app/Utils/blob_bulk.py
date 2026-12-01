"""Upload Receita CSVs to Azure Blob and load them with server-side BULK INSERT.

The Python process deliberately does not stream CSV rows through ODBC. It only
uploads the generated files and submits T-SQL commands. Azure SQL reads the
files from Blob Storage through an external data source.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from sqlalchemy import Engine

from .bcp import (
    LARGE_TABLES,
    LOOKUP_TABLES,
    CsvManifest,
    CSV_FORMAT_VERSION,
    _prepare_bcp_heaps,
    _truncate_bcp_tables,
    expected_rows_for,
    require_current_csv_manifest,
)
from .db import get_engine
from .paths import receita_bcp_dir
from .sql_runner import PyodbcCursor, consume_pyodbc_results, dbapi_cursor

load_dotenv()

logger = logging.getLogger(__name__)

_ALL_BCP_TABLES = frozenset((*LOOKUP_TABLES, *LARGE_TABLES))
_REQUIRED_TABLES = frozenset(("empresas", "estabelecimento", "estabelecimento_cnae"))


def _env(name: str, *aliases: str) -> str | None:
    for key in (name, *aliases):
        value = os.getenv(key)
        if value is not None and value.strip():
            return value.strip()
    return None


def _sql_literal(value: str) -> str:
    """Return a safely escaped Unicode T-SQL string literal."""
    return "N'" + value.replace("'", "''") + "'"


def _quoted_identifier(value: str) -> str:
    """Return a safely escaped T-SQL bracketed identifier."""
    return "[" + value.replace("]", "]]") + "]"


def _normalise_sas(value: str) -> str:
    sas = value.strip()
    if sas.startswith("?"):
        sas = sas[1:]
    if not sas:
        raise ValueError("BLOB_SAS cannot be empty")
    return sas


def _parse_container_url(value: str) -> tuple[str, str]:
    url = value.strip().rstrip("/")
    parsed = urlsplit(url)
    path_parts = [part for part in parsed.path.split("/") if part]
    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or parsed.query
        or parsed.fragment
        or len(path_parts) != 1
    ):
        raise ValueError(
            "BLOB_CONTAINER_URL must be an HTTPS container URL without SAS, "
            "for example https://account.blob.core.windows.net/container"
        )
    return f"{parsed.scheme}://{parsed.netloc}", path_parts[0]


@dataclass(frozen=True)
class BlobSettings:
    """Validated Blob upload and Azure SQL external-data-source settings."""

    container_url: str
    account_url: str
    container_name: str
    upload_sas: str
    sql_sas: str
    prefix: str
    data_source_name: str
    credential_name: str
    dmk_password: str | None
    upload_max_concurrency: int
    upload_max_block_size: int
    upload_max_single_put_size: int
    bulk_batch_size: int

    def blob_name(self, month: str, table: str) -> str:
        pieces = [self.prefix, f"v{CSV_FORMAT_VERSION}", month, f"{table}.csv"]
        return "/".join(piece.strip("/") for piece in pieces if piece.strip("/"))


@dataclass(frozen=True)
class BlobManifestItem:
    """One generated CSV and its destination object name."""

    table: str
    local_path: Path
    blob_name: str
    size_bytes: int
    expected_rows: int


def _manifest_item(
    month: str,
    table: str,
    local_path: Path,
    blob_name: str,
    csv_manifest: CsvManifest | None = None,
) -> BlobManifestItem:
    if csv_manifest is not None and table in csv_manifest.tables:
        expected_rows = csv_manifest.tables[table].rows
    else:
        expected_rows = expected_rows_for(month, table, local_path)
    return BlobManifestItem(
        table=table,
        local_path=local_path,
        blob_name=blob_name,
        size_bytes=local_path.stat().st_size,
        expected_rows=expected_rows,
    )


def assert_blob_matches_local(
    *,
    blob_name: str,
    blob_size: int,
    local_size: int,
) -> None:
    """Fail when the Blob object is not byte-identical to the local CSV."""
    if blob_size != local_size:
        raise RuntimeError(
            f"Blob {blob_name} size {blob_size:,} != local CSV {local_size:,}"
        )


def assert_loaded_rowcount(actual: int, expected: int, table: str) -> None:
    """Fail when Azure SQL did not receive every generated CSV row."""
    if actual != expected:
        raise RuntimeError(
            f"Receita table {table} loaded {actual:,} rows, expected {expected:,} "
            "(CSV/manifest). BULK INSERT was truncated or cancelled."
        )


def drain_bulk_insert_cursor(
    cursor: PyodbcCursor,
    *,
    table: str,
    log_every: int = 10,
) -> tuple[int, int]:
    """Keep the BULK INSERT alive until every BATCHSIZE result is consumed."""
    batches = 0
    rows_reported = 0
    started = time.perf_counter()
    for _description, rowcount, _rows in consume_pyodbc_results(cursor):
        batches += 1
        if rowcount > 0:
            rows_reported += rowcount
        if batches == 1 or batches % log_every == 0:
            elapsed = time.perf_counter() - started
            logger.info(
                "BULK INSERT %s: %s lote(s), %s linhas reportadas (%.0fs)",
                table,
                batches,
                f"{rows_reported:,}",
                elapsed,
            )
    return batches, rows_reported


def table_rowcount(conn, table: str) -> int:
    ident = _quoted_identifier(table)
    result = conn.exec_driver_sql(f"SELECT COUNT_BIG(*) FROM dbo.{ident}")
    return int(result.scalar() or 0)


def _blob_client(settings: BlobSettings, blob_name: str):
    try:
        from azure.storage.blob import BlobClient
    except ImportError as exc:
        raise RuntimeError(
            "Blob size check requires azure-storage-blob; install "
            "requirements.txt before running the Receita pipeline"
        ) from exc
    return BlobClient(
        account_url=settings.account_url,
        container_name=settings.container_name,
        blob_name=blob_name,
        credential=settings.upload_sas,
    )


def verify_manifest_blobs(
    manifest: list[BlobManifestItem],
    settings: BlobSettings,
) -> None:
    """Reject a continuation load when Blob size diverges from the local CSV."""
    for item in manifest:
        client = _blob_client(settings, item.blob_name)
        try:
            properties = client.get_blob_properties()
        finally:
            client.close()
        blob_size = int(properties.size)
        logger.info(
            "Blob %s: %s bytes (local %s)",
            item.blob_name,
            f"{blob_size:,}",
            f"{item.size_bytes:,}",
        )
        assert_blob_matches_local(
            blob_name=item.blob_name,
            blob_size=blob_size,
            local_size=item.size_bytes,
        )


def _positive_int(name: str, default: int) -> int:
    raw = _env(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer") from exc
    if value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def load_blob_settings() -> BlobSettings:
    """Read Blob settings from environment without printing any secret."""
    container_url = _env("BLOB_CONTAINER_URL", "AZURE_BLOB_CONTAINER_URL")
    sas = _env("BLOB_SAS", "AZURE_BLOB_SAS")
    upload_sas = _env("BLOB_UPLOAD_SAS") or sas
    sql_sas = _env("BLOB_SQL_SAS") or sas
    if not container_url:
        raise RuntimeError(
            "BLOB_CONTAINER_URL is required; it must be the HTTPS Blob "
            "container URL without the SAS query string"
        )
    if not upload_sas or not sql_sas:
        raise RuntimeError(
            "Configure BLOB_SAS or both BLOB_UPLOAD_SAS and BLOB_SQL_SAS"
        )

    account_url, container_name = _parse_container_url(container_url)
    normalised_url = f"{account_url}/{container_name}"
    prefix = _env("BLOB_PREFIX", "AZURE_BLOB_PREFIX") or "receita"
    prefix = prefix.strip("/")
    if not prefix:
        raise ValueError("BLOB_PREFIX cannot be empty")

    return BlobSettings(
        container_url=normalised_url,
        account_url=account_url,
        container_name=container_name,
        upload_sas=_normalise_sas(upload_sas),
        sql_sas=_normalise_sas(sql_sas),
        prefix=prefix,
        data_source_name=_env("BLOB_DATA_SOURCE") or "ReceitaBlob",
        credential_name=_env("BLOB_CREDENTIAL") or "ReceitaBlobCredential",
        dmk_password=_env("BLOB_DMK_PASSWORD"),
        upload_max_concurrency=_positive_int("BLOB_UPLOAD_MAX_CONCURRENCY", 4),
        upload_max_block_size=_positive_int(
            "BLOB_UPLOAD_MAX_BLOCK_SIZE", 8 * 1024 * 1024
        ),
        upload_max_single_put_size=_positive_int(
            "BLOB_UPLOAD_MAX_SINGLE_PUT_SIZE", 64 * 1024 * 1024
        ),
        bulk_batch_size=_positive_int("BLOB_BULK_BATCH_SIZE", 50_000),
    )


def _validate_month(month: str) -> None:
    if len(month) != 7 or month[4] != "-" or not month.replace("-", "").isdigit():
        raise ValueError(f"month must look like 'YYYY-MM', got {month!r}")


def _validate_tables(tables: list[str]) -> list[str]:
    unique = list(dict.fromkeys(tables))
    invalid = [table for table in unique if table not in _ALL_BCP_TABLES]
    if invalid:
        raise ValueError(f"Unsupported Receita table(s): {', '.join(invalid)}")
    return unique


def _ordered_tables(tables: list[str]) -> list[str]:
    present = set(tables)
    ordered = [table for table in LOOKUP_TABLES if table in present]
    ordered.extend(table for table in LARGE_TABLES if table in present)
    ordered.extend(table for table in tables if table not in ordered)
    return ordered


def upload_csvs(
    month: str,
    tables: list[str],
    settings: BlobSettings | None = None,
) -> list[BlobManifestItem]:
    """Upload generated CSVs and return the manifest used by SQL loading."""
    _validate_month(month)
    tables = _validate_tables(tables)
    settings = settings or load_blob_settings()
    bcp_dir = receita_bcp_dir(month)
    if not bcp_dir.is_dir():
        raise FileNotFoundError(f"BCP CSV directory not found: {bcp_dir}")

    try:
        from azure.storage.blob import BlobClient
    except ImportError as exc:
        raise RuntimeError(
            "Blob upload requires azure-storage-blob; install requirements.txt "
            "before running the Receita pipeline"
        ) from exc

    manifest: list[BlobManifestItem] = []
    csv_manifest = require_current_csv_manifest(month, tables)
    for table in _ordered_tables(tables):
        local_path = bcp_dir / f"{table}.csv"
        if not local_path.is_file():
            raise FileNotFoundError(f"CSV not found for table {table}: {local_path}")
        size_bytes = local_path.stat().st_size
        blob_name = settings.blob_name(month, table)
        logger.info(
            "Uploading %s: %.2f GiB -> %s",
            table,
            size_bytes / (1024**3),
            blob_name,
        )
        started = time.perf_counter()
        client = BlobClient(
            account_url=settings.account_url,
            container_name=settings.container_name,
            blob_name=blob_name,
            credential=settings.upload_sas,
            max_block_size=settings.upload_max_block_size,
            max_single_put_size=settings.upload_max_single_put_size,
        )
        try:
            with local_path.open("rb") as data:
                client.upload_blob(
                    data,
                    overwrite=True,
                    max_concurrency=settings.upload_max_concurrency,
                )
        finally:
            client.close()
        elapsed = time.perf_counter() - started
        rate = size_bytes / (1024**2) / elapsed if elapsed else 0.0
        logger.info(
            "Uploaded %s: %.2f GiB in %.1fs (%.1f MiB/s)",
            table,
            size_bytes / (1024**3),
            elapsed,
            rate,
        )
        manifest.append(
            _manifest_item(
                month, table, local_path, blob_name, csv_manifest=csv_manifest
            )
        )
    return manifest


def existing_csv_tables(month: str) -> list[str]:
    """Return generated Receita tables available for an upload-only retry."""
    _validate_month(month)
    bcp_dir = receita_bcp_dir(month)
    tables = sorted(
        path.stem
        for path in bcp_dir.glob("*.csv")
        if path.is_file()
    )
    if not tables:
        raise FileNotFoundError(f"Nenhum CSV gerado em {bcp_dir}")
    missing = sorted(_REQUIRED_TABLES - set(tables))
    if missing:
        raise FileNotFoundError(
            "CSV obrigatório ausente para upload: " + ", ".join(missing)
        )
    return _validate_tables(tables)


def existing_csv_manifest(
    month: str,
    settings: BlobSettings | None = None,
) -> list[BlobManifestItem]:
    """Build a manifest for existing local CSVs without uploading them."""
    settings = settings or load_blob_settings()
    bcp_dir = receita_bcp_dir(month)
    tables = existing_csv_tables(month)
    csv_manifest = require_current_csv_manifest(month, tables)
    return [
        _manifest_item(
            month,
            table,
            bcp_dir / f"{table}.csv",
            settings.blob_name(month, table),
            csv_manifest=csv_manifest,
        )
        for table in _ordered_tables(tables)
    ]


def run_blob_upload_only(month: str) -> None:
    """Retry Blob upload from existing CSVs without touching Azure SQL."""
    settings = load_blob_settings()
    tables = existing_csv_tables(month)
    started = time.perf_counter()
    manifest = upload_csvs(month, tables, settings)
    elapsed = time.perf_counter() - started
    total_bytes = sum(item.size_bytes for item in manifest)
    logger.info(
        "Blob-only retry finished: %.2f GiB uploaded in %.1fs; "
        "Azure SQL was not contacted",
        total_bytes / (1024**3),
        elapsed,
    )


def _load_existing_blob_manifest(
    month: str,
    settings: BlobSettings,
    manifest: list[BlobManifestItem],
) -> float:
    """Prepare heaps and load an already-uploaded Blob manifest into SQL."""
    require_current_csv_manifest(month, [item.table for item in manifest])
    engine = get_engine()
    ensure_external_data_source(engine, settings)
    logger.info("Checking Blob sizes against local CSVs before SQL load")
    verify_manifest_blobs(manifest, settings)

    _prepare_bcp_heaps()
    logger.info("Clearing Receita target tables before Azure SQL BULK INSERT")
    _truncate_bcp_tables([item.table for item in manifest])
    return bulk_load_from_blob(engine, month, manifest, settings)


def run_blob_load_only(month: str) -> None:
    """Load existing month blobs and do not upload or regenerate local CSVs."""
    settings = load_blob_settings()
    manifest = existing_csv_manifest(month, settings)
    logger.info(
        "Loading existing Receita blobs without re-upload: %s",
        [item.blob_name for item in manifest],
    )
    bulk_elapsed = _load_existing_blob_manifest(month, settings, manifest)
    total_bytes = sum(item.size_bytes for item in manifest)
    logger.info(
        "Existing Blob load finished: %.2f GiB, server_bulk_insert=%.1fs",
        total_bytes / (1024**3),
        bulk_elapsed,
    )


def _catalog_scalar(connection, sql: str, value: str) -> object | None:
    return connection.exec_driver_sql(sql, (value,)).scalar()


def _catalog_row(connection, sql: str, value: str) -> tuple[object, ...] | None:
    row = connection.exec_driver_sql(sql, (value,)).fetchone()
    return tuple(row) if row is not None else None


def ensure_external_data_source(engine: Engine, settings: BlobSettings) -> None:
    """Create/update the database scoped SAS credential and external source."""
    credential = _quoted_identifier(settings.credential_name)
    data_source = _quoted_identifier(settings.data_source_name)

    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        credential_exists = bool(
            _catalog_scalar(
                conn,
                "SELECT 1 FROM sys.database_scoped_credentials WHERE name = ?",
                settings.credential_name,
            )
        )
        dmk_exists = bool(
            conn.exec_driver_sql(
                "SELECT 1 FROM sys.symmetric_keys "
                "WHERE name = '##MS_DatabaseMasterKey##'"
            ).scalar()
        )

        if credential_exists:
            # Rotating the SAS on every run keeps a short-lived token usable.
            conn.exec_driver_sql(
                "ALTER DATABASE SCOPED CREDENTIAL "
                f"{credential} WITH IDENTITY = 'SHARED ACCESS SIGNATURE', "
                f"SECRET = {_sql_literal(settings.sql_sas)}"
            )
        else:
            # Azure SQL Database can create the DMK automatically when the
            # scoped credential is first created. An explicit DMK password is
            # therefore optional; it remains useful for controlled/manual
            # provisioning and for SQL Server-compatible environments.
            if not dmk_exists and settings.dmk_password:
                conn.exec_driver_sql(
                    "CREATE MASTER KEY ENCRYPTION BY PASSWORD = "
                    f"{_sql_literal(settings.dmk_password)}"
                )
            try:
                conn.exec_driver_sql(
                    "CREATE DATABASE SCOPED CREDENTIAL "
                    f"{credential} WITH IDENTITY = 'SHARED ACCESS SIGNATURE', "
                    f"SECRET = {_sql_literal(settings.sql_sas)}"
                )
            except Exception as exc:
                raise RuntimeError(
                    "Could not create the Blob database scoped credential. "
                    "On Azure SQL Database, retry with only the SAS configured; "
                    "if the server requires explicit DMK creation, set "
                    "BLOB_DMK_PASSWORD or ask the DBA to pre-create the DMK "
                    "and credential."
                ) from exc

        existing_source = _catalog_row(
            conn,
            "SELECT eds.location, cred.name "
            "FROM sys.external_data_sources AS eds "
            "LEFT JOIN sys.database_scoped_credentials AS cred "
            "ON cred.credential_id = eds.credential_id "
            "WHERE eds.name = ?",
            settings.data_source_name,
        )
        if existing_source is not None:
            existing_location, existing_credential = existing_source
            if str(existing_location).rstrip("/") != settings.container_url:
                raise RuntimeError(
                    f"External data source {settings.data_source_name!r} "
                    "already points to another Blob container"
                )
            if existing_credential != settings.credential_name:
                raise RuntimeError(
                    f"External data source {settings.data_source_name!r} "
                    f"uses credential {existing_credential!r}; configure "
                    f"BLOB_CREDENTIAL={existing_credential} or recreate it"
                )
            logger.info(
                "Using existing Azure SQL external data source %s",
                settings.data_source_name,
            )
            return

        conn.exec_driver_sql(
            "CREATE EXTERNAL DATA SOURCE "
            f"{data_source} WITH (TYPE = BLOB_STORAGE, "
            f"LOCATION = {_sql_literal(settings.container_url)}, "
            f"CREDENTIAL = {credential})"
        )
        logger.info("Created Azure SQL external data source %s", settings.data_source_name)


def build_bulk_insert_sql(
    table: str,
    blob_name: str,
    settings: BlobSettings,
) -> str:
    """Build one server-side load command for raw pipe-delimited BCP text."""
    if table not in _ALL_BCP_TABLES:
        raise ValueError(f"Unsupported Receita table: {table}")
    if not blob_name or blob_name.startswith("/"):
        raise ValueError("blob_name must be a relative Blob path")
    return (
        f"BULK INSERT dbo.{_quoted_identifier(table)}\n"
        f"FROM {_sql_literal(blob_name)}\n"
        "WITH (\n"
        f"    DATA_SOURCE = {_sql_literal(settings.data_source_name)},\n"
        "    DATAFILETYPE = 'char',\n"
        "    CODEPAGE = '65001',\n"
        "    FIELDTERMINATOR = '|',\n"
        "    ROWTERMINATOR = '0x0a',\n"
        "    TABLOCK,\n"
        f"    BATCHSIZE = {settings.bulk_batch_size},\n"
        "    MAXERRORS = 0\n"
        ");"
    )


def bulk_load_from_blob(
    engine: Engine,
    month: str,
    manifest: list[BlobManifestItem],
    settings: BlobSettings,
) -> float:
    """Submit BULK INSERT commands and return total server-side load seconds.

    Each BATCHSIZE commit emits a TDS DONE token. The cursor must be drained
    with ``nextset()``; otherwise ODBC cancels the statement after the first
    packet (~316 batches at 50k) and the remaining rows never load.
    """
    _validate_month(month)
    started_all = time.perf_counter()
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        for item in manifest:
            logger.info(
                "Starting Azure SQL BULK INSERT for %s from %s "
                "(expected_rows=%s)",
                item.table,
                item.blob_name,
                f"{item.expected_rows:,}",
            )
            started = time.perf_counter()
            cursor = dbapi_cursor(conn)
            try:
                cursor.execute(
                    build_bulk_insert_sql(item.table, item.blob_name, settings)
                )
                batches, rows_reported = drain_bulk_insert_cursor(
                    cursor, table=item.table
                )
            finally:
                cursor.close()
            elapsed = time.perf_counter() - started
            rate = item.size_bytes / (1024**2) / elapsed if elapsed else 0.0
            actual = table_rowcount(conn, item.table)
            logger.info(
                "BULK INSERT finished for %s: %.1fs (%.1f MiB/s), "
                "%s lote(s), rowcount_driver=%s, count_big=%s, expected=%s",
                item.table,
                elapsed,
                rate,
                batches,
                f"{rows_reported:,}",
                f"{actual:,}",
                f"{item.expected_rows:,}",
            )
            assert_loaded_rowcount(actual, item.expected_rows, item.table)
    return time.perf_counter() - started_all


def run_blob_bulk(month: str, tables: list[str]) -> None:
    """Upload CSVs, prepare full-reload heaps, then load from Blob in Azure SQL."""
    settings = load_blob_settings()
    tables = _validate_tables(tables)
    missing = sorted(_REQUIRED_TABLES - set(tables))
    if missing:
        raise ValueError(
            "Receita bulk load requires generated CSVs for: " + ", ".join(missing)
        )
    upload_started = time.perf_counter()
    manifest = upload_csvs(month, tables, settings)
    upload_elapsed = time.perf_counter() - upload_started

    # Do not empty the staging tables until every generated CSV is safely in Blob.
    bulk_elapsed = _load_existing_blob_manifest(month, settings, manifest)
    total_bytes = sum(item.size_bytes for item in manifest)
    logger.info(
        "Receita Blob load finished: %.2f GiB, upload=%.1fs, "
        "server_bulk_insert=%.1fs, total=%.1fs",
        total_bytes / (1024**3),
        upload_elapsed,
        bulk_elapsed,
        upload_elapsed + bulk_elapsed,
    )
