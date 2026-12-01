"""Download, merge, and load Compras.gov UASG data into SQL Server."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv
from pydantic import ValidationError
from sqlalchemy import MetaData, Table, create_engine, insert
from sqlalchemy.engine import Engine

from app.Models.uasg import Uasg
from app.Utils.http import criar_sessao_com_retry_e_backoff
from app.Utils.paths import UASG_DIR, ensure_dirs

logger = logging.getLogger(__name__)

API_URL = (
    "https://dadosabertos.compras.gov.br/modulo-uasg/1_consultarUasg"
)
INSERT_CHUNK_SIZE = 2000
MERGED_FILENAME = "total_uasg.json"


class UasgExtractor:
    """Paginate UASG API → JSON pages → merged file → validated DB insert."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.session = criar_sessao_com_retry_e_backoff()
        ensure_dirs()
        UASG_DIR.mkdir(parents=True, exist_ok=True)

    def _page_files(self) -> list[Path]:
        """Prefer ``UASG_DIR`` pages; fall back to legacy ``UASG_DIR/uasg``."""
        pages = sorted(UASG_DIR.glob("uasg_data_*.json"))
        if pages:
            return pages
        legacy = UASG_DIR / "uasg"
        if legacy.is_dir():
            return sorted(legacy.glob("uasg_data_*.json"))
        return []

    def _save_page(self, payload: dict[str, Any], page: int) -> Path:
        path = UASG_DIR / f"uasg_data_{page}.json"
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path

    def download(self) -> None:
        """Paginate the UASG API and write one JSON file per page."""
        page = 1
        response = self.session.get(
            API_URL,
            params={"pagina": page, "statusUasg": "true"},
            timeout=120,
        )
        response.raise_for_status()
        payload: dict[str, Any] = response.json()
        self._save_page(payload, page)

        total_pages = int(payload.get("totalPaginas") or 1)
        logger.info("UASG download: %s page(s)", total_pages)

        for page in range(2, total_pages + 1):
            response = self.session.get(
                API_URL,
                params={"pagina": page, "statusUasg": "true"},
                timeout=120,
            )
            response.raise_for_status()
            payload = response.json()
            self._save_page(payload, page)
            if page % 10 == 0 or page == total_pages:
                logger.info("UASG download progress: %s/%s", page, total_pages)

    def merge(self) -> Path:
        """Merge page ``resultado`` lists into ``total_uasg.json`` under UASG_DIR."""
        pages = self._page_files()
        if not pages:
            raise FileNotFoundError(
                f"No uasg_data_*.json found under {UASG_DIR} "
                f"or {UASG_DIR / 'uasg'}"
            )

        records: list[dict[str, Any]] = []
        for path in pages:
            with path.open(encoding="utf-8") as handle:
                data = json.load(handle)
            if isinstance(data, dict) and isinstance(data.get("resultado"), list):
                records.extend(data["resultado"])
            elif isinstance(data, list):
                records.extend(data)
            else:
                logger.warning("Skipping unexpected JSON shape in %s", path)

        merged_path = UASG_DIR / MERGED_FILENAME
        merged_path.write_text(
            json.dumps(records, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info("UASG merge: %s records → %s", len(records), merged_path)
        return merged_path

    def load(self) -> int:
        """Validate merged JSON with ``Uasg`` and bulk-insert in chunks."""
        merged_path = UASG_DIR / MERGED_FILENAME
        if not merged_path.is_file():
            raise FileNotFoundError(f"Merged file not found: {merged_path}")

        with merged_path.open(encoding="utf-8") as handle:
            raw_records: list[Any] = json.load(handle)

        if not isinstance(raw_records, list):
            raise ValueError(
                f"Expected a JSON list in {merged_path}, "
                f"got {type(raw_records).__name__}"
            )

        rows: list[dict[str, object]] = []
        skipped_invalid = 0

        for item in raw_records:
            if not isinstance(item, dict):
                skipped_invalid += 1
                continue
            try:
                model = Uasg.model_validate(item)
            except ValidationError:
                skipped_invalid += 1
                logger.debug("UASG invalid row codigoUasg=%r", item.get("codigoUasg"))
                continue
            # Keep nulls so SQL gets NULL (and keys stay homogeneous for executemany)
            rows.append(model.model_dump())

        if skipped_invalid:
            logger.warning(
                "UASG load: skipped %s invalid row(s)",
                skipped_invalid,
            )

        if not rows:
            logger.warning("UASG load: no valid rows to insert")
            return 0

        keys = list(dict.fromkeys(key for row in rows for key in row))
        normalized = [{key: row.get(key) for key in keys} for row in rows]

        metadata = MetaData(schema="dbo")
        table = Table("uasg", metadata, autoload_with=self.engine)
        inserted = 0

        with self.engine.begin() as conn:
            # Replace snapshot for this load
            conn.execute(table.delete())
            for start in range(0, len(normalized), INSERT_CHUNK_SIZE):
                chunk = normalized[start : start + INSERT_CHUNK_SIZE]
                conn.execute(insert(table), chunk)
                inserted += len(chunk)

        logger.info("UASG load: inserted %s row(s)", inserted)
        return inserted

    def run(self) -> int:
        """Download, merge, and load. Raises on API failure (abort cutover)."""
        try:
            self.download()
        except requests.RequestException:
            logger.exception("UASG API download failed")
            raise
        self.merge()
        return self.load()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    load_dotenv()

    db_user = os.getenv("DB_USER", "meu_usuario")
    db_secret = os.getenv("DB_SECRET", "minha_senha")
    db_server = os.getenv("DB_SERVER", "meu-servidor.database.windows.net")
    db_database = os.getenv("DB_DATABASE", "minha_base")
    driver = "ODBC Driver 18 for SQL Server"

    _engine = create_engine(
        f"mssql+pyodbc://{db_user}:{db_secret}@{db_server}/{db_database}"
        f"?driver={driver}",
        fast_executemany=True,
    )
    extractor = UasgExtractor(_engine)
    count = extractor.run()
    print(f"Inserted {count} UASG row(s)")
