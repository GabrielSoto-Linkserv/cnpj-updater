"""Receita Federal CNPJ extractor: download zips and prepare load CSVs."""

from __future__ import annotations

import logging
from pathlib import Path

from app.Extractors.receita_download import (
    ReceitaDownloadError,
    assert_expected_zips_present,
    download_via_dav,
    download_via_html,
    zip_names_on_disk,
)
from app.Utils.bcp import prepare_bcp_csvs
from app.Utils.paths import RECEITA_DOWNLOADS, ensure_dirs

logger = logging.getLogger(__name__)


class ReceitaExtractor:
    """Download zips and prepare pipe-delimited CSVs for Azure SQL bulk load."""

    def __init__(self, month: str) -> None:
        if not month or len(month) != 7 or month[4] != "-":
            raise ValueError(f"month must look like 'YYYY-MM', got {month!r}")
        self.month = month
        self.zip_dir: Path = RECEITA_DOWNLOADS / month

    def download(self, *, use_dav: bool = True) -> Path:
        """
        Download CNPJ *.zip files into ``RECEITA_DOWNLOADS / month``.

        Tries WebDAV first when ``use_dav`` is True; falls back to HTML scrape
        of dados_abertos_cnpj if DAV fails or is disabled.
        """
        ensure_dirs()
        self.zip_dir.mkdir(parents=True, exist_ok=True)

        if use_dav:
            try:
                paths = download_via_dav(self.month, self.zip_dir)
                assert_expected_zips_present(
                    zip_names_on_disk(self.zip_dir),
                    source=f"DAV {self.zip_dir}",
                )
                logger.info(
                    "DAV download finished: %s files → %s",
                    len(paths),
                    self.zip_dir,
                )
                return self.zip_dir
            except ReceitaDownloadError:
                raise
            except Exception as exc:
                logger.warning(
                    "DAV download failed (%s); falling back to HTML scrape",
                    exc,
                )

        paths = download_via_html(self.month, self.zip_dir)
        assert_expected_zips_present(
            zip_names_on_disk(self.zip_dir),
            source=f"HTML {self.zip_dir}",
        )
        logger.info("HTML download finished: %s files → %s", len(paths), self.zip_dir)
        return self.zip_dir

    def prepare_csvs(self) -> list[str]:
        """Unzip + convert to load CSVs; return table names that have CSVs."""
        return prepare_bcp_csvs(self.month)
