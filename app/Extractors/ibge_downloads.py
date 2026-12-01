"""Download helpers for IBGE/TSE/Receita annual enrichment files."""

from __future__ import annotations

import logging
import re
import shutil
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

from app.Utils.http import RateLimitedSession, criar_sessao_com_retry_e_backoff
from app.Utils.paths import (
    IBGE_LOCALIDADES,
    PIB_BASE_URL,
    POPULACAO_INDEX_URL,
    TOM_MUNICIPIOS_URL,
    TOPONIMICAS_INDEX_URL,
    TSE_IBGE_ZIP_URL,
    TSE_MUNZONA_2024_ZIP_URL,
    ensure_dirs,
)

logger = logging.getLogger(__name__)

_YEAR_RE = re.compile(r"(20\d{2})")


class _HrefParser(HTMLParser):
    """Collect href attributes from an HTML directory listing."""

    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        for key, value in attrs:
            if key.lower() == "href" and value:
                self.hrefs.append(value)


def _list_hrefs(session: RateLimitedSession, index_url: str) -> list[str]:
    response = session.get(index_url, timeout=120)
    response.raise_for_status()
    parser = _HrefParser()
    parser.feed(response.text)
    return parser.hrefs


def _year_from_name(name: str) -> int:
    matches = _YEAR_RE.findall(name)
    return max(int(y) for y in matches) if matches else -1


def _download_file(
    session: RateLimitedSession,
    url: str,
    dest: Path,
    *,
    timeout: int = 600,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        logger.info("Já existe: %s", dest)
        return dest

    temp = dest.with_suffix(dest.suffix + ".part")
    logger.info("Baixando %s → %s", url, dest)
    try:
        with session.get(url, stream=True, timeout=timeout) as response:
            response.raise_for_status()
            with temp.open("wb") as fout:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        fout.write(chunk)
        if not temp.exists() or temp.stat().st_size == 0:
            raise FileNotFoundError(f"Download vazio: {url}")
        temp.replace(dest)
    except Exception:
        if temp.exists():
            temp.unlink(missing_ok=True)
        raise
    return dest


def _pick_zip_member(
    members: list[str],
    *,
    suffix: str,
    name_contains: tuple[str, ...] | None = None,
) -> str:
    suffix_l = suffix.lower()
    for name in members:
        base = Path(name).name
        if not base.lower().endswith(suffix_l):
            continue
        if name_contains:
            upper = base.upper()
            if not all(token.upper() in upper for token in name_contains):
                continue
        return name
    if suffix_l == ".xlsx":
        for name in members:
            if Path(name).name.lower().endswith(".xlsx"):
                return name
    raise FileNotFoundError(
        f"Nenhum *{suffix} adequado no zip (filtros={name_contains}): "
        f"{[Path(m).name for m in members[:15]]}"
    )


def _extract_member(
    zip_path: Path,
    dest_dir: Path,
    *,
    suffix: str = ".csv",
    name_contains: tuple[str, ...] | None = None,
) -> Path:
    """Extract one matching member from zip into dest_dir; return flat path."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        chosen = _pick_zip_member(
            zf.namelist(), suffix=suffix, name_contains=name_contains
        )
        target = dest_dir / Path(chosen).name
        if target.exists() and target.stat().st_size > 0:
            return target
        # Extract to a temp subdir then move the file flat
        staging = dest_dir / f".extract_{zip_path.stem}"
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True, exist_ok=True)
        try:
            zf.extract(chosen, staging)
            extracted = staging / chosen
            shutil.move(str(extracted), str(target))
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        return target


def download_toponimicas(
    dest_dir: Path,
    session: RateLimitedSession | None = None,
) -> Path:
    """Latest Alteracoes_Toponimicas_Municipais_YYYY.xls from geotftp."""
    session = session or criar_sessao_com_retry_e_backoff()
    hrefs = _list_hrefs(session, TOPONIMICAS_INDEX_URL)
    candidates = [
        h
        for h in hrefs
        if h.lower().endswith(".xls") and "alteracoes_toponimicas" in h.lower()
    ]
    if not candidates:
        raise FileNotFoundError(
            f"Nenhum .xls de alterações toponímicas em {TOPONIMICAS_INDEX_URL}"
        )
    best = max(candidates, key=_year_from_name)
    url = urljoin(TOPONIMICAS_INDEX_URL, best)
    return _download_file(session, url, dest_dir / Path(best).name)


_POP_NAME_PREFIXES: tuple[str, ...] = ("POP", "ESTIMATIVA_DOU_")
_POP_SPREADSHEET_SUFFIXES: tuple[str, ...] = (".xlsx", ".xls")


def _is_pop_spreadsheet(href: str) -> bool:
    """True for POP*.xls(x) or estimativa_dou_*.xls(x) (not pdf/ods)."""
    name = Path(href.split("?", 1)[0]).name
    suffix = Path(name).suffix.lower()
    stem = name.upper()
    return suffix in _POP_SPREADSHEET_SUFFIXES and stem.startswith(_POP_NAME_PREFIXES)


def _pop_spreadsheet_rank(href: str) -> tuple[int, int, str]:
    """Prefer newer year/date in the name, then .xlsx over .xls."""
    name = Path(href.split("?", 1)[0]).name
    suffix = Path(name).suffix.lower()
    ext_rank = 1 if suffix == ".xlsx" else 0
    return (_year_from_name(name), ext_rank, name)


def download_populacao(
    dest_dir: Path,
    session: RateLimitedSession | None = None,
) -> Path:
    """Latest municipal estimates spreadsheet under Estimativas_YYYY/.

    IBGE used ``POPYYYY_*.xls`` through 2025 and switched to
    ``estimativa_dou_YYYY.xlsx`` in 2026. Walk year folders newest-first so a
    folder that only has PDF/ODS does not abort the download.
    """
    session = session or criar_sessao_com_retry_e_backoff()
    hrefs = _list_hrefs(session, POPULACAO_INDEX_URL)
    folders = sorted(
        {h for h in hrefs if "Estimativas_20" in h and h.endswith("/")},
        key=_year_from_name,
        reverse=True,
    )
    if not folders:
        raise FileNotFoundError(
            f"Sem pastas Estimativas_20XX em {POPULACAO_INDEX_URL}"
        )

    pops: list[str] = []
    folder_url = ""
    for folder in folders:
        folder_url = urljoin(POPULACAO_INDEX_URL, folder)
        files = _list_hrefs(session, folder_url)
        pops = [h for h in files if _is_pop_spreadsheet(h)]
        if pops:
            break

    if not pops:
        raise FileNotFoundError(
            "Sem POP*.xls(x) ou estimativa_dou_*.xls(x) nas pastas "
            f"Estimativas_20XX em {POPULACAO_INDEX_URL}"
        )

    best = max(pops, key=_pop_spreadsheet_rank)
    url = urljoin(folder_url, best)
    return _download_file(session, url, dest_dir / Path(best).name)


def download_pib(
    dest_dir: Path,
    session: RateLimitedSession | None = None,
) -> Path:
    """Download PIB base zip and extract the XLSX."""
    session = session or criar_sessao_com_retry_e_backoff()
    zip_path = _download_file(
        session, PIB_BASE_URL, dest_dir / "base_de_dados_2010_2023_xlsx.zip"
    )
    return _extract_member(zip_path, dest_dir, suffix=".xlsx")


def download_tom(
    dest_dir: Path,
    session: RateLimitedSession | None = None,
) -> Path:
    """Receita Federal municipios.csv (TOM ↔ IBGE)."""
    session = session or criar_sessao_com_retry_e_backoff()
    return _download_file(
        session, TOM_MUNICIPIOS_URL, dest_dir / "municipios_tom_ibge.csv"
    )


def download_tse_ibge(
    dest_dir: Path,
    session: RateLimitedSession | None = None,
) -> Path:
    """TSE↔IBGE municipality codes zip → municipio_tse_ibge.csv."""
    session = session or criar_sessao_com_retry_e_backoff()
    zip_path = _download_file(
        session, TSE_IBGE_ZIP_URL, dest_dir / "municipio_tse_ibge.zip"
    )
    return _extract_member(
        zip_path,
        dest_dir,
        name_contains=("municipio_tse_ibge",),
        suffix=".csv",
    )


def download_munzona(
    dest_dir: Path,
    session: RateLimitedSession | None = None,
) -> Path:
    """TSE 2024 votação munzona zip → BRASIL CSV (~48 MB)."""
    session = session or criar_sessao_com_retry_e_backoff()
    zip_path = _download_file(
        session,
        TSE_MUNZONA_2024_ZIP_URL,
        dest_dir / "votacao_candidato_munzona_2024.zip",
        timeout=1200,
    )
    try:
        return _extract_member(
            zip_path,
            dest_dir,
            name_contains=("BRASIL",),
            suffix=".csv",
        )
    except FileNotFoundError:
        return _extract_member(
            zip_path,
            dest_dir,
            name_contains=("munzona",),
            suffix=".csv",
        )


def ensure_annual_enrichment_files(
    dest_dir: Path | None = None,
    session: RateLimitedSession | None = None,
) -> dict[str, Path]:
    """
    Download all annual enrichment files if missing.

    Returns keys: toponymic, tom, tse, munzona, pop, pib
    """
    ensure_dirs()
    dest = Path(dest_dir or IBGE_LOCALIDADES)
    dest.mkdir(parents=True, exist_ok=True)
    session = session or criar_sessao_com_retry_e_backoff()

    return {
        "toponymic": download_toponimicas(dest, session),
        "tom": download_tom(dest, session),
        "tse": download_tse_ibge(dest, session),
        "munzona": download_munzona(dest, session),
        "pop": download_populacao(dest, session),
        "pib": download_pib(dest, session),
    }
