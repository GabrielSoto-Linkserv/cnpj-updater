"""CSV conversion for BCP and parallel import script generation."""

from __future__ import annotations

import csv
import json
import re
import shutil
import subprocess
import zipfile
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

from .db import get_engine, load_db_settings
from .paths import (
    SQL_DIR,
    ensure_dirs,
    receita_bcp_dir,
    receita_extracted_dir,
    receita_zip_dir,
)
from .sql_runner import run_sql_file
from .text import sanitize_field
from .receita_normalization import normalize_capital, establishment_cnaes

load_dotenv()

LOOKUP_TABLES: list[str] = [
    "cnae",
    "motivo",
    "municipio",
    "natureza_juridica",
    "pais",
    "qualificacao_socio",
]

LARGE_TABLES: list[str] = [
    "empresas",
    "estabelecimento",
    "socios_original",
    "simples",
    "estabelecimento_cnae",
]

pattern_to_table: dict[str, str] = {
    "EMPRE": "empresas",
    "SOCIO": "socios_original",
    "SIMPLES": "simples",
    "CNAE": "cnae",
    "MOTI": "motivo",
    "MUNIC": "municipio",
    "NATJU": "natureza_juridica",
    "PAIS": "pais",
    "QUALS": "qualificacao_socio",
    "ESTABELE": "estabelecimento",
}

colunas: dict[str, list[str]] = {
    "cnae": ["codigo", "descricao"],
    "motivo": ["codigo", "descricao"],
    "municipio": ["codigo", "descricao"],
    "natureza_juridica": ["codigo", "descricao"],
    "pais": ["codigo", "descricao"],
    "qualificacao_socio": ["codigo", "descricao"],
    "empresas": [
        "cnpj_basico",
        "razao_social",
        "natureza_juridica",
        "qualificacao_responsavel",
        "capital_social",
        "porte_empresa",
        "ente_federativo_responsavel",
    ],
    "estabelecimento": [
        "cnpj_basico",
        "cnpj_ordem",
        "cnpj_dv",
        "matriz_filial",
        "nome_fantasia",
        "situacao_cadastral",
        "data_situacao_cadastral",
        "motivo_situacao_cadastral",
        "nome_cidade_exterior",
        "pais",
        "data_inicio_atividades",
        "cnae_fiscal",
        "cnae_fiscal_secundaria",
        "tipo_logradouro",
        "logradouro",
        "numero",
        "complemento",
        "bairro",
        "cep",
        "uf",
        "municipio",
        "ddd1",
        "telefone1",
        "ddd2",
        "telefone2",
        "ddd_fax",
        "fax",
        "correio_eletronico",
        "situacao_especial",
        "data_situacao_especial",
    ],
    "socios_original": [
        "cnpj_basico",
        "identificador_de_socio",
        "nome_socio",
        "cnpj_cpf_socio",
        "qualificacao_socio",
        "data_entrada_sociedade",
        "pais",
        "representante_legal",
        "nome_representante",
        "qualificacao_representante_legal",
        "faixa_etaria",
    ],
    "simples": [
        "cnpj_basico",
        "opcao_simples",
        "data_opcao_simples",
        "data_exclusao_simples",
        "opcao_mei",
        "data_opcao_mei",
        "data_exclusao_mei",
    ],
}

# Must match 01_create_tables.sql / 01b_prepare_bcp_heaps.sql NVARCHAR lengths.
COLUMN_MAXLEN: dict[str, dict[str, int]] = {
    "cnae": {"codigo": 7, "descricao": 200},
    "motivo": {"codigo": 2, "descricao": 200},
    "municipio": {"codigo": 4, "descricao": 200},
    "natureza_juridica": {"codigo": 4, "descricao": 200},
    "pais": {"codigo": 3, "descricao": 200},
    "qualificacao_socio": {"codigo": 2, "descricao": 200},
    "empresas": {
        "cnpj_basico": 8,
        "razao_social": 300,
        "natureza_juridica": 4,
        "qualificacao_responsavel": 2,
        "capital_social": 24,
        "porte_empresa": 2,
        "ente_federativo_responsavel": 100,
    },
    "estabelecimento": {
        "cnpj_basico": 8,
        "cnpj_ordem": 4,
        "cnpj_dv": 2,
        "matriz_filial": 1,
        "nome_fantasia": 300,
        "situacao_cadastral": 2,
        "data_situacao_cadastral": 8,
        "motivo_situacao_cadastral": 2,
        "nome_cidade_exterior": 200,
        "pais": 3,
        "data_inicio_atividades": 8,
        "cnae_fiscal": 7,
        "cnae_fiscal_secundaria": 4000,
        "tipo_logradouro": 100,
        "logradouro": 300,
        "numero": 20,
        "complemento": 400,
        "bairro": 200,
        "cep": 8,
        "uf": 2,
        "municipio": 4,
        "ddd1": 4,
        "telefone1": 20,
        "ddd2": 4,
        "telefone2": 20,
        "ddd_fax": 4,
        "fax": 20,
        "correio_eletronico": 320,
        "situacao_especial": 200,
        "data_situacao_especial": 16,
    },
    "socios_original": {
        "cnpj_basico": 8,
        "identificador_de_socio": 1,
        "nome_socio": 200,
        "cnpj_cpf_socio": 14,
        "qualificacao_socio": 2,
        "data_entrada_sociedade": 8,
        "pais": 3,
        "representante_legal": 11,
        "nome_representante": 200,
        "qualificacao_representante_legal": 2,
        "faixa_etaria": 1,
    },
    "simples": {
        "cnpj_basico": 8,
        "opcao_simples": 1,
        "data_opcao_simples": 8,
        "data_exclusao_simples": 8,
        "opcao_mei": 1,
        "data_opcao_mei": 8,
        "data_exclusao_mei": 8,
    },
}

for _table, _cols in colunas.items():
    spec = COLUMN_MAXLEN[_table]
    _missing = [c for c in _cols if c not in spec]
    if _missing:
        raise RuntimeError(f"COLUMN_MAXLEN[{_table}] missing {_missing}")

_BCP_FLAGS = '-c -C 65001 -t "|" -h "TABLOCK" -r 0x0a -b 250000'
_CSV_WARN_LIMIT = 25
_REQUIRED_BCP_TABLES = ("empresas", "estabelecimento")
_NEWLINE_CHUNK = 64 * 1024 * 1024
MANIFEST_NAME = "manifest.json"
CSV_FORMAT_VERSION = 2


@dataclass
class ConvertStats:
    """Per-source-file counters from ``convert_file_streaming``."""

    rows: int = 0
    truncated_fields: int = 0
    extra_field_rows: int = 0
    short_field_rows: int = 0
    cnae_rows: int = 0


@dataclass(frozen=True)
class CsvTableManifest:
    """Per-table row/byte stats written next to the generated CSVs."""

    rows: int
    bytes: int
    truncated_fields: int = 0
    extra_field_rows: int = 0
    short_field_rows: int = 0
    source_files: int = 0


@dataclass(frozen=True)
class CsvManifest:
    """Conversion manifest used to reconcile Blob/BULK INSERT row counts."""

    month: str
    tables: dict[str, CsvTableManifest]
    format_version: int = 1


def csv_manifest_path(month: str) -> Path:
    return receita_bcp_dir(month) / MANIFEST_NAME


def count_csv_rows(path: Path) -> int:
    """Count LF-terminated rows in a generated load CSV."""
    total = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(_NEWLINE_CHUNK)
            if not chunk:
                break
            total += chunk.count(b"\n")
    return total


def write_csv_manifest(month: str, tables: dict[str, CsvTableManifest]) -> Path:
    """Persist conversion stats so later Blob/SQL steps can reconcile counts."""
    path = csv_manifest_path(month)
    payload = {
        "format_version": CSV_FORMAT_VERSION,
        "month": month,
        "tables": {name: asdict(item) for name, item in tables.items()},
    }
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return path


def load_csv_manifest(month: str) -> CsvManifest:
    """Read ``manifest.json``, or rebuild it by counting existing CSV lines."""
    path = csv_manifest_path(month)
    if path.is_file():
        raw = json.loads(path.read_text(encoding="utf-8"))
        tables = {
            name: CsvTableManifest(
                rows=int(item["rows"]),
                bytes=int(item["bytes"]),
                truncated_fields=int(item.get("truncated_fields", 0)),
                extra_field_rows=int(item.get("extra_field_rows", 0)),
                short_field_rows=int(item.get("short_field_rows", 0)),
                source_files=int(item.get("source_files", 0)),
            )
            for name, item in (raw.get("tables") or {}).items()
        }
        if tables:
            return CsvManifest(
                month=str(raw.get("month") or month), tables=tables,
                format_version=int(raw.get("format_version", 1)),
            )
    return _manifest_from_csvs(month)


def _manifest_from_csvs(month: str) -> CsvManifest:
    bcp_dir = receita_bcp_dir(month)
    known = set(LOOKUP_TABLES) | set(LARGE_TABLES)
    tables: dict[str, CsvTableManifest] = {}
    if bcp_dir.is_dir():
        for csv_path in sorted(bcp_dir.glob("*.csv")):
            if csv_path.stem not in known:
                continue
            tables[csv_path.stem] = CsvTableManifest(
                rows=count_csv_rows(csv_path),
                bytes=csv_path.stat().st_size,
            )
    if not tables:
        raise FileNotFoundError(
            f"Nenhum manifest.json nem CSV de carga em {bcp_dir}"
        )
    print(
        f"[AVISO] {csv_manifest_path(month)} ausente; "
        "contagem de linhas reconstruída a partir dos CSVs locais"
    )
    return CsvManifest(month=month, tables=tables)


def require_current_csv_manifest(month: str, tables: list[str]) -> CsvManifest:
    """Reject stale/incomplete artifacts before upload or destructive SQL setup."""
    # Do not scan huge legacy files merely to reject an unversioned load.
    if not csv_manifest_path(month).is_file():
        raise RuntimeError("Manifest versionado ausente; regenere os CSVs da Receita.")
    manifest = load_csv_manifest(month)
    if manifest.format_version != CSV_FORMAT_VERSION or manifest.month != month:
        raise RuntimeError("Formato de CSV antigo/incompatível; regenere os CSVs da Receita.")
    required = set(tables) | {"empresas", "estabelecimento", "estabelecimento_cnae"}
    if not required.issubset(tables) or not required.issubset(manifest.tables):
        raise RuntimeError("Carga incompleta: empresas, estabelecimento e estabelecimento_cnae são obrigatórios.")
    for table in required:
        path = receita_bcp_dir(month) / f"{table}.csv"
        if not path.is_file() or path.stat().st_size != manifest.tables[table].bytes:
            raise RuntimeError(f"CSV {table} ausente ou diferente do manifest; regenere a carga.")
    return manifest


def expected_rows_for(month: str, table: str, csv_path: Path) -> int:
    """Return expected BULK INSERT rows for one table."""
    try:
        manifest = load_csv_manifest(month)
    except FileNotFoundError:
        return count_csv_rows(csv_path)
    item = manifest.tables.get(table)
    if item is None:
        return count_csv_rows(csv_path)
    return item.rows


def descompactar_zips(zip_dir: Path, extract_dir: Path) -> None:
    """Extract all *.zip under zip_dir into extract_dir."""
    extract_dir.mkdir(parents=True, exist_ok=True)
    for arq in sorted(zip_dir.glob("*.zip")):
        print("Descompactando:", arq)
        with zipfile.ZipFile(arq, "r") as zf:
            zf.extractall(extract_dir)


def _max_lengths_for(tabela: str) -> list[int]:
    spec = COLUMN_MAXLEN[tabela]
    return [spec[name] for name in colunas[tabela]]


def convert_file_streaming(
    origem_path: Path | str,
    destino_path: Path | str,
    colunas_tabela: list[str],
    *,
    origem_encoding: str = "latin-1",
    destino_encoding: str = "utf-8",
    sep_origem: str = ";",
    sep_destino: str = "|",
    flush_every: int = 300_000,
    table_name: str | None = None,
    max_lengths: list[int] | None = None,
    cnae_path: Path | None = None,
) -> ConvertStats:
    """Stream-convert a Receita CSV into a pipe-delimited UTF-8 BCP file."""
    ncols = len(colunas_tabela)
    origem = Path(origem_path)
    destino = Path(destino_path)
    label = table_name or destino.name
    stats = ConvertStats()
    warnings = 0
    line_no = 0

    try:
        with (
            origem.open("r", encoding=origem_encoding, newline="") as fin,
            destino.open("ab") as fout,
            (cnae_path.open("ab") if cnae_path is not None else nullcontext()) as fcnae,
        ):
            reader = csv.reader(
                fin,
                delimiter=sep_origem,
                quotechar='"',
                escapechar=None,
            )
            buffer: list[bytes] = []
            write = fout.write

            for line_no, row in enumerate(reader, start=1):
                if len(row) > ncols:
                    extra = len(row) - ncols
                    row = row[: ncols - 1] + [sep_origem.join(row[ncols - 1 :])]
                    stats.extra_field_rows += 1
                    if warnings < _CSV_WARN_LIMIT:
                        print(
                            f"[AVISO] {label} {origem.name} linha {line_no}: "
                            f"{ncols + extra} campos (esperado {ncols}); "
                            f"extras concatenados em '{colunas_tabela[-1]}'"
                        )
                        warnings += 1
                elif len(row) < ncols:
                    stats.short_field_rows += 1
                    if warnings < _CSV_WARN_LIMIT:
                        print(
                            f"[AVISO] {label} {origem.name} linha {line_no}: "
                            f"{len(row)} campos (esperado {ncols}); "
                            f"completando com vazio"
                        )
                        warnings += 1
                    row += [""] * (ncols - len(row))

                cleaned: list[str] = []
                for idx, raw in enumerate(row):
                    value = sanitize_field(raw)
                    limit = max_lengths[idx] if max_lengths else None
                    if limit is not None and len(value) > limit:
                        stats.truncated_fields += 1
                        if warnings < _CSV_WARN_LIMIT:
                            preview = value[:80]
                            print(
                                f"[AVISO] {label} {origem.name} linha {line_no} "
                                f"coluna {idx + 1} ({colunas_tabela[idx]}): "
                                f"{len(value)} chars > {limit}; truncando. "
                                f"valor={preview!r}"
                            )
                            warnings += 1
                        value = value[:limit]
                    cleaned.append(value)

                if table_name == "empresas":
                    cleaned[4] = normalize_capital(cleaned[4])
                if fcnae is not None:
                    derived = establishment_cnaes(cleaned)
                    fcnae.write("".join(
                        f"{cnpj}|{code}|{primary}\n" for cnpj, code, primary in derived
                    ).encode(destino_encoding))
                    stats.cnae_rows += len(derived)

                line = sep_destino.join(cleaned) + "\n"
                buffer.append(line.encode(destino_encoding))
                stats.rows += 1

                if len(buffer) >= flush_every:
                    write(b"".join(buffer))
                    buffer = []
                    print(
                        f"  ... {label}: {stats.rows:,} linhas "
                        f"({origem.name})",
                        flush=True,
                    )

            if buffer:
                write(b"".join(buffer))
    except csv.Error as exc:
        print(
            f"[ERRO] CSV inválido em {label} arquivo={origem} "
            f"linha≈{line_no}: {exc}"
        )
        raise
    except OSError as exc:
        print(
            f"[ERRO] I/O ao gerar CSV {label} origem={origem} "
            f"destino={destino} linha≈{line_no}: {exc}"
        )
        raise
    except Exception as exc:
        print(
            f"[ERRO] Falha inesperada gerando CSV {label} "
            f"origem={origem} linha≈{line_no}: "
            f"{type(exc).__name__}: {exc}"
        )
        raise

    if warnings >= _CSV_WARN_LIMIT and (
        stats.truncated_fields or stats.extra_field_rows or stats.short_field_rows
    ):
        print(
            f"[AVISO] {label} {origem.name}: avisos adicionais omitidos "
            f"(limite {_CSV_WARN_LIMIT}). "
            f"truncados={stats.truncated_fields} "
            f"extras={stats.extra_field_rows} "
            f"curtos={stats.short_field_rows}"
        )
    return stats


def _match_files(extract_dir: Path, padrao: str) -> list[Path]:
    matches = [
        p
        for p in extract_dir.rglob("*")
        if p.is_file() and padrao.upper() in p.name.upper()
    ]
    return sorted(matches)


def prepare_bcp_csvs(month: str) -> list[str]:
    """Unzip Receita files, convert to BCP CSVs; return tables that have CSVs."""
    ensure_dirs()
    zip_dir = receita_zip_dir(month)
    extract_dir = receita_extracted_dir(month)
    bcp_dir = receita_bcp_dir(month)
    bcp_dir.mkdir(parents=True, exist_ok=True)
    # Never leave a completed manifest pointing to partially regenerated files.
    csv_manifest_path(month).unlink(missing_ok=True)

    if not any(zip_dir.glob("*.zip")):
        print(f"[AVISO] Nenhum zip em {zip_dir}")
    else:
        try:
            descompactar_zips(zip_dir, extract_dir)
        except zipfile.BadZipFile as exc:
            print(f"[ERRO] Zip corrompido em {zip_dir}: {exc}")
            raise
        except OSError as exc:
            print(f"[ERRO] Falha ao descompactar zips de {zip_dir}: {exc}")
            raise

    tables_with_csv: list[str] = []
    table_manifests: dict[str, CsvTableManifest] = {}

    for padrao, tabela in pattern_to_table.items():
        arquivos = _match_files(extract_dir, padrao)
        if not arquivos:
            print(
                f"[AVISO] Nenhum arquivo extraído com padrão {padrao!r} "
                f"para tabela {tabela} em {extract_dir}"
            )
            continue

        destino = bcp_dir / f"{tabela}.csv"
        if destino.exists():
            destino.unlink()

        print(f"\nProcessando {tabela} (padrão: {padrao})")
        total = ConvertStats()
        cnae_path = bcp_dir / "estabelecimento_cnae.csv" if tabela == "estabelecimento" else None
        if cnae_path is not None:
            cnae_path.write_bytes(b"")
        max_lengths = _max_lengths_for(tabela)
        try:
            for origem in arquivos:
                print("  - Lendo:", origem)
                try:
                    stats = convert_file_streaming(
                        origem,
                        destino,
                        colunas[tabela],
                        table_name=tabela,
                        max_lengths=max_lengths,
                        cnae_path=cnae_path,
                    )
                except Exception as exc:
                    print(
                        f"[ERRO] Falha gerando {destino.name} a partir de "
                        f"{origem}: {type(exc).__name__}: {exc}"
                    )
                    if destino.exists():
                        destino.unlink()
                        print(f"[ERRO] CSV parcial removido: {destino}")
                    raise
                total.rows += stats.rows
                total.cnae_rows += stats.cnae_rows
                total.truncated_fields += stats.truncated_fields
                total.extra_field_rows += stats.extra_field_rows
                total.short_field_rows += stats.short_field_rows
                print(
                    f"  - {origem.name}: {stats.rows:,} linhas "
                    f"(truncados={stats.truncated_fields} "
                    f"extras={stats.extra_field_rows} "
                    f"curtos={stats.short_field_rows})"
                )
        except Exception:
            print(f"[ERRO] Abortando geração de {tabela}.csv")
            raise

        rows_written = total.rows
        if tabela in LOOKUP_TABLES:
            try:
                rows_written = _dedupe_lookup_csv(destino, tabela)
            except Exception as exc:
                print(
                    f"[ERRO] Falha no dedupe de {destino.name}: "
                    f"{type(exc).__name__}: {exc}"
                )
                raise

        size = destino.stat().st_size if destino.exists() else 0
        print(
            f"  → Gerado: {destino} ({size:,} bytes, {rows_written:,} linhas)"
        )
        if total.truncated_fields:
            print(
                f"  [AVISO] {tabela}: {total.truncated_fields} campo(s) "
                f"truncado(s) para caber no NVARCHAR do BCP"
            )
        table_manifests[tabela] = CsvTableManifest(
            rows=rows_written,
            bytes=size,
            truncated_fields=total.truncated_fields,
            extra_field_rows=total.extra_field_rows,
            short_field_rows=total.short_field_rows,
            source_files=len(arquivos),
        )
        if tabela not in tables_with_csv:
            tables_with_csv.append(tabela)
        if cnae_path is not None:
            table_manifests["estabelecimento_cnae"] = CsvTableManifest(
                rows=total.cnae_rows, bytes=cnae_path.stat().st_size,
                source_files=len(arquivos),
            )
            tables_with_csv.append("estabelecimento_cnae")

    missing = [t for t in _REQUIRED_BCP_TABLES if t not in tables_with_csv]
    if missing:
        raise FileNotFoundError(
            "CSV obrigatório não gerado para: "
            + ", ".join(missing)
            + f" (extraídos em {extract_dir})"
        )

    fused = [
        name
        for name, item in table_manifests.items()
        if item.extra_field_rows or item.short_field_rows
    ]
    if fused:
        print(
            "[AVISO] Linhas com campo extra/curto (possível fusão/perda de "
            "registro) em: "
            + ", ".join(
                f"{name} (extras={table_manifests[name].extra_field_rows}, "
                f"curtos={table_manifests[name].short_field_rows})"
                for name in fused
            )
        )

    manifest_path = write_csv_manifest(month, table_manifests)
    print(f"  → Manifesto de carga: {manifest_path}")
    return tables_with_csv


def _dedupe_lookup_csv(csv_path: Path, tabela: str) -> int:
    """Drop duplicate lookup codes (keeps first) before BCP. Return final rows."""
    import pandas as pd

    cols = colunas[tabela]
    if not csv_path.is_file() or csv_path.stat().st_size == 0:
        print(f"  [AVISO] {tabela}: CSV vazio, skip dedupe ({csv_path})")
        return 0
    try:
        df = pd.read_csv(
            csv_path,
            sep="|",
            dtype=str,
            header=None,
            names=cols,
            encoding="utf-8",
            keep_default_na=False,
        )
    except Exception as exc:
        print(
            f"[ERRO] {tabela}: pandas não leu {csv_path.name} para dedupe: "
            f"{type(exc).__name__}: {exc}"
        )
        raise
    if df.empty:
        print(f"  [AVISO] {tabela}: {csv_path.name} sem linhas após leitura")
        return 0
    codigo_col = cols[0]
    df[codigo_col] = df[codigo_col].astype(str).str.strip()
    before = len(df)
    df = df.drop_duplicates(subset=[codigo_col], keep="first")
    dropped = before - len(df)
    if dropped:
        print(f"  -> drop_duplicates {csv_path.name}: {dropped} linha(s) em {codigo_col}")
    df.to_csv(
        csv_path,
        sep="|",
        index=False,
        header=False,
        encoding="utf-8",
        lineterminator="\n",
    )
    return int(len(df))


def _prepare_bcp_heaps() -> None:
    """Restore CSV v2 column order and remove indexes from large load targets."""
    sql_path = SQL_DIR / "01b_prepare_bcp_heaps.sql"
    print(
        "Preparando heaps Receita para BCP "
        "(capital DECIMAL, remove índices e cnpj computado, alarga colunas)..."
    )
    run_sql_file(get_engine(), sql_path, autocommit=True)


def _truncate_bcp_tables(tables: list[str]) -> None:
    """Empty target heaps before BCP so reruns do not append duplicates."""
    engine = get_engine()
    with engine.begin() as conn:
        for table in tables:
            exists = conn.execute(
                text(
                    "SELECT 1 FROM INFORMATION_SCHEMA.TABLES "
                    "WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = :t"
                ),
                {"t": table},
            ).scalar()
            if not exists:
                continue
            try:
                conn.execute(text(f"TRUNCATE TABLE dbo.[{table}]"))
            except Exception:
                # FKs or other blockers: fall back to DELETE
                conn.execute(text(f"DELETE FROM dbo.[{table}]"))
            print(f"  cleared dbo.{table} before BCP")


def _bcp_command(
    tabela: str,
    csv_name: str,
    servidor: str,
    banco: str,
    usuario: str,
    senha: str,
) -> str:
    return (
        f'bcp {banco}.dbo.{tabela} in "{csv_name}" '
        f'-S {servidor} -U {usuario} -P "{senha}" '
        f'{_BCP_FLAGS} -e "{tabela}_err.txt"'
    )


def _ordered_tables(tabelas: list[str]) -> tuple[list[str], list[str]]:
    present = set(tabelas)
    lookups = [t for t in LOOKUP_TABLES if t in present]
    large = [t for t in LARGE_TABLES if t in present]
    extras = [t for t in tabelas if t not in lookups and t not in large]
    return lookups, large + extras


def gerar_bcp_bat(
    tabelas: list[str],
    bcp_dir: Path,
    servidor: str,
    banco: str,
    usuario: str,
    senha: str,
    *,
    parallel: bool = False,
) -> tuple[Path, Path]:
    """
    Write importar_bcp.ps1 and importar_bcp.bat under bcp_dir.

    Lookups run sequentially first; large tables run sequentially by default
    so BCP stdout is visible. Scripts embed DB password — treat as secrets.
    """
    bcp_dir.mkdir(parents=True, exist_ok=True)
    lookups, large = _ordered_tables(tabelas)

    bat_path = bcp_dir / "importar_bcp.bat"
    ps1_path = bcp_dir / "importar_bcp.ps1"

    # --- PowerShell ---------------------------------------------------------
    # Scripts embed DB password — keep out of git (see .gitignore).
    ps_lines: list[str] = [
        "# WARNING: contains DB password — do not commit",
        f'$BcpDir = "{bcp_dir}"',
        f'$Servidor = "{servidor}"',
        f'$Banco = "{banco}"',
        f'$Usuario = "{usuario}"',
        f'$Senha = "{senha}"',
        "Set-Location -LiteralPath $BcpDir",
        "$ErrorActionPreference = 'Stop'",
        "",
        "function Invoke-Bcp([string]$Tabela) {",
        '  Write-Host ("=== BCP " + $Tabela + " ===")',
        '  $csv = Join-Path $BcpDir ($Tabela + ".csv")',
        '  $err = Join-Path $BcpDir ($Tabela + "_err.txt")',
        '  if (Test-Path $err) { Remove-Item $err -Force }',
        '  $target = "$Banco.dbo.$Tabela"',
        "  & bcp $target in $csv -S $Servidor -U $Usuario -P $Senha "
        "`-c -C 65001 -t '|' -h 'TABLOCK' -r '0x0a' -b 250000 -e $err",
        "  $code = $LASTEXITCODE",
        "  if ($code -ne 0) {",
        '    Write-Host ("[ERRO] bcp " + $Tabela + " exit=" + $code)',
        '    if (Test-Path $err) { Get-Content $err -TotalCount 40 }',
        '    throw ("bcp failed for " + $Tabela + " (" + $code + ")")',
        "  }",
        "}",
        "",
    ]

    if lookups:
        ps_lines.append("# Lookups (sequential)")
        for t in lookups:
            ps_lines.append(f'Invoke-Bcp -Tabela "{t}"')
        ps_lines.append("")

    if large:
        ps_lines.append(
            'Write-Host "Lookups ok. Tabelas grandes (pode levar horas; '
            'o ultimo \'N linhas copiadas\' dos lookups NAO e empresas/estabelecimento)."'
        )
        if parallel and len(large) > 1:
            ps_lines.append("# Large tables (parallel jobs)")
            ps_lines.append("$script = {")
            ps_lines.append("  param($Tabela, $Dir, $Banco, $Servidor, $Usuario, $Senha)")
            ps_lines.append("  Set-Location -LiteralPath $Dir")
            ps_lines.append('  Write-Host ("=== BCP " + $Tabela + " (job) ===")')
            ps_lines.append('  $csv = Join-Path $Dir ($Tabela + ".csv")')
            ps_lines.append('  $err = Join-Path $Dir ($Tabela + "_err.txt")')
            ps_lines.append('  if (Test-Path $err) { Remove-Item $err -Force }')
            ps_lines.append('  $target = "$Banco.dbo.$Tabela"')
            ps_lines.append(
                "  & bcp $target in $csv -S $Servidor -U $Usuario -P $Senha "
                "`-c -C 65001 -t '|' -h 'TABLOCK' -r '0x0a' -b 250000 -e $err"
            )
            ps_lines.append(
                '  if ($LASTEXITCODE -ne 0) { throw ("bcp failed for " + $Tabela) }'
            )
            ps_lines.append("}")
            ps_lines.append("$jobs = @()")
            for t in large:
                ps_lines.append(
                    f'$jobs += Start-Job -ScriptBlock $script -ArgumentList '
                    f'"{t}", $BcpDir, $Banco, $Servidor, $Usuario, $Senha'
                )
            ps_lines.extend(
                [
                    "while ($jobs | Where-Object { $_.State -eq 'Running' }) {",
                    "  $done = Wait-Job $jobs -Any -Timeout 30",
                    "  if ($done) { Receive-Job $done }",
                    "}",
                    "Receive-Job $jobs",
                    "$failed = @($jobs | Where-Object { $_.State -ne 'Completed' })",
                    "Remove-Job $jobs -Force",
                    "if ($failed.Count -gt 0) { throw 'One or more parallel bcp jobs failed' }",
                ]
            )
        else:
            ps_lines.append("# Large tables (sequential)")
            for t in large:
                ps_lines.append(f'Invoke-Bcp -Tabela "{t}"')

    ps1_path.write_text("\n".join(ps_lines) + "\n", encoding="utf-8")

    # --- CMD batch ----------------------------------------------------------
    bat_lines: list[str] = [
        "@echo off",
        "REM WARNING: contains DB password — do not commit",
        f'cd /d "{bcp_dir}"',
        "setlocal",
    ]

    for t in lookups:
        bat_lines.append(
            _bcp_command(t, f"{t}.csv", servidor, banco, usuario, senha)
        )
        bat_lines.append("if errorlevel 1 exit /b 1")

    if large:
        if parallel and len(large) > 1:
            bat_lines.append("REM Large tables in parallel via start")
            for t in large:
                cmd = _bcp_command(t, f"{t}.csv", servidor, banco, usuario, senha)
                bat_lines.append(
                    f'start "{t}" /min cmd /c "{cmd} > "{t}_bcp.log" 2>&1 '
                    f'& if errorlevel 1 echo FAIL>{t}.fail '
                    f'& echo DONE>{t}.done"'
                )
            for t in large:
                bat_lines.append(f":wait_{t}")
                bat_lines.append(f'if not exist "{t}.done" (')
                bat_lines.append("  timeout /t 2 /nobreak >nul")
                bat_lines.append(f"  goto wait_{t}")
                bat_lines.append(")")
            for t in large:
                bat_lines.append(f'if exist "{t}.fail" (')
                bat_lines.append(f"  echo bcp failed for {t}")
                bat_lines.append("  exit /b 1")
                bat_lines.append(")")
            for t in large:
                bat_lines.append(f'del /q "{t}.done" 2>nul')
                bat_lines.append(f'del /q "{t}.fail" 2>nul')
        else:
            for t in large:
                bat_lines.append(
                    _bcp_command(t, f"{t}.csv", servidor, banco, usuario, senha)
                )
                bat_lines.append("if errorlevel 1 exit /b 1")

    bat_lines.append("endlocal")
    bat_path.write_text("\n".join(bat_lines) + "\n", encoding="cp1252")

    print("Arquivo .PS1 gerado:", ps1_path)
    print("Arquivo .BAT gerado:", bat_path)
    return ps1_path, bat_path


def _powershell_available() -> bool:
    return shutil.which("powershell") is not None or shutil.which("pwsh") is not None


def _column_name(tabela: str, col_number: int) -> str:
    names = colunas.get(tabela, [])
    if 1 <= col_number <= len(names):
        return names[col_number - 1]
    return f"coluna_{col_number}"


def _print_bcp_errors(bcp_dir: Path) -> None:
    """Print err-file sizes and the first truncation messages with column names."""
    err_files = sorted(bcp_dir.glob("*_err.txt"))
    if not err_files:
        print("  nenhum *_err.txt gerado")
        return
    col_re = re.compile(r"Linha\s+(\d+),\s*Coluna\s+(\d+):\s*(.+?)\s*@#")
    for err in err_files:
        size = err.stat().st_size
        tabela = err.name.removesuffix("_err.txt")
        print(f"  err {err.name}: {size} bytes")
        if size == 0:
            continue
        try:
            text_err = err.read_text(encoding="cp1252")
        except UnicodeDecodeError:
            text_err = err.read_text(encoding="utf-8", errors="replace")
        text_err = text_err.replace("\ufffd", "...")
        hits = col_re.findall(text_err)
        if not hits:
            preview = "\n".join(text_err.splitlines()[:20])
            print(preview)
            continue
        shown = 0
        for line_no, col_no, msg in hits:
            if shown >= 15:
                print(f"  ... {len(hits) - shown} erro(s) omitido(s) em {err.name}")
                break
            col_i = int(col_no)
            print(
                f"  [BCP] {tabela} linha {line_no} coluna {col_i} "
                f"({_column_name(tabela, col_i)}): {msg.strip()}"
            )
            shown += 1


def run_bcp(month: str, *, parallel: bool = False) -> None:
    """Generate BCP scripts for existing CSVs and run them; print err sizes."""
    settings = load_db_settings()
    bcp_dir = receita_bcp_dir(month)
    tables = sorted(p.stem for p in bcp_dir.glob("*.csv"))
    if not tables:
        raise FileNotFoundError(f"Nenhum CSV em {bcp_dir}")

    require_current_csv_manifest(month, tables)

    _prepare_bcp_heaps()

    print("Limpando tabelas destino antes do BCP (evita duplicata em reexecução)...")
    _truncate_bcp_tables(tables)

    ps1_path, bat_path = gerar_bcp_bat(
        tables,
        bcp_dir,
        servidor=settings.server,
        banco=settings.database,
        usuario=settings.user_simple,
        senha=settings.secret,
        parallel=parallel,
    )

    lookups, large = _ordered_tables(tables)
    print(
        f"BCP: lookups sequenciais {lookups}; "
        f"tabelas grandes {'em paralelo' if parallel and len(large) > 1 else 'sequenciais'} "
        f"{large}."
    )
    print(
        "O '68 linhas copiadas' de qualificacao_socio é o fim dos lookups; "
        "empresas/estabelecimento começam depois e podem levar horas."
    )

    if _powershell_available():
        shell = "pwsh" if shutil.which("pwsh") else "powershell"
        print(f"Executando {ps1_path} via {shell}...")
        result = subprocess.run(
            [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1_path)],
            check=False,
        )
    else:
        print(f"Executando {bat_path}...")
        result = subprocess.run(
            ["cmd", "/c", str(bat_path)],
            check=False,
        )

    print("Arquivos de erro BCP:")
    _print_bcp_errors(bcp_dir)

    if result.returncode != 0:
        raise RuntimeError(f"BCP finalizou com código {result.returncode}")
