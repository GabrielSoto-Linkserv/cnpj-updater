"""Seed porte_empresa and matriz_filial lookup tables from CSV."""

from __future__ import annotations

import csv
from pathlib import Path

from sqlalchemy import Engine, text

from .paths import RECEITA_SEED, ensure_dirs

_PORTE_ROWS: list[tuple[str, str]] = [
    ("00", "Nao informado"),
    ("01", "Microempresa"),
    ("03", "EPP"),
    ("05", "Demais"),
]

_MATRIZ_ROWS: list[tuple[str, str]] = [
    ("1", "Matriz"),
    ("2", "Filial"),
]


def _ensure_seed_file(path: Path, rows: list[tuple[str, str]]) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fout:
        writer = csv.writer(fout, delimiter="|", lineterminator="\n")
        writer.writerow(["codigo", "descricao"])
        writer.writerows(rows)


def _read_seed_csv(path: Path) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    with path.open("r", encoding="utf-8", newline="") as fin:
        reader = csv.reader(fin, delimiter="|")
        header = next(reader, None)
        if header is None:
            return rows
        for row in reader:
            if len(row) < 2:
                continue
            rows.append((row[0].strip(), row[1].strip()))
    return rows


def _load_table(engine: Engine, table: str, rows: list[tuple[str, str]]) -> None:
    if not rows:
        print(f"[AVISO] Sem linhas para {table}")
        return
    merge_sql = text(
        f"""
        MERGE {table} AS tgt
        USING (SELECT :codigo AS codigo, :descricao AS descricao) AS src
        ON tgt.codigo = src.codigo
        WHEN MATCHED THEN UPDATE SET descricao = src.descricao
        WHEN NOT MATCHED THEN INSERT (codigo, descricao)
        VALUES (src.codigo, src.descricao);
        """
    )
    params = [{"codigo": c, "descricao": d} for c, d in rows]
    with engine.begin() as conn:
        conn.execute(merge_sql, params)
    print(f"Seed {table}: {len(rows)} linha(s)")


def ensure_seed_csvs() -> tuple[Path, Path]:
    """Create default seed CSVs under RECEITA_SEED if missing."""
    ensure_dirs()
    porte_path = RECEITA_SEED / "porte_empresa.csv"
    matriz_path = RECEITA_SEED / "matriz_filial.csv"
    _ensure_seed_file(porte_path, _PORTE_ROWS)
    _ensure_seed_file(matriz_path, _MATRIZ_ROWS)
    return porte_path, matriz_path


def seed_lookups(engine: Engine) -> None:
    """Load porte_empresa and matriz_filial from seed CSVs via executemany."""
    porte_path, matriz_path = ensure_seed_csvs()
    _load_table(engine, "porte_empresa", _read_seed_csv(porte_path))
    _load_table(engine, "matriz_filial", _read_seed_csv(matriz_path))
