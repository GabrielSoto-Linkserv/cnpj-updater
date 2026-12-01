"""IBGE localidades / CNAE extractor: API hierarchy, enrichments, and KML geocode."""

from __future__ import annotations

import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
from sqlalchemy import Engine, MetaData, Table, insert, select, text

from app.Extractors.ibge_downloads import ensure_annual_enrichment_files
from app.Models.ibge import (
    ClasseCnae,
    DivisaoCnae,
    GrupoCnae,
    LocalidadeIbge,
    MacrorregiaoIbge,
    MesorregiaoIbge,
    MicrorregiaoIbge,
    MunicipioAlteracao,
    MunicipioIbge,
    PaisIbge,
    RegiaoImediataIbge,
    RegiaoIntermediariaIbge,
    SecaoCnae,
    SubclasseAtividadeCnae,
    SubclasseCnae,
    UfIbge,
)
from app.Utils.http import RateLimitedSession, criar_sessao_com_retry_e_backoff
from app.Utils.paths import IBGE_CNAE, IBGE_LOCALIDADES, KML_ZIP_URL, ensure_dirs
from app.Utils.text import chave_collation_ci_ai, normalizar_nome

_KML_NS = {"kml": "http://www.opengis.net/kml/2.2"}
_KML_ZIP_NAME = "Localidades_Municipios_kml.zip"
_KML_SIMPLE_KEYS = (
    "CD_MUN",
    "NM_MUN",
    "CD_RGINT",
    "NM_RGINT",
    "CD_RGI",
    "NM_RGI",
    "CT_LOCALIDADE",
    "SCT_LOCALIDADE",
    "CD_LOCALIDADE",
    "NM_LOCALIDADE",
    "LAT_LOCALIDADE",
    "LONG_LOCALIDADE",
)

_PAISES_URL = (
    "https://servicodados.ibge.gov.br/api/v1/localidades/paises?view=nivelado"
)
_MUNICIPIOS_URL = (
    "https://servicodados.ibge.gov.br/api/v1/localidades/municipios"
)
_CNAE_SUBCLASSES_URL = "https://servicodados.ibge.gov.br/api/v2/cnae/subclasses"


class IbgeExtractor:
    """Yearly IBGE load: hierarchy API, CNAE, enrichments, and KML localidades."""

    def __init__(
        self,
        engine: Engine,
        *,
        localidades_dir: Path | None = None,
        cnae_dir: Path | None = None,
        session: RateLimitedSession | None = None,
        name_path: Path | None = None,
        tom_path: Path | None = None,
        tse_path: Path | None = None,
        munzona_path: Path | None = None,
        pop_path: Path | None = None,
        pib_path: Path | None = None,
        kml_zip_path: Path | None = None,
    ) -> None:
        ensure_dirs()
        self.engine = engine
        self.session = session or criar_sessao_com_retry_e_backoff()
        self.localidades_dir = Path(localidades_dir or IBGE_LOCALIDADES)
        self.cnae_dir = Path(cnae_dir or IBGE_CNAE)
        self.localidades_dir.mkdir(parents=True, exist_ok=True)
        self.cnae_dir.mkdir(parents=True, exist_ok=True)

        self._path_overrides: dict[str, Path | None] = {
            "toponymic": Path(name_path) if name_path else None,
            "tom": Path(tom_path) if tom_path else None,
            "tse": Path(tse_path) if tse_path else None,
            "munzona": Path(munzona_path) if munzona_path else None,
            "pop": Path(pop_path) if pop_path else None,
            "pib": Path(pib_path) if pib_path else None,
            "kml_zip": Path(kml_zip_path) if kml_zip_path else None,
        }
        self.metadata = MetaData(schema="dbo")
        self._tables: dict[str, Table] = {}

    # -------------------------------------------------------------------------
    # Path discovery / download
    # -------------------------------------------------------------------------

    def require_annual_files(self) -> dict[str, Path]:
        """Resolve required annual files under ``IBGE_LOCALIDADES``.

        Raises ``FileNotFoundError`` listing every missing key.
        Prefer ``ensure_annual_files()`` which downloads missing sources.
        """
        resolved: dict[str, Path | None] = {
            "toponymic": self._resolve_file(
                "toponymic",
                (
                    "*Alteracoes*.xls*",
                    "*Alterações*.xls*",
                    "*Toponim*.xls*",
                ),
            ),
            "tom": self._resolve_file(
                "tom",
                (
                    "*tom*.csv",
                    "municipios_tom_ibge.csv",
                    "municipios.csv",
                    "municipios_sorted.csv",
                ),
            ),
            "tse": self._resolve_file(
                "tse",
                ("*tse*ibge*.csv", "*tse*.csv", "municipio_tse_ibge.csv"),
            ),
            "munzona": self._resolve_file(
                "munzona",
                ("*munzona*BRASIL*.csv", "*BRASIL*.csv", "*munzona*.csv"),
            ),
            "pop": self._resolve_file(
                "pop",
                (
                    "POP*.xls*",
                    "*POP*.xls*",
                    "*Pop*.xls*",
                    "estimativa_dou_*.xls*",
                    "*estimativa_dou_*.xls*",
                    "ESTIMATIVA_DOU_*.xls*",
                ),
            ),
            "pib": self._resolve_file(
                "pib",
                ("*base de dados*.xlsx", "*PIB*.xlsx", "*Pib*.xlsx"),
            ),
            "kml_zip": self._resolve_kml_zip_path(),
        }

        missing = [key for key, path in resolved.items() if path is None]
        if missing:
            raise FileNotFoundError(
                "Arquivos anuais IBGE ausentes em "
                f"{self.localidades_dir}: {', '.join(missing)}"
            )
        return {key: path for key, path in resolved.items() if path is not None}

    def ensure_annual_files(self) -> dict[str, Path]:
        """Download missing enrichment files + KML, then resolve paths."""
        print("Garantindo arquivos anuais (download se ausentes)...")
        downloaded = ensure_annual_enrichment_files(
            self.localidades_dir, self.session
        )
        kml = self.ensure_kml_zip()
        files = self.require_annual_files()
        # Prefer freshly downloaded paths when glob order differs
        files.update(downloaded)
        files["kml_zip"] = kml
        return files

    def ensure_kml_zip(self) -> Path:
        """Download ``Localidades_Municipios_kml.zip`` if missing; fail if download fails."""
        zip_path = self._resolve_kml_zip_path(allow_missing=True)
        if zip_path.exists():
            return zip_path

        print(f"Baixando KML (~181MB) de {KML_ZIP_URL} ...")
        try:
            with self.session.get(KML_ZIP_URL, stream=True, timeout=600) as response:
                response.raise_for_status()
                with zip_path.open("wb") as fout:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            fout.write(chunk)
        except Exception as exc:
            if zip_path.exists():
                zip_path.unlink(missing_ok=True)
            raise FileNotFoundError(
                f"Falha ao baixar KML de {KML_ZIP_URL}: {exc}"
            ) from exc

        if not zip_path.exists() or zip_path.stat().st_size == 0:
            raise FileNotFoundError(
                f"Download KML incompleto: {zip_path}"
            )
        print(f"KML salvo em {zip_path}")
        return zip_path

    def _resolve_kml_zip_path(self, *, allow_missing: bool = False) -> Path | None:
        override = self._path_overrides.get("kml_zip")
        if override is not None:
            return override if override.exists() or allow_missing else None
        candidate = self.localidades_dir / _KML_ZIP_NAME
        if candidate.exists() or allow_missing:
            return candidate
        return None

    def _resolve_file(
        self,
        key: str,
        patterns: Iterable[str],
    ) -> Path | None:
        override = self._path_overrides.get(key)
        if override is not None:
            return override if override.exists() else None

        seen: set[Path] = set()
        matches: list[Path] = []
        for pattern in patterns:
            for path in sorted(self.localidades_dir.glob(pattern)):
                if path.is_file() and path not in seen:
                    seen.add(path)
                    matches.append(path)
        if not matches:
            return None
        return matches[0]

    # -------------------------------------------------------------------------
    # DB helpers
    # -------------------------------------------------------------------------

    def _table(self, name: str) -> Table:
        if name not in self._tables:
            self._tables[name] = Table(
                name, self.metadata, autoload_with=self.engine
            )
        return self._tables[name]

    def _bulk_insert(
        self,
        table_name: str,
        rows: list[dict[str, object]],
        *,
        quiet: bool = False,
    ) -> None:
        if not rows:
            return
        # executemany requires the same bind keys in every parameter group
        keys = list(dict.fromkeys(key for row in rows for key in row))
        normalized = [{key: row.get(key) for key in keys} for row in rows]
        table = self._table(table_name)
        with self.engine.begin() as conn:
            conn.execute(insert(table), normalized)
        if not quiet:
            print(f"Insert {table_name}: {len(normalized)} linha(s)")

    def _clear_cnae_tables(self) -> None:
        """Delete CNAE hierarchy so yearly / retry loads stay idempotent."""
        stmts = (
            "ALTER TABLE Divisao_cnae NOCHECK CONSTRAINT ALL",
            "ALTER TABLE Grupo_cnae NOCHECK CONSTRAINT ALL",
            "ALTER TABLE Classe_cnae NOCHECK CONSTRAINT ALL",
            "ALTER TABLE Subclasse_cnae NOCHECK CONSTRAINT ALL",
            "ALTER TABLE SubclasseAtividade_cnae NOCHECK CONSTRAINT ALL",
            "DELETE FROM SubclasseAtividade_cnae",
            "DELETE FROM Subclasse_cnae",
            "DELETE FROM Classe_cnae",
            "DELETE FROM Grupo_cnae",
            "DELETE FROM Divisao_cnae",
            "DELETE FROM Secao_cnae",
            "ALTER TABLE Divisao_cnae WITH CHECK CHECK CONSTRAINT ALL",
            "ALTER TABLE Grupo_cnae WITH CHECK CHECK CONSTRAINT ALL",
            "ALTER TABLE Classe_cnae WITH CHECK CHECK CONSTRAINT ALL",
            "ALTER TABLE Subclasse_cnae WITH CHECK CHECK CONSTRAINT ALL",
            "ALTER TABLE SubclasseAtividade_cnae WITH CHECK CHECK CONSTRAINT ALL",
        )
        with self.engine.begin() as conn:
            for sql in stmts:
                conn.execute(text(sql))
        print("CNAE hierarchy tables cleared")

    def _clear_localidade_tables(self) -> None:
        """Delete localidades hierarchy so yearly / retry loads stay idempotent."""
        stmts = (
            "ALTER TABLE macrorregioes_ibge NOCHECK CONSTRAINT ALL",
            "ALTER TABLE uf_ibge NOCHECK CONSTRAINT ALL",
            "ALTER TABLE mesorregioes_ibge NOCHECK CONSTRAINT ALL",
            "ALTER TABLE microrregioes_ibge NOCHECK CONSTRAINT ALL",
            "ALTER TABLE regioes_intermediarias_ibge NOCHECK CONSTRAINT ALL",
            "ALTER TABLE regioes_imediatas_ibge NOCHECK CONSTRAINT ALL",
            "ALTER TABLE municipios_ibge NOCHECK CONSTRAINT ALL",
            "ALTER TABLE municipios_alteracoes NOCHECK CONSTRAINT ALL",
            "ALTER TABLE localidades_ibge NOCHECK CONSTRAINT ALL",
            "DELETE FROM localidades_ibge",
            "DELETE FROM municipios_alteracoes",
            "DELETE FROM municipios_ibge",
            "DELETE FROM regioes_imediatas_ibge",
            "DELETE FROM regioes_intermediarias_ibge",
            "DELETE FROM microrregioes_ibge",
            "DELETE FROM mesorregioes_ibge",
            "DELETE FROM uf_ibge",
            "DELETE FROM macrorregioes_ibge",
            "DELETE FROM pais_ibge",
            "ALTER TABLE macrorregioes_ibge WITH CHECK CHECK CONSTRAINT ALL",
            "ALTER TABLE uf_ibge WITH CHECK CHECK CONSTRAINT ALL",
            "ALTER TABLE mesorregioes_ibge WITH CHECK CHECK CONSTRAINT ALL",
            "ALTER TABLE microrregioes_ibge WITH CHECK CHECK CONSTRAINT ALL",
            "ALTER TABLE regioes_intermediarias_ibge WITH CHECK CHECK CONSTRAINT ALL",
            "ALTER TABLE regioes_imediatas_ibge WITH CHECK CHECK CONSTRAINT ALL",
            "ALTER TABLE municipios_ibge WITH CHECK CHECK CONSTRAINT ALL",
            "ALTER TABLE municipios_alteracoes WITH CHECK CHECK CONSTRAINT ALL",
            "ALTER TABLE localidades_ibge WITH CHECK CHECK CONSTRAINT ALL",
        )
        with self.engine.begin() as conn:
            for sql in stmts:
                conn.execute(text(sql))
        print("Localidades hierarchy tables cleared")

    @staticmethod
    def _dedupe_atividades_cnae(
        rows: list[dict[str, object]],
    ) -> list[dict[str, object]]:
        """
        Drop PK collisions under SQL_Latin1_General_CP1_CI_AI.

        Prefer the description with more accents (richer NFC form) when folding.
        """
        if not rows:
            return rows
        df = pd.DataFrame(rows)
        df["descricao"] = (
            df["descricao"]
            .astype(str)
            .str.replace("\xa0", " ", regex=False)
            .str.replace(r"\s+", " ", regex=True)
            .str.strip()
        )
        df = df[df["descricao"].astype(bool)]
        df["_dedupe_key"] = df["descricao"].map(chave_collation_ci_ai)
        df["_accent_score"] = df["descricao"].map(
            lambda s: sum(1 for ch in unicodedata.normalize("NFD", s) if unicodedata.combining(ch))
        )
        before = len(df)
        df = (
            df.sort_values("_accent_score", ascending=False)
            .drop_duplicates(subset=["subclasse_id", "_dedupe_key"], keep="first")
            .drop(columns=["_dedupe_key", "_accent_score"])
        )
        dropped = before - len(df)
        if dropped:
            print(
                f"SubclasseAtividade_cnae: removed {dropped} CI_AI duplicate(s) "
                f"before insert ({before} -> {len(df)})"
            )
        return df.to_dict(orient="records")

    def _executemany(
        self,
        sql: str,
        payload: list[tuple[Any, ...]],
        *,
        quiet: bool = False,
    ) -> None:
        if not payload:
            return
        with self.engine.begin() as conn:
            dbapi = conn.connection.dbapi_connection
            cursor = dbapi.cursor()
            try:
                cursor.fast_executemany = True
                cursor.executemany(sql, payload)
            finally:
                cursor.close()
        if not quiet:
            print(f"Update executemany: {len(payload)} linha(s)")

    @staticmethod
    def _as_str(value: object) -> str:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return ""
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        text_val = str(value).strip()
        if text_val.lower() in {"nan", "none", "<na>"}:
            return ""
        return text_val

    @staticmethod
    def _pick_column(df: pd.DataFrame, *candidates: str) -> str:
        by_norm = {normalizar_nome(str(c)): c for c in df.columns}
        for candidate in candidates:
            key = normalizar_nome(candidate)
            if key in by_norm:
                return by_norm[key]
        raise KeyError(
            f"Nenhuma coluna entre {candidates!r}; disponíveis: {list(df.columns)}"
        )

    @staticmethod
    def _read_csv_flexible(path: Path) -> pd.DataFrame:
        """Read ;-separated CSV trying common Brazilian encodings."""
        last_error: Exception | None = None
        for encoding in ("cp1252", "latin1", "utf-8-sig", "utf-8"):
            try:
                return pd.read_csv(path, sep=";", dtype=str, encoding=encoding)
            except Exception as exc:  # noqa: BLE001
                last_error = exc
        raise RuntimeError(f"Falha ao ler CSV {path}: {last_error}")

    @staticmethod
    def _to_decimal(value: object) -> Decimal | None:
        text_val = IbgeExtractor._as_str(value).replace(",", ".")
        if not text_val:
            return None
        try:
            return Decimal(text_val)
        except (InvalidOperation, ValueError):
            return None

    # -------------------------------------------------------------------------
    # API: localidades hierarchy
    # -------------------------------------------------------------------------

    @staticmethod
    def _nested(payload: object, *keys: str) -> Any:
        current: Any = payload
        for key in keys:
            if not isinstance(current, dict):
                return None
            current = current.get(key)
        return current

    def populate_from_ibge(self) -> None:
        """Load pais → macro → uf → meso/micro + rgint/imediata → municipios."""
        self._clear_localidade_tables()

        res_p = self.session.request(method="get", url=_PAISES_URL)
        res_p.raise_for_status()
        paises_json: list[dict[str, Any]] = res_p.json()

        pais_rows: list[dict[str, object]] = []
        pais_ids: dict[str, str] = {}
        for item in paises_json:
            model = PaisIbge(
                codigo_ibge=item["pais-M49"],
                nome=item["pais-nome"],
            )
            row = model.to_db_dict()
            pais_rows.append(row)
            pais_ids[model.nome] = model.codigo_ibge
        self._bulk_insert("pais_ibge", pais_rows)

        codigo_brasil = pais_ids.get("Brasil")
        if codigo_brasil is None:
            raise RuntimeError("País 'Brasil' não encontrado na API IBGE")

        res_loc = self.session.request(method="get", url=_MUNICIPIOS_URL)
        res_loc.raise_for_status()
        loc_json: list[dict[str, Any]] = res_loc.json()

        macros: dict[str, MacrorregiaoIbge] = {}
        ufs: dict[str, UfIbge] = {}
        mesos: dict[str, MesorregiaoIbge] = {}
        micros: dict[str, MicrorregiaoIbge] = {}
        rgints: dict[str, RegiaoIntermediariaIbge] = {}
        imediatas: dict[str, RegiaoImediataIbge] = {}
        municipios: dict[str, MunicipioIbge] = {}

        for item in loc_json:
            micro_node = item.get("microrregiao") or {}
            meso_node = micro_node.get("mesorregiao") or {}
            uf_node = meso_node.get("UF") or {}
            regio_node = uf_node.get("regiao") or {}
            imediata_node = item.get("regiao-imediata") or {}
            rgint_node = imediata_node.get("regiao-intermediaria") or {}
            uf_from_rgint = rgint_node.get("UF") or {}

            uf_id = uf_node.get("id") or uf_from_rgint.get("id")
            uf_nome = uf_node.get("nome") or uf_from_rgint.get("nome")
            uf_sigla = uf_node.get("sigla") or uf_from_rgint.get("sigla")
            regio_id = regio_node.get("id") or self._nested(
                uf_from_rgint, "regiao", "id"
            )
            regio_nome = regio_node.get("nome") or self._nested(
                uf_from_rgint, "regiao", "nome"
            )

            if regio_id is not None and regio_nome:
                macro = MacrorregiaoIbge(
                    codigo_ibge=regio_id,
                    nome=regio_nome,
                    codigo_pais=codigo_brasil,
                )
                macros[macro.codigo_ibge] = macro

            if uf_id is not None and uf_nome and uf_sigla:
                uf = UfIbge(
                    codigo_ibge=uf_id,
                    nome=uf_nome,
                    sigla=uf_sigla,
                    codigo_macro=regio_id,
                )
                ufs[uf.codigo_ibge] = uf

            meso_id = meso_node.get("id")
            if meso_id is not None and meso_node.get("nome"):
                meso = MesorregiaoIbge(
                    codigo_ibge=meso_id,
                    nome=meso_node["nome"],
                    codigo_uf=uf_id,
                )
                mesos[meso.codigo_ibge] = meso

            micro_id = micro_node.get("id")
            if micro_id is not None and micro_node.get("nome"):
                micro = MicrorregiaoIbge(
                    codigo_ibge=micro_id,
                    nome=micro_node["nome"],
                    codigo_uf=uf_id,
                    codigo_meso=meso_id,
                )
                micros[micro.codigo_ibge] = micro

            rgint_id = rgint_node.get("id")
            if rgint_id is not None and rgint_node.get("nome"):
                rgint = RegiaoIntermediariaIbge(
                    codigo_ibge=rgint_id,
                    nome=rgint_node["nome"],
                    codigo_uf=uf_from_rgint.get("id") or uf_id,
                )
                rgints[rgint.codigo_ibge] = rgint

            imediata_id = imediata_node.get("id")
            if imediata_id is not None and imediata_node.get("nome"):
                imediata = RegiaoImediataIbge(
                    codigo_ibge=imediata_id,
                    nome=imediata_node["nome"],
                    codigo_intermediaria=rgint_id,
                )
                imediatas[imediata.codigo_ibge] = imediata

            mun = MunicipioIbge(
                codigo_ibge=item["id"],
                nome=item["nome"],
                codigo_meso=meso_id,
                codigo_micro=micro_id,
                codigo_imediata=imediata_id,
                codigo_rgint=rgint_id,
            )
            municipios[mun.codigo_ibge] = mun

        self._bulk_insert(
            "macrorregioes_ibge",
            [m.to_db_dict() for m in macros.values()],
        )
        self._bulk_insert("uf_ibge", [m.to_db_dict() for m in ufs.values()])
        self._bulk_insert(
            "mesorregioes_ibge",
            [m.to_db_dict() for m in mesos.values()],
        )
        self._bulk_insert(
            "microrregioes_ibge",
            [m.to_db_dict() for m in micros.values()],
        )
        self._bulk_insert(
            "regioes_intermediarias_ibge",
            [m.to_db_dict() for m in rgints.values()],
        )
        self._bulk_insert(
            "regioes_imediatas_ibge",
            [m.to_db_dict() for m in imediatas.values()],
        )
        self._bulk_insert(
            "municipios_ibge",
            [m.to_db_dict() for m in municipios.values()],
        )

    # -------------------------------------------------------------------------
    # API: CNAE
    # -------------------------------------------------------------------------

    def cnae_from_ibge_api(self) -> None:
        """Load CNAE hierarchy from IBGE API v2 subclasses endpoint."""
        self._clear_cnae_tables()

        response = self.session.request(method="get", url=_CNAE_SUBCLASSES_URL)
        response.raise_for_status()
        payload: list[dict[str, Any]] = response.json()

        secoes: dict[str, SecaoCnae] = {}
        divisoes: dict[str, DivisaoCnae] = {}
        grupos: dict[str, GrupoCnae] = {}
        classes: dict[str, ClasseCnae] = {}
        subclasses: dict[str, SubclasseCnae] = {}
        atividades: list[SubclasseAtividadeCnae] = []

        for item in payload:
            classe = item["classe"]
            grupo = classe["grupo"]
            divisao = grupo["divisao"]
            secao = divisao["secao"]

            secao_m = SecaoCnae(id=secao["id"], descricao=secao.get("descricao"))
            secoes[secao_m.id] = secao_m

            divisao_m = DivisaoCnae(
                id=divisao["id"],
                descricao=divisao.get("descricao"),
                secao_id=secao["id"],
            )
            divisoes[divisao_m.id] = divisao_m

            grupo_m = GrupoCnae(
                id=grupo["id"],
                descricao=grupo.get("descricao"),
                divisao_id=divisao["id"],
            )
            grupos[grupo_m.id] = grupo_m

            classe_m = ClasseCnae(
                id=classe["id"],
                descricao=classe.get("descricao"),
                grupo_id=grupo["id"],
            )
            classes[classe_m.id] = classe_m

            sub_m = SubclasseCnae(
                id=item["id"],
                descricao=item.get("descricao"),
                classe_id=classe["id"],
            )
            subclasses[sub_m.id] = sub_m

            for atividade in item.get("atividades") or []:
                descricao = atividade if isinstance(atividade, str) else str(atividade)
                if not descricao.strip():
                    continue
                atividades.append(
                    SubclasseAtividadeCnae(
                        subclasse_id=item["id"],
                        descricao=descricao,
                    )
                )

        atividade_rows = self._dedupe_atividades_cnae(
            [m.to_db_dict() for m in atividades]
        )

        self._bulk_insert("Secao_cnae", [m.to_db_dict() for m in secoes.values()])
        self._bulk_insert("Divisao_cnae", [m.to_db_dict() for m in divisoes.values()])
        self._bulk_insert("Grupo_cnae", [m.to_db_dict() for m in grupos.values()])
        self._bulk_insert("Classe_cnae", [m.to_db_dict() for m in classes.values()])
        self._bulk_insert(
            "Subclasse_cnae",
            [m.to_db_dict() for m in subclasses.values()],
        )
        self._bulk_insert("SubclasseAtividade_cnae", atividade_rows)

    # -------------------------------------------------------------------------
    # Enrichments (pandas read → executemany update)
    # -------------------------------------------------------------------------

    def load_enrichments(self, files: dict[str, Path] | None = None) -> None:
        """Load toponymic changes, TOM/TSE crosswalk, prefeitos, POP, and PIB."""
        paths = files or self.require_annual_files()
        self.extract_alt_name_ibge(paths["toponymic"])
        self.update_municipios_ibge_crosswalk(paths["tom"], paths["tse"])
        self.update_tse_data(paths["munzona"])
        self.update_pop(paths["pop"])
        self.update_pib(paths["pib"])

    def extract_alt_name_ibge(self, name_path: Path) -> None:
        """Insert / update ``municipios_alteracoes`` from toponymic XLS/XLSX."""
        df = pd.read_excel(name_path, dtype=str)
        col_uf = self._pick_column(df, "UF", "COD_UF", "CODIGO_UF")
        col_mun = self._pick_column(df, "MUN", "COD_MUN", "CODIGO_MUN", "MUNICIPIO")
        col_ant = self._pick_column(
            df, "NOME_ANTERIOR", "NOME ANTERIOR", "TOPONIMO_ANTERIOR"
        )
        col_atu = self._pick_column(df, "NOME_ATUAL", "NOME ATUAL", "TOPONIMO_ATUAL")

        df = df[[col_uf, col_mun, col_ant, col_atu]].copy()
        df.columns = ["UF", "MUN", "NOME_ANTERIOR", "NOME_ATUAL"]
        df["IBGE_ID"] = df["UF"].str.zfill(2) + df["MUN"].str.zfill(5)
        df = df.drop_duplicates(subset=["IBGE_ID"], keep="first")

        models: list[MunicipioAlteracao] = []
        for _, row in df.iterrows():
            nome_ant = self._as_str(row["NOME_ANTERIOR"])
            nome_atu = self._as_str(row["NOME_ATUAL"])
            if not nome_ant or not nome_atu:
                continue
            models.append(
                MunicipioAlteracao(
                    codigo_ibge=row["IBGE_ID"],
                    nome_anterior=nome_ant,
                    nome_atual=nome_atu,
                )
            )

        existing: set[str] = set()
        with self.engine.connect() as conn:
            result = conn.execute(
                select(self._table("municipios_alteracoes").c.codigo_ibge)
            )
            existing = {str(r[0]) for r in result}

        to_insert = [
            m.to_db_dict() for m in models if m.codigo_ibge not in existing
        ]
        to_update = [
            (m.nome_anterior, m.nome_atual, m.codigo_ibge)
            for m in models
            if m.codigo_ibge in existing
        ]

        self._bulk_insert("municipios_alteracoes", to_insert)
        self._executemany(
            """
            UPDATE dbo.municipios_alteracoes
            SET nome_anterior = ?, nome_atual = ?
            WHERE codigo_ibge = ?
            """,
            to_update,
        )

    def update_municipios_ibge_crosswalk(
        self,
        tom_path: Path,
        tse_path: Path,
    ) -> None:
        """Set ``codigo_tom`` / ``codigo_tse`` on ``municipios_ibge`` via executemany."""
        df_tom = self._read_csv_flexible(tom_path)
        tom_ibge = self._pick_column(
            df_tom,
            "CÓDIGO DO MUNICÍPIO - IBGE",
            "CODIGO DO MUNICIPIO - IBGE",
            "CODIGO_IBGE",
            "CD_IBGE",
            "IBGE",
        )
        tom_tom = self._pick_column(
            df_tom,
            "CÓDIGO DO MUNICÍPIO - TOM",
            "CODIGO DO MUNICIPIO - TOM",
            "CODIGO_TOM",
            "CD_TOM",
            "TOM",
        )
        df_tom = df_tom[[tom_ibge, tom_tom]].rename(
            columns={tom_ibge: "codigo_ibge", tom_tom: "codigo_tom"}
        )

        df_tse = self._read_csv_flexible(tse_path)
        tse_ibge = self._pick_column(
            df_tse,
            "CD_MUNICIPIO_IBGE",
            "CODIGO_IBGE",
            "CODIGO_MUNICIPIO_IBGE",
            "IBGE",
        )
        tse_tse = self._pick_column(
            df_tse,
            "CD_MUNICIPIO_TSE",
            "CODIGO_TSE",
            "CODIGO_MUNICIPIO_TSE",
            "TSE",
        )
        df_tse = df_tse[[tse_ibge, tse_tse]].rename(
            columns={tse_ibge: "codigo_ibge", tse_tse: "codigo_tse"}
        )

        df = (
            df_tom.merge(df_tse, on="codigo_ibge", how="outer")
            .dropna(subset=["codigo_ibge"])
        )
        df["codigo_ibge"] = df["codigo_ibge"].map(self._as_str).str.zfill(7)

        tom_payload: list[tuple[Any, ...]] = []
        tse_payload: list[tuple[Any, ...]] = []
        for _, row in df.iterrows():
            codigo = self._as_str(row["codigo_ibge"])
            if not codigo:
                continue
            tom = self._as_str(row.get("codigo_tom"))
            tse = self._as_str(row.get("codigo_tse"))
            if tom:
                tom_payload.append((tom.zfill(4) if tom.isdigit() else tom, codigo))
            if tse:
                tse_payload.append((tse.zfill(5) if tse.isdigit() else tse, codigo))

        self._executemany(
            """
            UPDATE dbo.municipios_ibge
            SET codigo_tom = ?
            WHERE codigo_ibge = ?
            """,
            tom_payload,
        )
        self._executemany(
            """
            UPDATE dbo.municipios_ibge
            SET codigo_tse = ?
            WHERE codigo_ibge = ?
            """,
            tse_payload,
        )

    def update_tse_data(self, munzona_path: Path) -> None:
        """Update prefeito / partido from TSE munzona CSV (latin1)."""
        df = self._read_csv_flexible(munzona_path)
        col_mun = self._pick_column(df, "CD_MUNICIPIO", "CODIGO_MUNICIPIO")
        col_cargo = self._pick_column(df, "DS_CARGO", "CARGO")
        col_urna = self._pick_column(
            df, "NM_URNA_CANDIDATO", "NOME_URNA", "NM_CANDIDATO"
        )
        col_partido = self._pick_column(df, "NM_PARTIDO", "SIGLA_PARTIDO", "PARTIDO")
        col_sit = self._pick_column(df, "DS_SIT_TOT_TURNO", "DS_SIT_TOT", "SITUACAO")

        df = df[[col_mun, col_cargo, col_urna, col_partido, col_sit]].copy()
        df.columns = [
            "CD_MUNICIPIO",
            "DS_CARGO",
            "NM_URNA_CANDIDATO",
            "NM_PARTIDO",
            "DS_SIT_TOT_TURNO",
        ]
        sit = df["DS_SIT_TOT_TURNO"].fillna("").str.upper()
        cargo = df["DS_CARGO"].fillna("").str.upper()
        df_pref = df[
            (sit != "NÃO ELEITO")
            & (sit != "NAO ELEITO")
            & (sit != "SUPLENTE")
            & (cargo == "PREFEITO")
        ].drop_duplicates(subset=["CD_MUNICIPIO"], keep="first")

        payload = [
            (
                self._as_str(row["NM_URNA_CANDIDATO"]),
                self._as_str(row["NM_PARTIDO"]),
                self._as_str(row["CD_MUNICIPIO"]).zfill(5),
            )
            for _, row in df_pref.iterrows()
            if self._as_str(row["CD_MUNICIPIO"])
        ]
        self._executemany(
            """
            UPDATE dbo.municipios_ibge
            SET prefeito = ?, partido = ?
            WHERE codigo_tse = ?
            """,
            payload,
        )

    def update_pop(self, pop_path: Path) -> None:
        """Update ``populacao`` from IBGE POP XLS/XLSX via fast_executemany."""
        # Prefer sheet with municipal estimates; fall back to positional layout.
        try:
            df_raw = pd.read_excel(pop_path, dtype=str, sheet_name=1, header=None)
        except ValueError:
            df_raw = pd.read_excel(pop_path, dtype=str, sheet_name=0, header=None)

        # Find header row containing COD / MUNIC / POP
        header_idx = 0
        for idx, row in df_raw.iterrows():
            joined = " ".join(self._as_str(v).upper() for v in row.tolist())
            if "COD" in joined and "MUNIC" in joined and "POP" in joined:
                header_idx = int(idx)
                break

        df_pop = df_raw.iloc[header_idx + 1 :].copy()
        df_pop.columns = [self._as_str(c) for c in df_raw.iloc[header_idx].tolist()]
        df_pop = df_pop.dropna(how="all")

        try:
            col_uf = self._pick_column(df_pop, "COD. UF", "COD UF", "UF", "CODIGO_UF")
            col_mun = self._pick_column(
                df_pop, "COD. MUNIC", "COD MUNIC", "MUN", "CODIGO_MUN", "COD. MUNICIPIO"
            )
            col_pop = self._pick_column(
                df_pop,
                "POPULAÇÃO ESTIMADA",
                "POPULACAO ESTIMADA",
                "POPULAÇÃO",
                "POPULACAO",
            )
            df_pop = df_pop[[col_uf, col_mun, col_pop]].copy()
        except KeyError:
            # Legacy layout: cols 1,2,4 after skipping title row
            df_pop = pd.read_excel(
                pop_path, dtype=str, skiprows=[0], usecols=[1, 2, 4], sheet_name=1
            )
        df_pop.columns = ["UF", "MUN", "POPULACAO"]
        df_pop["IBGE_ID"] = df_pop["UF"].map(self._as_str).str.zfill(2) + df_pop[
            "MUN"
        ].map(self._as_str).str.zfill(5)
        df_pop = df_pop[df_pop["IBGE_ID"].str.fullmatch(r"\d{7}", na=False)]
        df_pop["POPULACAO"] = (
            pd.to_numeric(
                df_pop["POPULACAO"].replace(r"\D", "", regex=True),
                errors="coerce",
            )
            .fillna(0)
            .astype(int)
        )
        df_pop = df_pop.drop_duplicates(subset=["IBGE_ID"], keep="first")

        payload = list(
            zip(
                df_pop["POPULACAO"].astype(int).tolist(),
                df_pop["IBGE_ID"].astype(str).tolist(),
            )
        )
        self._executemany(
            """
            UPDATE dbo.municipios_ibge
            SET populacao = ?
            WHERE codigo_ibge = ?
            """,
            payload,
        )

    def update_pib(self, pib_path: Path) -> None:
        """Update ``pib`` from PIB dos Municípios XLSX (último ano) via executemany."""
        df = pd.read_excel(pib_path, dtype=str)
        col_ano = self._pick_column(df, "Ano", "ANO", "Year")
        col_ibge = self._pick_column(
            df,
            "Código do Município",
            "Codigo do Municipio",
            "CODIGO DO MUNICIPIO",
            "IBGE_ID",
            "CD_MUN",
        )
        # PIB column title spans lines in the workbook header
        pib_candidates = [
            c
            for c in df.columns
            if "PRODUTO INTERNO BRUTO" in normalizar_nome(str(c))
            or normalizar_nome(str(c)) in {"PIB", "PIB_MUNICIPAL"}
        ]
        if not pib_candidates:
            # Legacy positional fallback (col 38)
            if df.shape[1] > 38:
                pib_col = df.columns[38]
            else:
                raise KeyError(f"Coluna de PIB não encontrada: {list(df.columns)}")
        else:
            pib_col = pib_candidates[0]

        work = df[[col_ano, col_ibge, pib_col]].copy()
        work.columns = ["ANO", "IBGE_ID", "PIB"]
        work["ANO"] = work["ANO"].map(self._as_str)
        years = [y for y in work["ANO"].unique() if y.isdigit()]
        target_year = max(years) if years else "2023"
        df_pib = work.loc[work["ANO"] == target_year].copy()
        df_pib = df_pib.drop_duplicates(subset=["IBGE_ID"], keep="first")
        df_pib["IBGE_ID"] = df_pib["IBGE_ID"].map(self._as_str).str.zfill(7)
        df_pib["PIB"] = pd.to_numeric(
            df_pib["PIB"].replace(r"[^\d,.\-]", "", regex=True).str.replace(",", ".", regex=False),
            errors="coerce",
        ).fillna(0)

        payload = [
            (float(row["PIB"]), self._as_str(row["IBGE_ID"]))
            for _, row in df_pib.iterrows()
            if self._as_str(row["IBGE_ID"])
        ]
        print(f"PIB: aplicando ano {target_year} ({len(payload)} municípios)")
        self._executemany(
            """
            UPDATE dbo.municipios_ibge
            SET pib = ?
            WHERE codigo_ibge = ?
            """,
            payload,
        )

    # -------------------------------------------------------------------------
    # KML localidades
    # -------------------------------------------------------------------------

    def _insert_localidades_ignore_dupes(
        self,
        rows: list[dict[str, object]],
    ) -> int:
        """Insert localidades; skip rows whose cd_localidade already exists."""
        if not rows:
            return 0
        payload: list[tuple[Any, ...]] = []
        for row in rows:
            payload.append(
                (
                    row.get("cd_localidade"),
                    row.get("nome"),
                    row.get("categoria"),
                    row.get("subcategoria"),
                    row.get("codigo_municipio"),
                    row.get("latitude"),
                    row.get("longitude"),
                )
            )
        sql = """
            INSERT INTO dbo.localidades_ibge
                (cd_localidade, nome, categoria, subcategoria,
                 codigo_municipio, latitude, longitude)
            SELECT v.cd, v.nome, v.cat, v.sub, v.mun, v.lat, v.lon
            FROM (SELECT ? AS cd, ? AS nome, ? AS cat, ? AS sub,
                         ? AS mun, ? AS lat, ? AS lon) AS v
            WHERE NOT EXISTS (
                SELECT 1
                FROM dbo.localidades_ibge AS x
                WHERE x.cd_localidade = v.cd
            )
            """
        with self.engine.begin() as conn:
            dbapi = conn.connection.dbapi_connection
            cursor = dbapi.cursor()
            try:
                cursor.fast_executemany = True
                cursor.executemany(sql, payload)
                # pyodbc may not expose per-row insert counts reliably
                return len(payload)
            finally:
                cursor.close()

    def load_kml_localidades(
        self,
        kml_zip: Path | None = None,
        *,
        clear: bool = False,
    ) -> None:
        """Download (if needed), unzip, and load KML placemarks into IBGE tables.

        By default resumes: skips ``cd_localidade`` already in the DB.
        Pass ``clear=True`` to wipe ``localidades_ibge`` and reload from scratch.
        """
        zip_path = kml_zip or self.ensure_kml_zip()
        kml_dir = self.localidades_dir / "kml"
        kml_dir.mkdir(parents=True, exist_ok=True)

        if not any(kml_dir.rglob("*.kml")):
            print(f"Extraindo {zip_path} -> {kml_dir}", flush=True)
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(kml_dir)

        if clear:
            with self.engine.begin() as conn:
                conn.execute(text("DELETE FROM localidades_ibge"))
            print("localidades_ibge cleared", flush=True)

        seen_rgint: set[str] = set()
        with self.engine.connect() as conn:
            existing = conn.execute(
                text("SELECT codigo_ibge FROM dbo.regioes_intermediarias_ibge")
            )
            seen_rgint = {str(r[0]) for r in existing}
            existing_count = conn.execute(
                text("SELECT COUNT(*) FROM dbo.localidades_ibge")
            ).scalar()

        kml_files = sorted(kml_dir.rglob("*.kml"))
        if not kml_files:
            raise FileNotFoundError(f"Nenhum .kml em {kml_dir}")

        print(
            f"KML: {len(kml_files)} arquivos; "
            f"{existing_count} localidades ja no banco; "
            f"{len(seen_rgint)} rgint ja no banco",
            flush=True,
        )

        for index, kml_path in enumerate(kml_files, start=1):
            rgint_rows, localidade_rows, sede_payload = self._parse_kml_file(
                kml_path, seen_rgint
            )
            if rgint_rows:
                try:
                    self._bulk_insert(
                        "regioes_intermediarias_ibge", rgint_rows, quiet=True
                    )
                except Exception as exc:
                    if "duplicate key" not in str(exc).lower() and "2627" not in str(
                        exc
                    ):
                        raise
            if localidade_rows:
                self._insert_localidades_ignore_dupes(localidade_rows)
            if sede_payload:
                self._executemany(
                    """
                    UPDATE dbo.municipios_ibge
                    SET latitude = ?,
                        longitude = ?,
                        codigo_rgint = COALESCE(codigo_rgint, ?)
                    WHERE codigo_ibge = ?
                      AND (latitude IS NULL OR longitude IS NULL)
                    """,
                    sede_payload,
                    quiet=True,
                )
            if index % 100 == 0 or index == len(kml_files):
                print(
                    f"KML processados: {index}/{len(kml_files)}",
                    flush=True,
                )

    def _parse_kml_file(
        self,
        kml_path: Path,
        seen_rgint: set[str],
    ) -> tuple[
        list[dict[str, object]],
        list[dict[str, object]],
        list[tuple[Any, ...]],
    ]:
        try:
            tree = ET.parse(kml_path)
        except ET.ParseError as exc:
            print(f"[AVISO] KML inválido {kml_path}: {exc}")
            return [], [], []

        root = tree.getroot()
        placemarks = root.findall(".//kml:Placemark", _KML_NS)
        if not placemarks:
            placemarks = root.findall(".//{http://www.opengis.net/kml/2.2}Placemark")
        if not placemarks:
            placemarks = root.findall(".//Placemark")

        rgint_rows: list[dict[str, object]] = []
        localidade_rows: list[dict[str, object]] = []
        sede_candidates: dict[str, list[tuple[int, Decimal | None, Decimal | None, str]]] = {}

        for placemark in placemarks:
            data = self._placemark_simple_data(placemark)
            cd_mun = self._as_str(data.get("CD_MUN"))
            nm_mun = self._as_str(data.get("NM_MUN"))
            cd_rgint = self._as_str(data.get("CD_RGINT"))
            nm_rgint = self._as_str(data.get("NM_RGINT"))
            ct = self._as_str(data.get("CT_LOCALIDADE"))
            sct = self._as_str(data.get("SCT_LOCALIDADE"))
            cd_loc = self._as_str(data.get("CD_LOCALIDADE"))
            nm_loc = self._as_str(data.get("NM_LOCALIDADE"))

            lat = self._to_decimal(data.get("LAT_LOCALIDADE"))
            lon = self._to_decimal(data.get("LONG_LOCALIDADE"))
            if lat is None or lon is None:
                point_lon, point_lat = self._placemark_coordinates(placemark)
                lon = lon if lon is not None else point_lon
                lat = lat if lat is not None else point_lat

            if cd_rgint and cd_rgint not in seen_rgint and nm_rgint:
                codigo_uf = cd_mun[:2] if len(cd_mun) >= 2 else None
                try:
                    rgint = RegiaoIntermediariaIbge(
                        codigo_ibge=cd_rgint,
                        nome=nm_rgint,
                        codigo_uf=codigo_uf,
                    )
                    rgint_rows.append(rgint.to_db_dict())
                    seen_rgint.add(rgint.codigo_ibge)
                except Exception as exc:
                    print(f"[AVISO] RGINT inválida {cd_rgint}: {exc}")

            if cd_loc and nm_loc and cd_mun:
                try:
                    loc = LocalidadeIbge(
                        cd_localidade=cd_loc,
                        nome=nm_loc,
                        categoria=ct or None,
                        subcategoria=sct or None,
                        codigo_municipio=cd_mun,
                        latitude=lat,
                        longitude=lon,
                    )
                    row = loc.to_db_dict()
                    for coord in ("latitude", "longitude"):
                        if coord in row and row[coord] is not None:
                            # Match DECIMAL(10,7); avoid pyodbc precision loss
                            row[coord] = float(round(float(row[coord]), 7))
                    localidade_rows.append(row)
                except Exception as exc:
                    print(f"[AVISO] Localidade inválida {cd_loc}: {exc}")

            if cd_mun and self._is_sede_candidate(ct, sct, nm_mun, nm_loc):
                rank = self._sede_rank(sct, ct)
                sede_candidates.setdefault(cd_mun, []).append(
                    (rank, lat, lon, cd_rgint or "")
                )

        if localidade_rows:
            seen_loc: set[str] = set()
            deduped: list[dict[str, object]] = []
            for row in localidade_rows:
                key = str(row["cd_localidade"])
                if key in seen_loc:
                    continue
                seen_loc.add(key)
                deduped.append(row)
            if len(deduped) < len(localidade_rows):
                print(
                    f"[AVISO] KML {kml_path.name}: "
                    f"removed {len(localidade_rows) - len(deduped)} duplicate cd_localidade"
                )
            localidade_rows = deduped

        sede_payload: list[tuple[Any, ...]] = []
        for codigo_ibge, candidates in sede_candidates.items():
            candidates.sort(key=lambda item: item[0])
            _rank, lat, lon, codigo_rgint = candidates[0]
            if lat is None or lon is None:
                continue
            sede_payload.append(
                (
                    float(lat),
                    float(lon),
                    codigo_rgint or None,
                    codigo_ibge.zfill(7),
                )
            )

        return rgint_rows, localidade_rows, sede_payload

    @staticmethod
    def _placemark_simple_data(placemark: ET.Element) -> dict[str, str]:
        out: dict[str, str] = {}
        for elem in placemark.iter():
            tag = elem.tag.rsplit("}", 1)[-1]
            if tag == "SimpleData":
                name = elem.attrib.get("name")
                if name:
                    out[name] = (elem.text or "").strip()
            elif tag == "Data":
                name = elem.attrib.get("name")
                if not name:
                    continue
                value_el = None
                for child in elem:
                    if child.tag.rsplit("}", 1)[-1] == "value":
                        value_el = child
                        break
                out[name] = ((value_el.text if value_el is not None else elem.text) or "").strip()
        # Keep only known keys when present (extras ignored).
        return {k: out[k] for k in _KML_SIMPLE_KEYS if k in out} or out

    @staticmethod
    def _placemark_coordinates(
        placemark: ET.Element,
    ) -> tuple[Decimal | None, Decimal | None]:
        for elem in placemark.iter():
            if elem.tag.rsplit("}", 1)[-1] != "coordinates":
                continue
            raw = (elem.text or "").strip()
            if not raw:
                continue
            first = raw.split()[0]
            parts = first.split(",")
            if len(parts) < 2:
                continue
            try:
                lon = Decimal(parts[0].strip())
                lat = Decimal(parts[1].strip())
                return lon, lat
            except (InvalidOperation, ValueError):
                continue
        return None, None

    @staticmethod
    def _is_sede_candidate(
        ct: str,
        sct: str,
        nm_mun: str,
        nm_loc: str,
    ) -> bool:
        ct_n = normalizar_nome(ct)
        sct_n = normalizar_nome(sct)
        mun_n = normalizar_nome(nm_mun)
        loc_n = normalizar_nome(nm_loc)
        cat_ok = (
            "SEDE" in ct_n
            or "SEDE" in sct_n
            or "CIDADE" in ct_n
            or "CIDADE" in sct_n
        )
        if not cat_ok:
            return False
        if not mun_n:
            return True
        return not loc_n or loc_n == mun_n

    @staticmethod
    def _sede_rank(sct: str, ct: str) -> int:
        sct_n = normalizar_nome(sct)
        ct_n = normalizar_nome(ct)
        if "SEDE" in sct_n:
            return 0
        if "SEDE" in ct_n:
            return 1
        if "CIDADE" in sct_n or "CIDADE" in ct_n:
            return 2
        return 3

    # -------------------------------------------------------------------------
    # Orchestration
    # -------------------------------------------------------------------------

    def first_run(self, *, skip: set[str] | None = None) -> dict[str, Path]:
        """Yearly pipeline: download files, API hierarchy, CNAE, enrichments, KML.

        ``skip`` may include ``ibge_api``, ``ibge_cnae``, ``ibge_enrich``,
        ``ibge_kml`` (or ``ibge`` to skip all of them).
        """
        skip = {s.lower() for s in (skip or set())}
        skip_all = "ibge" in skip
        files = self.ensure_annual_files()
        if not skip_all and "ibge_api" not in skip:
            self.populate_from_ibge()
        else:
            print("Skipping IBGE API hierarchy (populate_from_ibge)")
        if not skip_all and "ibge_cnae" not in skip:
            self.cnae_from_ibge_api()
        else:
            print("Skipping IBGE CNAE hierarchy (cnae_from_ibge_api)")
        if not skip_all and "ibge_enrich" not in skip:
            self.load_enrichments(files)
        else:
            print("Skipping IBGE enrichments (load_enrichments)")
        if not skip_all and "ibge_kml" not in skip:
            self.load_kml_localidades(files["kml_zip"])
        else:
            print("Skipping IBGE KML (load_kml_localidades)")
        return files


if __name__ == "__main__":
    from app.Utils.db import get_engine

    extractor = IbgeExtractor(get_engine())
    extractor.first_run()
