import asyncio
import aiohttp
import aiofiles
import os
from pathlib import Path
from xml.etree import ElementTree
from urllib.parse import unquote

# =========================================================
# CONFIG
# =========================================================
TARGET_MONTH = "2026-04"
BASE_URL = "https://arquivos.receitafederal.gov.br"
ROOT_PATH = "/public.php/dav/files/YggdBLfdninEJX9/"
OUTPUT_DIR = Path("downloads")

MAX_CONCURRENT_DOWNLOADS = 4

CHUNK_SIZE = 16 * 1024 * 1024

TIMEOUT = aiohttp.ClientTimeout(
    total=None,
    connect=60,
    sock_connect=60,
    sock_read=None
)

# =========================================================
# HELPERS
# =========================================================

def build_url(href: str) -> str:
    return f"{BASE_URL}{href}"


def safe_path_from_href(href: str) -> Path:
    parts = href.split("/")

    # remove tudo antes do share
    idx = parts.index("YggdBLfdninEJX9")

    relative = parts[idx + 1:]

    relative = [unquote(x) for x in relative]

    return OUTPUT_DIR.joinpath(*relative)


def is_collection(response_el, ns):
    """
    Detecta se item é diretório DAV
    """

    collection = response_el.find(
        ".//d:collection",
        ns
    )

    return collection is not None


# =========================================================
# XML PARSER
# =========================================================

def parse_dav_xml(xml_text: str):

    root = ElementTree.fromstring(xml_text)

    ns = {
        "d": "DAV:"
    }

    items = []

    for response in root.findall("d:response", ns):

        href_el = response.find("d:href", ns)

        if href_el is None or TARGET_MONTH not in href_el.text:
            continue

        href = href_el.text

        directory = is_collection(response, ns)

        size_el = response.find(
            ".//d:getcontentlength",
            ns
        )

        content_type_el = response.find(
            ".//d:getcontenttype",
            ns
        )

        size = None

        if size_el is not None and size_el.text:
            try:
                size = int(size_el.text)
            except:
                pass

        items.append({
            "href": href,
            "url": build_url(href),
            "is_dir": directory,
            "size": size,
            "content_type": (
                content_type_el.text
                if content_type_el is not None
                else None
            )
        })

    return items


# =========================================================
# DAV LISTING
# =========================================================

async def dav_list(
    session: aiohttp.ClientSession,
    href: str
):

    url = build_url(href)

    headers = {
        "Depth": "1"
    }

    async with session.request(
        "PROPFIND",
        url,
        headers=headers
    ) as resp:

        resp.raise_for_status()

        text = await resp.text()

    return parse_dav_xml(text)


async def discover_files(
    session: aiohttp.ClientSession,
    start_href: str
):

    queue = [start_href]

    discovered_files = []

    visited = set()

    while queue:

        current = queue.pop(0)

        if current in visited:
            continue

        visited.add(current)

        print(f"[LIST] {current}")

        try:
            items = await dav_list(
                session,
                current
            )

        except Exception as e:
            print(f"[ERROR LIST] {current}: {e}")
            continue

        for item in items:

            href = item["href"]

            # ignora self
            if href.rstrip("/") == current.rstrip("/"):
                continue

            if item["is_dir"]:

                queue.append(href)

            else:

                discovered_files.append(item)

    return discovered_files


# =========================================================
# DOWNLOAD
# =========================================================

async def download_file(
    session: aiohttp.ClientSession,
    item: dict,
    semaphore: asyncio.Semaphore
):

    async with semaphore:

        url = item["url"]

        output_path = safe_path_from_href(
            item["href"]
        )

        output_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        temp_path = output_path.with_suffix(
            output_path.suffix + ".part"
        )

        print(
            f"[DOWNLOAD] {output_path.name}"
        )

        try:

            async with session.get(url) as resp:

                resp.raise_for_status()

                async with aiofiles.open(
                    temp_path,
                    "wb"
                ) as f:

                    async for chunk in resp.content.iter_chunked(
                        CHUNK_SIZE
                    ):

                        await f.write(chunk)

            os.replace(
                temp_path,
                output_path
            )

            print(
                f"[DONE] {output_path.name}"
            )

        except Exception as e:

            print(
                f"[ERROR DOWNLOAD] {output_path.name}: {e}"
            )

            try:
                if temp_path.exists():
                    temp_path.unlink()
            except:
                pass


# =========================================================
# MAIN
# =========================================================

async def main():

    connector = aiohttp.TCPConnector(
        limit=10,
        ttl_dns_cache=300,
        force_close=False
    )

    semaphore = asyncio.Semaphore(
        MAX_CONCURRENT_DOWNLOADS
    )

    async with aiohttp.ClientSession(
        timeout=TIMEOUT,
        connector=connector
    ) as session:

        print("\n=== DISCOVERING FILES ===\n")

        files = await discover_files(
            session,
            ROOT_PATH
        )

        print(
            f"\n=== FILES FOUND: {len(files)} ===\n"
        )

        total_size = sum(
            x["size"] or 0
            for x in files
        )

        print(
            f"TOTAL SIZE: "
            f"{total_size / (1024**3):.2f} GB"
        )

        for f in files[:10]:

            size_gb = (
                (f["size"] or 0)
                / (1024**3)
            )

            print(
                f"{f['href']} "
                f"({size_gb:.2f} GB)"
            )

        print("\n=== START DOWNLOADS ===\n")

        tasks = [
            download_file(
                session,
                item,
                semaphore
            )
            for item in files
        ]

        await asyncio.gather(*tasks)

    print("\n=== FINISHED ===")


# =========================================================
# ENTRYPOINT
# =========================================================

if __name__ == "__main__":

    asyncio.run(main())