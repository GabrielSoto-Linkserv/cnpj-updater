"""Bounded-memory transformations performed before uploading Receita CSVs."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
import re


def normalize_capital(value: str) -> str:
    """Serialize DECIMAL(18,2); invalid/overflow values become bulk NULL (empty).

    Like the previous TRY_CAST(REPLACE(...)), empty text becomes NULL.
    Reject exponent notation and non-finite values, which Decimal alone accepts.
    """
    value = value.strip().replace(",", ".")
    if not value:
        return ""
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", value):
        return ""
    try:
        with localcontext() as context:
            context.prec = max(30, len(value) + 2)
            amount = Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if abs(amount) >= Decimal("10000000000000000"):
            return ""
        return format(amount, ".2f")
    except InvalidOperation:
        return ""


def establishment_cnaes(row: list[str]) -> list[tuple[str, str, int]]:
    """Expand already-sanitized establishment fields, deduplicating one CNPJ.

    CNAEs are seven ASCII digits, so equality agrees with the SQL collation.
    Duplicate establishment rows remain an error at the final CNPJ primary key.
    """
    cnpj = "".join(row[:3])
    primary = row[11].strip()
    codes = [(primary, 1), *((code.strip(), 0) for code in row[12].split(","))]
    seen: set[str] = set()
    result: list[tuple[str, str, int]] = []
    for code, is_primary in codes:
        if not code or code in seen:
            continue
        if not re.fullmatch(r"[0-9]{7}", code):
            raise ValueError(f"CNAE inválido para CNPJ {cnpj}: {code!r}")
        seen.add(code)
        result.append((cnpj, code, is_primary))
    return result
