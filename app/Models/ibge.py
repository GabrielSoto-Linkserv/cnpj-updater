"""Pydantic models for IBGE localidades, KML points, and CNAE hierarchy."""

from __future__ import annotations

from decimal import Decimal

from pydantic import field_validator

from app.Models.base import DbModel, pad_fixed_code


class PaisIbge(DbModel):
    """Table ``pais_ibge``."""

    codigo_ibge: str
    nome: str

    @field_validator("codigo_ibge", mode="before")
    @classmethod
    def validate_codigo(cls, value: object) -> str | None:
        return pad_fixed_code(value, 3, required=True)


class MacrorregiaoIbge(DbModel):
    """Table ``macrorregioes_ibge``."""

    codigo_ibge: str
    nome: str
    codigo_pais: str | None = None

    @field_validator("codigo_ibge", mode="before")
    @classmethod
    def validate_codigo(cls, value: object) -> str | None:
        return pad_fixed_code(value, 1, required=True)

    @field_validator("codigo_pais", mode="before")
    @classmethod
    def validate_codigo_pais(cls, value: object) -> str | None:
        return pad_fixed_code(value, 3, required=False)


class UfIbge(DbModel):
    """Table ``uf_ibge``."""

    codigo_ibge: str
    nome: str
    sigla: str
    codigo_macro: str | None = None

    @field_validator("codigo_ibge", mode="before")
    @classmethod
    def validate_codigo(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=True)

    @field_validator("sigla", mode="before")
    @classmethod
    def validate_sigla(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=True)

    @field_validator("codigo_macro", mode="before")
    @classmethod
    def validate_macro(cls, value: object) -> str | None:
        return pad_fixed_code(value, 1, required=False)


class RegiaoIntermediariaIbge(DbModel):
    """Table ``regioes_intermediarias_ibge``."""

    codigo_ibge: str
    nome: str
    codigo_uf: str | None = None

    @field_validator("codigo_ibge", mode="before")
    @classmethod
    def validate_codigo(cls, value: object) -> str | None:
        return pad_fixed_code(value, 4, required=True)

    @field_validator("codigo_uf", mode="before")
    @classmethod
    def validate_uf(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=False)


class MesorregiaoIbge(DbModel):
    """Table ``mesorregioes_ibge`` (legado, código 4)."""

    codigo_ibge: str
    nome: str
    codigo_uf: str | None = None

    @field_validator("codigo_ibge", mode="before")
    @classmethod
    def validate_codigo(cls, value: object) -> str | None:
        return pad_fixed_code(value, 4, required=True)

    @field_validator("codigo_uf", mode="before")
    @classmethod
    def validate_uf(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=False)


class MicrorregiaoIbge(DbModel):
    """Table ``microrregioes_ibge`` (legado, código 5)."""

    codigo_ibge: str
    nome: str
    codigo_uf: str | None = None
    codigo_meso: str | None = None

    @field_validator("codigo_ibge", mode="before")
    @classmethod
    def validate_codigo(cls, value: object) -> str | None:
        return pad_fixed_code(value, 5, required=True)

    @field_validator("codigo_uf", mode="before")
    @classmethod
    def validate_uf(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=False)

    @field_validator("codigo_meso", mode="before")
    @classmethod
    def validate_meso(cls, value: object) -> str | None:
        return pad_fixed_code(value, 4, required=False)


class RegiaoImediataIbge(DbModel):
    """Table ``regioes_imediatas_ibge`` (vigente, código 6)."""

    codigo_ibge: str
    nome: str
    codigo_intermediaria: str | None = None

    @field_validator("codigo_ibge", mode="before")
    @classmethod
    def validate_codigo(cls, value: object) -> str | None:
        return pad_fixed_code(value, 6, required=True)

    @field_validator("codigo_intermediaria", mode="before")
    @classmethod
    def validate_intermediaria(cls, value: object) -> str | None:
        return pad_fixed_code(value, 4, required=False)


class MunicipioIbge(DbModel):
    """Table ``municipios_ibge``."""

    codigo_ibge: str
    nome: str
    codigo_tom: str | None = None
    codigo_tse: str | None = None
    codigo_meso: str | None = None
    codigo_micro: str | None = None
    codigo_imediata: str | None = None
    codigo_rgint: str | None = None
    prefeito: str | None = None
    partido: str | None = None
    populacao: int | None = None
    pib: Decimal | None = None
    latitude: Decimal | None = None
    longitude: Decimal | None = None

    @field_validator("codigo_ibge", mode="before")
    @classmethod
    def validate_codigo(cls, value: object) -> str | None:
        return pad_fixed_code(value, 7, required=True)

    @field_validator("codigo_meso", mode="before")
    @classmethod
    def validate_meso(cls, value: object) -> str | None:
        return pad_fixed_code(value, 4, required=False)

    @field_validator("codigo_micro", mode="before")
    @classmethod
    def validate_micro(cls, value: object) -> str | None:
        return pad_fixed_code(value, 5, required=False)

    @field_validator("codigo_imediata", mode="before")
    @classmethod
    def validate_imediata(cls, value: object) -> str | None:
        return pad_fixed_code(value, 6, required=False)

    @field_validator("codigo_rgint", mode="before")
    @classmethod
    def validate_rgint(cls, value: object) -> str | None:
        return pad_fixed_code(value, 4, required=False)


class MunicipioAlteracao(DbModel):
    """Table ``municipios_alteracoes``."""

    codigo_ibge: str
    nome_anterior: str
    nome_atual: str

    @field_validator("codigo_ibge", mode="before")
    @classmethod
    def validate_codigo(cls, value: object) -> str | None:
        return pad_fixed_code(value, 7, required=True)


class LocalidadeIbge(DbModel):
    """Table ``localidades_ibge`` (KML placemarks)."""

    cd_localidade: str
    nome: str
    categoria: str | None = None
    subcategoria: str | None = None
    codigo_municipio: str
    latitude: Decimal | None = None
    longitude: Decimal | None = None

    @field_validator("codigo_municipio", mode="before")
    @classmethod
    def validate_municipio(cls, value: object) -> str | None:
        return pad_fixed_code(value, 7, required=True)


class SecaoCnae(DbModel):
    """Table ``Secao_cnae``."""

    id: str
    descricao: str | None = None

    @field_validator("id", mode="before")
    @classmethod
    def validate_id(cls, value: object) -> str | None:
        return pad_fixed_code(value, 1, required=True)


class DivisaoCnae(DbModel):
    """Table ``Divisao_cnae``."""

    id: str
    descricao: str | None = None
    secao_id: str

    @field_validator("id", mode="before")
    @classmethod
    def validate_id(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=True)

    @field_validator("secao_id", mode="before")
    @classmethod
    def validate_secao(cls, value: object) -> str | None:
        return pad_fixed_code(value, 1, required=True)


class GrupoCnae(DbModel):
    """Table ``Grupo_cnae``."""

    id: str
    descricao: str | None = None
    divisao_id: str

    @field_validator("id", mode="before")
    @classmethod
    def validate_id(cls, value: object) -> str | None:
        return pad_fixed_code(value, 3, required=True)

    @field_validator("divisao_id", mode="before")
    @classmethod
    def validate_divisao(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=True)


class ClasseCnae(DbModel):
    """Table ``Classe_cnae``."""

    id: str
    descricao: str | None = None
    grupo_id: str

    @field_validator("id", mode="before")
    @classmethod
    def validate_id(cls, value: object) -> str | None:
        return pad_fixed_code(value, 5, required=True)

    @field_validator("grupo_id", mode="before")
    @classmethod
    def validate_grupo(cls, value: object) -> str | None:
        return pad_fixed_code(value, 3, required=True)


class SubclasseCnae(DbModel):
    """Table ``Subclasse_cnae``."""

    id: str
    descricao: str | None = None
    classe_id: str

    @field_validator("id", mode="before")
    @classmethod
    def validate_id(cls, value: object) -> str | None:
        return pad_fixed_code(value, 7, required=True)

    @field_validator("classe_id", mode="before")
    @classmethod
    def validate_classe(cls, value: object) -> str | None:
        return pad_fixed_code(value, 5, required=True)


class SubclasseAtividadeCnae(DbModel):
    """Table ``SubclasseAtividade_cnae``."""

    subclasse_id: str
    descricao: str

    @field_validator("subclasse_id", mode="before")
    @classmethod
    def validate_subclasse(cls, value: object) -> str | None:
        return pad_fixed_code(value, 7, required=True)
