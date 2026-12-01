"""Async WebDAV + HTML download helpers for Receita CNPJ open data."""

from __future__ import annotations

import asyncio
import logging
import os
import re
from pathlib import Path
from typing import TypedDict
from urllib.parse import unquote, urljoin
from xml.etree import ElementTree

import aiofiles
import aiohttp
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

BASE_URL = "https://arquivos.receitafederal.gov.br"
ROOT_PATH = "/public.php/dav/files/YggdBLfdninEJX9/"
HTML_INDEX_URL = f"{BASE_URL}/cnpj/dados_abertos_cnpj/"

MAX_CONCURRENT_DOWNLOADS = 4
CHUNK_SIZE = 16 * 1024 * 1024
SHARE_TOKEN = "YggdBLfdninEJX9"

TIMEOUT = aiohttp.ClientTimeout(
    total=None,
    connect=60,
    sock_connect=60,
    sock_read=None,
)

_MONTH_RE = re.compile(r"^\d{4}-\d{2}/?$")

EXPECTED_ZIP_STEMS: tuple[str, ...] = (
    *(f"Empresas{i}" for i in range(10)),
    *(f"Estabelecimentos{i}" for i in range(10)),
    *(f"Socios{i}" for i in range(10)),
    "Simples",
    "Cnaes",
    "Motivos",
    "Municipios",
    "Naturezas",
    "Paises",
    "Qualificacoes",
)


class ReceitaDownloadError(RuntimeError):
    """Integrity error after a listing succeeded; do not fall back to HTML."""


def expected_zip_names() -> frozenset[str]:
    return frozenset(f"{stem}.zip" for stem in EXPECTED_ZIP_STEMS)


def assert_expected_zips_present(
    names: set[str],
    *,
    source: str,
) -> None:
    """Fail-fast when a monthly dump is missing a required part."""
    missing = sorted(expected_zip_names() - names)
    if missing:
        raise ReceitaDownloadError(
            f"{source} missing required Receita zip(s): " + ", ".join(missing)
        )


def zip_names_on_disk(output_dir: Path) -> set[str]:
    return {path.name for path in output_dir.glob("*.zip") if path.is_file()}


class DavItem(TypedDict):
    href: str
    url: str
    is_dir: bool
    size: int | None
    content_type: str | None


def build_url(href: str) -> str:
    return f"{BASE_URL}{href}"


def zip_path_from_href(href: str, output_dir: Path) -> Path:
    """Map a DAV href to a flat file under output_dir (filename only)."""
    parts = href.split("/")
    try:
        idx = parts.index(SHARE_TOKEN)
    except ValueError:
        name = unquote(Path(href).name)
        return output_dir / name

    relative = [unquote(p) for p in parts[idx + 1 :] if p]
    if not relative:
        raise ValueError(f"Cannot derive filename from href: {href}")
    return output_dir / relative[-1]


def is_collection(response_el: ElementTree.Element, ns: dict[str, str]) -> bool:
    return response_el.find(".//d:collection", ns) is not None


def parse_dav_xml(xml_text: str, month: str) -> list[DavItem]:
    root = ElementTree.fromstring(xml_text)
    ns = {"d": "DAV:"}
    items: list[DavItem] = []

    for response in root.findall("d:response", ns):
        href_el = response.find("d:href", ns)
        if href_el is None or href_el.text is None:
            continue
        if month not in href_el.text:
            continue

        href = href_el.text
        size_el = response.find(".//d:getcontentlength", ns)
        content_type_el = response.find(".//d:getcontenttype", ns)

        size: int | None = None
        if size_el is not None and size_el.text:
            try:
                size = int(size_el.text)
            except ValueError:
                size = None

        items.append(
            {
                "href": href,
                "url": build_url(href),
                "is_dir": is_collection(response, ns),
                "size": size,
                "content_type": (
                    content_type_el.text if content_type_el is not None else None
                ),
            }
        )

    return items


async def dav_list(session: aiohttp.ClientSession, href: str, month: str) -> list[DavItem]:
    url = build_url(href)
    headers = {"Depth": "1"}
    async with session.request("PROPFIND", url, headers=headers) as resp:
        resp.raise_for_status()
        text = await resp.text()
    return parse_dav_xml(text, month)


async def discover_files(
    session: aiohttp.ClientSession,
    start_href: str,
    month: str,
) -> list[DavItem]:
    queue = [start_href]
    discovered: list[DavItem] = []
    visited: set[str] = set()

    while queue:
        current = queue.pop(0)
        if current in visited:
            continue
        visited.add(current)

        logger.info("[LIST] %s", current)
        try:
            items = await dav_list(session, current, month)
        except (aiohttp.ClientError, OSError, ElementTree.ParseError) as exc:
            logger.error("[ERROR LIST] %s: %s", current, exc)
            raise

        for item in items:
            href = item["href"]
            if href.rstrip("/") == current.rstrip("/"):
                continue
            if item["is_dir"]:
                queue.append(href)
            else:
                discovered.append(item)

    return discovered


async def download_file(
    session: aiohttp.ClientSession,
    url: str,
    output_path: Path,
    semaphore: asyncio.Semaphore,
    *,
    expected_size: int | None = None,
) -> Path:
    async with semaphore:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = output_path.with_suffix(output_path.suffix + ".part")
        logger.info("[DOWNLOAD] %s", output_path.name)

        try:
            async with session.get(url) as resp:
                resp.raise_for_status()
                async with aiofiles.open(temp_path, "wb") as handle:
                    async for chunk in resp.content.iter_chunked(CHUNK_SIZE):
                        await handle.write(chunk)

            os.replace(temp_path, output_path)
            written = output_path.stat().st_size
            if expected_size:
                if written != expected_size:
                    output_path.unlink(missing_ok=True)
                    raise ReceitaDownloadError(
                        f"{output_path.name}: downloaded {written:,} bytes, "
                        f"expected {expected_size:,}"
                    )
            logger.info("[DONE] %s (%s bytes)", output_path.name, f"{written:,}")
            return output_path
        except ReceitaDownloadError:
            raise
        except (aiohttp.ClientError, OSError) as exc:
            logger.error("[ERROR DOWNLOAD] %s: %s", output_path.name, exc)
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                pass
            raise ReceitaDownloadError(
                f"Failed to download {output_path.name}: {exc}"
            ) from exc


def _completed_downloads(results: list[object], *, label: str) -> list[Path]:
    errors = [item for item in results if isinstance(item, Exception)]
    if errors:
        detail = "; ".join(str(item) for item in errors[:8])
        extra = f" (+{len(errors) - 8} more)" if len(errors) > 8 else ""
        raise ReceitaDownloadError(
            f"{len(errors)} {label} failed: {detail}{extra}"
        ) from errors[0]
    return [path for path in results if isinstance(path, Path)]


async def _download_urls(
    url_to_path: list[tuple[str, Path]],
) -> list[Path]:
    connector = aiohttp.TCPConnector(limit=10, ttl_dns_cache=300, force_close=False)
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_DOWNLOADS)

    async with aiohttp.ClientSession(timeout=TIMEOUT, connector=connector) as session:
        tasks = [
            download_file(session, url, path, semaphore) for url, path in url_to_path
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

    return _completed_downloads(results, label="download(s)")


async def _download_via_dav_async(month: str, output_dir: Path) -> list[Path]:
    connector = aiohttp.TCPConnector(limit=10, ttl_dns_cache=300, force_close=False)
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_DOWNLOADS)

    async with aiohttp.ClientSession(timeout=TIMEOUT, connector=connector) as session:
        logger.info("Discovering DAV files for month=%s", month)
        files = await discover_files(session, ROOT_PATH, month)
        if not files:
            raise FileNotFoundError(
                f"No DAV files found under {ROOT_PATH} for month {month}"
            )

        listed_names = {
            zip_path_from_href(item["href"], output_dir).name for item in files
        }
        assert_expected_zips_present(listed_names, source=f"DAV listing {month}")

        total_size = sum(item["size"] or 0 for item in files)
        logger.info(
            "Files found: %s (%.2f GB)",
            len(files),
            total_size / (1024**3),
        )

        tasks = [
            download_file(
                session,
                item["url"],
                zip_path_from_href(item["href"], output_dir),
                semaphore,
                expected_size=item["size"] if item["size"] else None,
            )
            for item in files
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

    paths = _completed_downloads(results, label="DAV download(s)")
    assert_expected_zips_present(
        zip_names_on_disk(output_dir), source=f"DAV disk {output_dir}"
    )
    return paths


def download_via_dav(month: str, output_dir: Path) -> list[Path]:
    """Download CNPJ zips for month via WebDAV PROPFIND into output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    return asyncio.run(_download_via_dav_async(month, output_dir))


def _list_html_month_folders(html: str) -> list[str]:
    """Return sorted YYYY-MM folder names from the dados_abertos index page."""
    soup = BeautifulSoup(html, features="lxml")
    months: set[str] = set()
    for link in soup.find_all("a"):
        href = link.get("href")
        if not href:
            continue
        # Legacy scrape: folder hrefs start with "20" (e.g. "2026-08/")
        href_str = str(href).strip()
        if not href_str.startswith("20"):
            continue
        candidate = href_str.rstrip("/").split("/")[-1]
        if _MONTH_RE.match(f"{candidate}/"):
            months.add(candidate)
    return sorted(months)


def _list_html_zip_urls(folder_url: str, html: str) -> list[str]:
    soup = BeautifulSoup(html, features="lxml")
    urls: list[str] = []
    for link in soup.find_all("a"):
        href = link.get("href")
        if not href or not str(href).endswith(".zip"):
            continue
        if str(href).startswith("http"):
            urls.append(str(href))
        else:
            urls.append(urljoin(folder_url, str(href)))
    return urls


def download_via_html(month: str, output_dir: Path) -> list[Path]:
    """
    HTML scrape fallback: open dados_abertos_cnpj index, prefer ``month``
    folder, else latest YYYY-MM, then download *.zip into output_dir.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    logger.info("HTML fallback: listing %s", HTML_INDEX_URL)

    index_resp = requests.get(HTML_INDEX_URL, timeout=120)
    index_resp.raise_for_status()
    folders = _list_html_month_folders(index_resp.text)
    if not folders:
        raise FileNotFoundError(f"No YYYY-MM folders found at {HTML_INDEX_URL}")

    target = month if month in folders else folders[-1]
    if target != month:
        logger.warning(
            "Month %s not on HTML index; using latest folder %s",
            month,
            target,
        )

    folder_url = urljoin(HTML_INDEX_URL, f"{target}/")
    folder_resp = requests.get(folder_url, timeout=120)
    folder_resp.raise_for_status()
    zip_urls = _list_html_zip_urls(folder_url, folder_resp.text)
    if not zip_urls:
        raise FileNotFoundError(f"No .zip links found at {folder_url}")

    listed_names = {Path(url).name for url in zip_urls}
    assert_expected_zips_present(listed_names, source=f"HTML listing {folder_url}")

    logger.info("HTML: downloading %s zips from %s", len(zip_urls), folder_url)
    url_to_path = [
        (url, output_dir / Path(url).name) for url in zip_urls
    ]
    paths = asyncio.run(_download_urls(url_to_path))
    assert_expected_zips_present(
        zip_names_on_disk(output_dir), source=f"HTML disk {output_dir}"
    )
    return paths
