"""Shared Pydantic v2 base for database row models."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, model_validator

_NON_ALNUM = re.compile(r"[^0-9A-Za-z]")


def pad_fixed_code(
    value: object,
    length: int,
    *,
    required: bool = True,
) -> str | None:
    """Strip, left-pad with zeros to ``length``, or return None if empty/optional.

    Raises ``ValueError`` when a value is present but longer than ``length``,
    or when a required code is missing/empty.
    """
    if value is None:
        if required:
            raise ValueError(f"code of length {length} is required")
        return None

    if isinstance(value, bool):
        text = str(value)
    elif isinstance(value, int):
        text = str(value)
    elif isinstance(value, float):
        text = str(int(value)) if value.is_integer() else str(value)
    elif isinstance(value, str):
        text = value
    else:
        text = str(value)

    text = text.strip()
    if text == "":
        if required:
            raise ValueError(f"code of length {length} is required")
        return None

    if len(text) > length:
        raise ValueError(
            f"code must have at most {length} characters, got {len(text)}"
        )

    padded = text.zfill(length)
    if len(padded) != length:
        raise ValueError(
            f"code must have length {length} after padding, got {len(padded)}"
        )
    return padded


def normalize_documento_id(
    value: object,
    length: int,
    *,
    required: bool = True,
) -> str | None:
    """Strip CNPJ/CPF mask, keep alphanumeric, uppercase, then pad to ``length``.

    Punctuation (``. / -`` and spaces) is removed so identifiers are stored as
    unmasked NVARCHAR strings. Digit-only values shorter than ``length`` are
    left-padded with zeros (CNPJ 14, basico 8, ordem 4, dv 2).
    """
    if value is None:
        return pad_fixed_code(None, length, required=required)

    coerced = coerce_to_str(value)
    if coerced is None:
        return pad_fixed_code(None, length, required=required)

    text = coerced if isinstance(coerced, str) else str(coerced)
    stripped = _NON_ALNUM.sub("", text).upper()
    return pad_fixed_code(stripped, length, required=required)


def coerce_to_str(value: object) -> object:
    """Coerce numbers (and other non-str scalars) to ``str``; leave None as None."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(value)
    return str(value)


def blank_code_to_none(value: object) -> object:
    """Map API sentinels (None, '', '0', 0) to None before padding optional codes."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value == 0:
        return None
    text = str(value).strip()
    if text == "" or text == "0":
        return None
    return value


class DbModel(BaseModel):
    """Base model: strip strings, empty optional → None, forbid extra keys."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )

    @model_validator(mode="before")
    @classmethod
    def empty_string_to_none_for_optional(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        result = dict(data)
        for name, field_info in cls.model_fields.items():
            if name not in result:
                continue
            val = result[name]
            if isinstance(val, str):
                stripped = val.strip()
                if stripped == "" and not field_info.is_required():
                    result[name] = None
                else:
                    result[name] = stripped
        return result

    def to_db_dict(self) -> dict[str, object]:
        """Return SQL column names only; omit None values."""
        return self.model_dump(exclude_none=True)
