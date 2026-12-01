"""Data extractors for Receita Federal, IBGE, and UASG."""

from __future__ import annotations

__all__ = [
    "IbgeExtractor",
    "ReceitaExtractor",
    "UasgExtractor",
    "ensure_annual_enrichment_files",
]


def __getattr__(name: str):
    if name == "IbgeExtractor":
        from app.Extractors.ibge_extractor import IbgeExtractor

        return IbgeExtractor
    if name == "ReceitaExtractor":
        from app.Extractors.receita_extractor import ReceitaExtractor

        return ReceitaExtractor
    if name == "UasgExtractor":
        from app.Extractors.uasg_extractor import UasgExtractor

        return UasgExtractor
    if name == "ensure_annual_enrichment_files":
        from app.Extractors.ibge_downloads import ensure_annual_enrichment_files

        return ensure_annual_enrichment_files
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
