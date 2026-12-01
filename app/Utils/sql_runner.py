"""Execute T-SQL .sql files, splitting on GO batch separators."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Protocol

from sqlalchemy import Engine
from sqlalchemy.engine import Connection


class PyodbcCursor(Protocol):
    """Minimal DBAPI cursor used to drain every TDS result in a batch."""

    description: object
    rowcount: int

    def execute(self, sql: str) -> object: ...

    def fetchall(self) -> list[object]: ...

    def nextset(self) -> bool | None: ...

    def close(self) -> None: ...


def _split_go_batches(sql_text: str) -> list[str]:
    """Split script into batches on lines that are exactly GO (case-insensitive)."""
    batches: list[str] = []
    current: list[str] = []
    for line in sql_text.splitlines():
        if line.strip().upper() == "GO":
            batch = "\n".join(current).strip()
            if batch:
                batches.append(batch)
            current = []
        else:
            current.append(line)
    tail = "\n".join(current).strip()
    if tail:
        batches.append(tail)
    return batches


def dbapi_cursor(conn: Connection) -> PyodbcCursor:
    """Return the raw DBAPI cursor for a SQLAlchemy connection."""
    pooled = conn.connection
    if hasattr(pooled, "cursor"):
        return pooled.cursor()
    raw = getattr(pooled, "dbapi_connection", None) or getattr(
        pooled, "driver_connection", None
    )
    if raw is None or not hasattr(raw, "cursor"):
        raise RuntimeError("SQLAlchemy connection has no DBAPI cursor")
    return raw.cursor()


def consume_pyodbc_results(
    cursor: PyodbcCursor,
) -> Iterator[tuple[object, int, list[object]]]:
    """Yield every result set so later-statement errors are not swallowed.

    pyodbc/ODBC return from ``execute()`` after the first TDS packet. Closing
    the cursor there sends Attention and cancels the rest of the batch
    (BULK INSERT BATCHSIZE, multi-statement scripts). Iterating ``nextset()``
    keeps the statement alive and surfaces errors from statements after the
    first result.
    """
    while True:
        description = cursor.description
        rowcount = int(cursor.rowcount or 0)
        rows: list[object] = (
            list(cursor.fetchall()) if description is not None else []
        )
        yield description, rowcount, rows
        if not cursor.nextset():
            break


def _print_result_set(
    index: int,
    total: int,
    description: object,
    rowcount: int,
    rows: list[object],
    *,
    result_index: int,
) -> None:
    suffix = f" result {result_index}" if result_index > 1 else ""
    if description is not None:
        keys = [str(col[0]) for col in description]  # type: ignore[index]
        print(f"  batch {index}/{total}{suffix} ({len(rows)} linha(s))")
        if keys:
            print("   " + " | ".join(keys))
        for row in rows[:50]:
            values = tuple(row) if not isinstance(row, tuple) else row
            print("   " + " | ".join("" if v is None else str(v) for v in values))
        if len(rows) > 50:
            print(f"   ... {len(rows) - 50} linha(s) omitida(s)")
        return
    extra = f" rowcount={rowcount}" if rowcount else ""
    print(f"  batch {index}/{total}{suffix} ok{extra}")


def execute_and_consume(cursor: PyodbcCursor, sql: str) -> list[tuple[object, int, list[object]]]:
    """Execute one T-SQL string and drain every result set."""
    cursor.execute(sql)
    return list(consume_pyodbc_results(cursor))


def _execute_tsql_batch(
    conn: Connection,
    batch: str,
    *,
    index: int,
    total: int,
) -> None:
    """
    Run a T-SQL batch without SQLAlchemy ``text()`` bind parsing.

    ``text()`` treats ``:name`` as bind params and can break dynamic SQL that
    uses ``QUOTENAME``, variables like ``@pk_porte``, etc. Driver SQL bypasses
    that layer. The raw cursor is drained so a later statement in the same
    batch cannot fail silently.
    """
    cursor = dbapi_cursor(conn)
    try:
        execute_and_consume(cursor, "SET XACT_ABORT ON;")
        results = execute_and_consume(cursor, batch)
    finally:
        cursor.close()
    for result_index, (description, rowcount, rows) in enumerate(results, start=1):
        _print_result_set(
            index,
            total,
            description,
            rowcount,
            rows,
            result_index=result_index,
        )


def run_sql_file(
    engine: Engine,
    path: Path,
    replacements: dict[str, str] | None = None,
    *,
    autocommit: bool = False,
) -> None:
    """
    Read a .sql file, apply optional {{PLACEHOLDER}} replacements, split on GO,
    and execute each batch.

    Default: one transaction per batch (``engine.begin()``).
    ``autocommit=True`` is required for Azure SQL / SQL Server statements that
    cannot run in a user transaction (CREATE/DROP FULLTEXT CATALOG/INDEX).
    """
    sql_text = Path(path).read_text(encoding="utf-8")
    if replacements:
        for key, value in replacements.items():
            token = key if key.startswith("{{") else f"{{{{{key}}}}}"
            sql_text = sql_text.replace(token, value)

    batches = _split_go_batches(sql_text)
    if not batches:
        print(f"[AVISO] Nenhum batch em {path}")
        return

    mode = "autocommit" if autocommit else "transaction"
    print(f"Executando {path} ({len(batches)} batch(es), {mode})...")
    total = len(batches)
    if autocommit:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            for i, batch in enumerate(batches, start=1):
                _execute_tsql_batch(conn, batch, index=i, total=total)
        return

    for i, batch in enumerate(batches, start=1):
        with engine.begin() as conn:
            _execute_tsql_batch(conn, batch, index=i, total=total)
