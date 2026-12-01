"""Text sanitize / normalize helpers for Receita and IBGE pipelines."""

from __future__ import annotations

import re
import unicodedata

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F]")
_MULTI_SPACE = re.compile(r"\s{2,}")


def sanitize_field(s: str) -> str:
    """Strip control chars, pipes, newlines; collapse whitespace for BCP CSV."""
    if not s:
        return ""
    s = s.strip()
    s = s.replace("\n", " ").replace("\r", " ").replace("\t", " ")
    s = s.replace("|", " ")
    s = _CONTROL_CHARS.sub(" ", s)
    s = s.replace('""', '"')
    s = _MULTI_SPACE.sub(" ", s)
    return s


def normalizar_nome(s: str) -> str:
    """NFKD strip accents, uppercase, collapse spaces (IBGE name matching)."""
    if not s:
        return ""
    decomposed = unicodedata.normalize("NFKD", s)
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    upper = without_accents.upper()
    return _MULTI_SPACE.sub(" ", upper.strip())


def chave_collation_ci_ai(s: str) -> str:
    """
    Approximate SQL_Latin1_General_CP1_CI_AI equality for dedupe keys.

    Used before inserts into columns under that collation (e.g. CNAE atividades),
    where accent variants like BUTILICO / BUTÍLICO collide on a PRIMARY KEY.
    """
    if not s:
        return ""
    text = s.replace("\xa0", " ").replace("\u2007", " ").replace("\u202f", " ")
    text = _MULTI_SPACE.sub(" ", text.strip())
    decomposed = unicodedata.normalize("NFKD", text)
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return without_accents.casefold()
