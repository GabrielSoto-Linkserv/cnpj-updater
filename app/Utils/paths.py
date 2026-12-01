"""DataSource and SQL path constants for CnpjDatabase."""

from __future__ import annotations

from pathlib import Path

ROOT: Path = Path(__file__).resolve().parents[1]
DATASOURCE: Path = ROOT / "DataSource"

RECEITA_DOWNLOADS: Path = DATASOURCE / "receita" / "downloads"
RECEITA_EXTRACTED: Path = DATASOURCE / "receita" / "extracted"
RECEITA_BCP: Path = DATASOURCE / "receita" / "csv_bcp"
RECEITA_SEED: Path = DATASOURCE / "receita" / "seed"

LEGACY_CNPJ_DOWNLOADS: Path = DATASOURCE / "cnpj" / "downloads"

IBGE_LOCALIDADES: Path = DATASOURCE / "ibge" / "localidades"
IBGE_CNAE: Path = DATASOURCE / "ibge" / "cnae"
UASG_DIR: Path = DATASOURCE / "uasg"

SQL_DIR: Path = ROOT / "sql"

KML_ZIP_URL: str = (
    "https://geoftp.ibge.gov.br/organizacao_do_territorio/"
    "estrutura_territorial/localidades/Localidades_do_Brasil/"
    "2022/Localidades_Municipios_kml.zip"
)

# Annual enrichment sources (direct files / FTP indexes / CKAN CDN)
TOPONIMICAS_INDEX_URL: str = (
    "https://geoftp.ibge.gov.br/organizacao_do_territorio/"
    "estrutura_territorial/alteracoes_toponimicas_municipais/"
)
POPULACAO_INDEX_URL: str = "https://ftp.ibge.gov.br/Estimativas_de_Populacao/"
PIB_BASE_URL: str = (
    "https://ftp.ibge.gov.br/Pib_Municipios/2022_2023/base/"
    "base_de_dados_2010_2023_xlsx.zip"
)
TOM_MUNICIPIOS_URL: str = "https://www.gov.br/receitafederal/dados/municipios.csv"
TSE_IBGE_ZIP_URL: str = (
    "https://cdn.tse.jus.br/estatistica/sead/odsele/"
    "municipio_tse_ibge/municipio_tse_ibge.zip"
)
TSE_MUNZONA_2024_ZIP_URL: str = (
    "https://cdn.tse.jus.br/estatistica/sead/odsele/"
    "votacao_candidato_munzona/votacao_candidato_munzona_2024.zip"
)

# Portal pages (documentation / human discovery — not used for binary download)
TOPONIMICAS_PORTAL_URL: str = (
    "https://www.ibge.gov.br/geociencias/organizacao-do-territorio/"
    "estrutura-territorial/27336-alteracoes-toponimicas-municipais.html"
)
POPULACAO_PORTAL_URL: str = (
    "https://www.ibge.gov.br/estatisticas/sociais/populacao/"
    "9103-estimativas-de-populacao.html"
)
PIB_PORTAL_URL: str = (
    "https://www.ibge.gov.br/estatisticas/economicas/contas-nacionais/"
    "9088-produto-interno-bruto-dos-municipios.html"
)
TSE_IBGE_PORTAL_URL: str = (
    "https://dadosabertos.tse.jus.br/pt_BR/dataset/"
    "codigos-oficiais-de-uf-e-municipios-segundo-o-tse-e-o-ibge"
)
TSE_MUNZONA_PORTAL_URL: str = (
    "https://dadosabertos.tse.jus.br/dataset/resultados-2024/"
    "resource/c5e1bff9-98f1-4d3b-b944-37cd22c84112"
)


def ensure_dirs() -> None:
    """Create base DataSource / SQL directories if missing."""
    for path in (
        DATASOURCE,
        RECEITA_DOWNLOADS,
        RECEITA_EXTRACTED,
        RECEITA_BCP,
        RECEITA_SEED,
        LEGACY_CNPJ_DOWNLOADS,
        IBGE_LOCALIDADES,
        IBGE_CNAE,
        UASG_DIR,
        SQL_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)


def receita_zip_dir(month: str) -> Path:
    """Prefer receita/downloads/{month} when it has zips; else legacy cnpj/downloads."""
    preferred = RECEITA_DOWNLOADS / month
    if any(preferred.glob("*.zip")):
        return preferred
    return LEGACY_CNPJ_DOWNLOADS / month


def receita_extracted_dir(month: str) -> Path:
    return RECEITA_EXTRACTED / month


def receita_bcp_dir(month: str) -> Path:
    return RECEITA_BCP / month
