"""Pydantic models for Compras.gov UASG payloads."""

from __future__ import annotations

from pydantic import ConfigDict, field_validator

from app.Models.base import (
    DbModel,
    blank_code_to_none,
    coerce_to_str,
    normalize_documento_id,
    pad_fixed_code,
)


class Uasg(DbModel):
    """Table ``uasg`` — maps Compras.gov consultarUasg resultado rows.

    API sentinels ``0``, ``\"\"`` and ``null`` become SQL NULL for optional
    codes/CNPJs/names. Extra unknown keys are ignored.
    """

    model_config = ConfigDict(
        extra="ignore",
        str_strip_whitespace=True,
        validate_assignment=True,
    )

    codigoUasg: str
    nomeUasg: str | None = None
    usoSisg: bool | None = None
    adesaoSiasg: bool | None = None
    siglaUf: str | None = None
    codigoMunicipio: str | None = None
    codigoMunicipioIbge: str | None = None
    nomeMunicipioIbge: str | None = None
    codigoUnidadePolo: str | None = None
    nomeUnidadePolo: str | None = None
    codigoUnidadeEspelho: str | None = None
    nomeUnidadeEspelho: str | None = None
    uasgCadastradora: bool | None = None
    cnpjCpfUasg: str | None = None
    codigoOrgao: str | None = None
    cnpjCpfOrgao: str | None = None
    cnpjCpfOrgaoVinculado: str | None = None
    cnpjCpfOrgaoSuperior: str | None = None
    codigoSiorg: str | None = None
    statusUasg: bool | None = None
    dataImplantacaoSidec: str | None = None
    dataHoraMovimento: str | None = None

    @field_validator(
        "codigoUasg",
        "nomeUasg",
        "siglaUf",
        "codigoMunicipio",
        "codigoMunicipioIbge",
        "nomeMunicipioIbge",
        "codigoUnidadePolo",
        "nomeUnidadePolo",
        "codigoUnidadeEspelho",
        "nomeUnidadeEspelho",
        "cnpjCpfUasg",
        "codigoOrgao",
        "cnpjCpfOrgao",
        "cnpjCpfOrgaoVinculado",
        "cnpjCpfOrgaoSuperior",
        "codigoSiorg",
        "dataImplantacaoSidec",
        "dataHoraMovimento",
        mode="before",
    )
    @classmethod
    def numbers_to_str(cls, value: object) -> object:
        return coerce_to_str(value)

    @field_validator(
        "nomeUasg",
        "siglaUf",
        "codigoMunicipio",
        "codigoMunicipioIbge",
        "nomeMunicipioIbge",
        "codigoUnidadePolo",
        "nomeUnidadePolo",
        "codigoUnidadeEspelho",
        "nomeUnidadeEspelho",
        "cnpjCpfUasg",
        "codigoOrgao",
        "cnpjCpfOrgao",
        "cnpjCpfOrgaoVinculado",
        "cnpjCpfOrgaoSuperior",
        "codigoSiorg",
        "dataImplantacaoSidec",
        "dataHoraMovimento",
        mode="before",
    )
    @classmethod
    def optional_blank_to_none(cls, value: object) -> object:
        return blank_code_to_none(value)

    @field_validator("codigoUasg", mode="after")
    @classmethod
    def validate_codigo_uasg(cls, value: str) -> str:
        padded = pad_fixed_code(value, 6, required=True)
        if padded is None:
            raise ValueError("codigoUasg is required")
        return padded

    @field_validator("siglaUf", mode="after")
    @classmethod
    def validate_sigla_uf(cls, value: str | None) -> str | None:
        return pad_fixed_code(value, 2, required=False)

    @field_validator("codigoMunicipio", mode="after")
    @classmethod
    def validate_codigo_municipio(cls, value: str | None) -> str | None:
        return pad_fixed_code(value, 5, required=False)

    @field_validator("codigoMunicipioIbge", mode="after")
    @classmethod
    def validate_municipio_ibge(cls, value: str | None) -> str | None:
        return pad_fixed_code(value, 7, required=False)

    @field_validator("codigoUnidadePolo", "codigoUnidadeEspelho", mode="after")
    @classmethod
    def validate_unidade_codes(cls, value: str | None) -> str | None:
        return pad_fixed_code(value, 6, required=False)

    @field_validator("codigoOrgao", mode="after")
    @classmethod
    def validate_codigo_orgao(cls, value: str | None) -> str | None:
        return pad_fixed_code(value, 5, required=False)

    @field_validator(
        "cnpjCpfUasg",
        "cnpjCpfOrgao",
        "cnpjCpfOrgaoVinculado",
        "cnpjCpfOrgaoSuperior",
        mode="after",
    )
    @classmethod
    def validate_cnpj_optional(cls, value: str | None) -> str | None:
        return normalize_documento_id(value, 14, required=False)

    @field_validator("codigoSiorg", mode="after")
    @classmethod
    def validate_codigo_siorg(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip()
        if not text:
            return None
        if len(text) > 8:
            raise ValueError(f"codigoSiorg max length 8, got {len(text)}")
        return text
