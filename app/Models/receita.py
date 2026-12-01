"""Pydantic models for Receita Federal CNPJ tables."""

from __future__ import annotations

from decimal import Decimal
from typing import ClassVar

from pydantic import Field, field_validator

from app.Models.base import DbModel, pad_fixed_code, normalize_documento_id


class LookupCodigoDescricao(DbModel):
    """Shared ``codigo`` / ``descricao`` lookup pattern."""

    _codigo_len: ClassVar[int]
    codigo: str
    descricao: str | None = None

    @field_validator("codigo", mode="before")
    @classmethod
    def validate_codigo(cls, value: object) -> str | None:
        return pad_fixed_code(value, cls._codigo_len, required=True)


class CnaeReceita(LookupCodigoDescricao):
    """Table ``cnae``."""

    _codigo_len = 7


class Motivo(LookupCodigoDescricao):
    """Table ``motivo``."""

    _codigo_len = 2


class MunicipioReceita(LookupCodigoDescricao):
    """Table ``municipio`` (TOM code, 4 digits)."""

    _codigo_len = 4


class NaturezaJuridica(LookupCodigoDescricao):
    """Table ``natureza_juridica``."""

    _codigo_len = 4


class PaisReceita(LookupCodigoDescricao):
    """Table ``pais``."""

    _codigo_len = 3


class QualificacaoSocio(LookupCodigoDescricao):
    """Table ``qualificacao_socio``."""

    _codigo_len = 2


class PorteEmpresa(DbModel):
    """Table ``porte_empresa``."""

    codigo: str
    descricao: str

    @field_validator("codigo", mode="before")
    @classmethod
    def validate_codigo(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=True)


class MatrizFilial(DbModel):
    """Table ``matriz_filial``."""

    codigo: str
    descricao: str

    @field_validator("codigo", mode="before")
    @classmethod
    def validate_codigo(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=True)


class Empresa(DbModel):
    """Table ``empresas`` (BCP + optional post-load ``capital_social``)."""

    cnpj_basico: str
    razao_social: str | None = None
    natureza_juridica: str | None = None
    qualificacao_responsavel: str | None = None
    capital_social_str: str | None = None
    porte_empresa: str | None = None
    ente_federativo_responsavel: str | None = None
    capital_social: Decimal | None = None

    @field_validator("cnpj_basico", mode="before")
    @classmethod
    def validate_cnpj_basico(cls, value: object) -> str | None:
        return normalize_documento_id(value, 8, required=True)

    @field_validator("natureza_juridica", mode="before")
    @classmethod
    def validate_natureza(cls, value: object) -> str | None:
        return pad_fixed_code(value, 4, required=False)

    @field_validator("qualificacao_responsavel", mode="before")
    @classmethod
    def validate_qualificacao(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=False)

    @field_validator("porte_empresa", mode="before")
    @classmethod
    def validate_porte(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=False)


class Estabelecimento(DbModel):
    """Table ``estabelecimento`` (BCP columns + optional computed ``cnpj``)."""

    cnpj_basico: str
    cnpj_ordem: str | None = None
    cnpj_dv: str | None = None
    matriz_filial: str | None = None
    nome_fantasia: str | None = None
    situacao_cadastral: str | None = None
    data_situacao_cadastral: str | None = None
    motivo_situacao_cadastral: str | None = None
    nome_cidade_exterior: str | None = None
    pais: str | None = None
    data_inicio_atividades: str | None = None
    cnae_fiscal: str | None = None
    cnae_fiscal_secundaria: str | None = None
    tipo_logradouro: str | None = None
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    cep: str | None = None
    uf: str | None = None
    municipio: str | None = None
    ddd1: str | None = None
    telefone1: str | None = None
    ddd2: str | None = None
    telefone2: str | None = None
    ddd_fax: str | None = None
    fax: str | None = None
    correio_eletronico: str | None = None
    situacao_especial: str | None = None
    data_situacao_especial: str | None = None
    cnpj: str | None = Field(default=None, description="Computed 14-digit CNPJ")

    @field_validator("cnpj_basico", mode="before")
    @classmethod
    def validate_cnpj_basico(cls, value: object) -> str | None:
        return normalize_documento_id(value, 8, required=True)

    @field_validator("cnpj_ordem", mode="before")
    @classmethod
    def validate_cnpj_ordem(cls, value: object) -> str | None:
        return normalize_documento_id(value, 4, required=False)

    @field_validator("cnpj_dv", mode="before")
    @classmethod
    def validate_cnpj_dv(cls, value: object) -> str | None:
        return normalize_documento_id(value, 2, required=False)

    @field_validator("matriz_filial", mode="before")
    @classmethod
    def validate_matriz_filial(cls, value: object) -> str | None:
        return pad_fixed_code(value, 1, required=False)

    @field_validator("situacao_cadastral", mode="before")
    @classmethod
    def validate_situacao(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=False)

    @field_validator("motivo_situacao_cadastral", mode="before")
    @classmethod
    def validate_motivo(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=False)

    @field_validator("pais", mode="before")
    @classmethod
    def validate_pais(cls, value: object) -> str | None:
        return pad_fixed_code(value, 3, required=False)

    @field_validator("cnae_fiscal", mode="before")
    @classmethod
    def validate_cnae_fiscal(cls, value: object) -> str | None:
        return pad_fixed_code(value, 7, required=False)

    @field_validator("cep", mode="before")
    @classmethod
    def validate_cep(cls, value: object) -> str | None:
        return pad_fixed_code(value, 8, required=False)

    @field_validator("uf", mode="before")
    @classmethod
    def validate_uf(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=False)

    @field_validator("municipio", mode="before")
    @classmethod
    def validate_municipio(cls, value: object) -> str | None:
        return pad_fixed_code(value, 4, required=False)

    @field_validator("cnpj", mode="before")
    @classmethod
    def validate_cnpj(cls, value: object) -> str | None:
        return normalize_documento_id(value, 14, required=False)


class SocioOriginal(DbModel):
    """Table ``socios_original``."""

    cnpj_basico: str | None = None
    identificador_de_socio: str | None = None
    nome_socio: str | None = None
    cnpj_cpf_socio: str | None = None
    qualificacao_socio: str | None = None
    data_entrada_sociedade: str | None = None
    pais: str | None = None
    representante_legal: str | None = None
    nome_representante: str | None = None
    qualificacao_representante_legal: str | None = None
    faixa_etaria: str | None = None

    @field_validator("cnpj_basico", mode="before")
    @classmethod
    def validate_cnpj_basico(cls, value: object) -> str | None:
        return normalize_documento_id(value, 8, required=False)

    @field_validator("identificador_de_socio", mode="before")
    @classmethod
    def validate_identificador(cls, value: object) -> str | None:
        return pad_fixed_code(value, 1, required=False)

    @field_validator("cnpj_cpf_socio", mode="before")
    @classmethod
    def validate_cnpj_cpf_socio(cls, value: object) -> str | None:
        return normalize_documento_id(value, 14, required=False)

    @field_validator("qualificacao_socio", mode="before")
    @classmethod
    def validate_qualificacao_socio(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=False)

    @field_validator("pais", mode="before")
    @classmethod
    def validate_pais(cls, value: object) -> str | None:
        return pad_fixed_code(value, 3, required=False)

    @field_validator("representante_legal", mode="before")
    @classmethod
    def validate_representante(cls, value: object) -> str | None:
        return pad_fixed_code(value, 11, required=False)

    @field_validator("qualificacao_representante_legal", mode="before")
    @classmethod
    def validate_qual_rep(cls, value: object) -> str | None:
        return pad_fixed_code(value, 2, required=False)

    @field_validator("faixa_etaria", mode="before")
    @classmethod
    def validate_faixa(cls, value: object) -> str | None:
        return pad_fixed_code(value, 1, required=False)


class Socio(SocioOriginal):
    """Table ``socios`` (``socios_original`` + matriz ``cnpj``)."""

    cnpj: str | None = None

    @field_validator("cnpj", mode="before")
    @classmethod
    def validate_cnpj(cls, value: object) -> str | None:
        return normalize_documento_id(value, 14, required=False)


class Simples(DbModel):
    """Table ``simples``."""

    cnpj_basico: str
    opcao_simples: str | None = None
    data_opcao_simples: str | None = None
    data_exclusao_simples: str | None = None
    opcao_mei: str | None = None
    data_opcao_mei: str | None = None
    data_exclusao_mei: str | None = None

    @field_validator("cnpj_basico", mode="before")
    @classmethod
    def validate_cnpj_basico(cls, value: object) -> str | None:
        return normalize_documento_id(value, 8, required=True)

    @field_validator("opcao_simples", "opcao_mei", mode="before")
    @classmethod
    def validate_opcao(cls, value: object) -> str | None:
        return pad_fixed_code(value, 1, required=False)


class EstabelecimentoCnae(DbModel):
    """Table ``estabelecimento_cnae`` (post-load explosion of CNAEs)."""

    cnpj: str
    codigo_cnae: str
    is_primario: bool

    @field_validator("cnpj", mode="before")
    @classmethod
    def validate_cnpj(cls, value: object) -> str | None:
        return normalize_documento_id(value, 14, required=True)

    @field_validator("codigo_cnae", mode="before")
    @classmethod
    def validate_codigo_cnae(cls, value: object) -> str | None:
        return pad_fixed_code(value, 7, required=True)
