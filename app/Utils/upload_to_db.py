import os
import glob
import zipfile
import csv
import os
import re
from dotenv import load_dotenv

PASTA_ZIP = r"dados_abertos/receita/dados-publicos-zip"
PASTA_ORIGINAL = r"dados_abertos/receita/dados-publicos"
PASTA_CSV_FINAL = r"dados_abertos/receita/csv_bcp"
load_dotenv()
DB_USER_SIMPLE = os.getenv("DB_USER_SIMPLE", "meu_usuario")
DB_SECRET = os.getenv("DB_SECRET", "minha_senha")
DB_SERVER = os.getenv("DB_SERVER", "meu-servidor.database.windows.net")
DB_DATABASE = os.getenv("DB_DATABASE", "minha_base")

os.makedirs(PASTA_CSV_FINAL, exist_ok=True)


# -----------------------------------------------------
# 1. DESCOMPACTAÇÃO
# -----------------------------------------------------

def descompactar_zips():
    zips = glob.glob(os.path.join(PASTA_ZIP, "*.zip"))
    for arq in zips:
        print("Descompactando:", arq)
        with zipfile.ZipFile(arq, "r") as z:
            z.extractall(PASTA_ORIGINAL)


# -----------------------------------------------------
# 2. MAPEAMENTO ENTRE PADRÕES DE ARQUIVOS E SUAS TABELAS
# -----------------------------------------------------

pattern_to_table = {
    "EMPRE": "empresas",
    "SOCIO": "socios_original",
    "SIMPLES": "simples",
    "CNAE": "cnae",
    "MOTI": "motivo",
    "MUNIC": "municipio",
    "NATJU": "natureza_juridica",
    "PAIS": "pais",
    "QUALS": "qualificacao_socio",
    "ESTABELE": "estabelecimento",
}


# -----------------------------------------------------
# 3. COLUNAS POR TABELA
# -----------------------------------------------------

colunas = {
    "cnae": ["codigo", "descricao"],
    "motivo": ["codigo", "descricao"],
    "municipio": ["codigo", "descricao"],
    "natureza_juridica": ["codigo", "descricao"],
    "pais": ["codigo", "descricao"],
    "qualificacao_socio": ["codigo", "descricao"],

    "empresas": [
        "cnpj_basico", "razao_social", "natureza_juridica",
        "qualificacao_responsavel", "capital_social_str",
        "porte_empresa", "ente_federativo_responsavel"
    ],

    "estabelecimento": [
        "cnpj_basico","cnpj_ordem","cnpj_dv","matriz_filial","nome_fantasia",
        "situacao_cadastral","data_situacao_cadastral","motivo_situacao_cadastral",
        "nome_cidade_exterior","pais","data_inicio_atividades",
        "cnae_fiscal","cnae_fiscal_secundaria",
        "tipo_logradouro","logradouro","numero","complemento","bairro",
        "cep","uf","municipio","ddd1","telefone1","ddd2","telefone2",
        "ddd_fax","fax","correio_eletronico","situacao_especial",
        "data_situacao_especial"
    ],

    "socios_original": [
        "cnpj_basico","identificador_de_socio","nome_socio","cnpj_cpf_socio",
        "qualificacao_socio","data_entrada_sociedade","pais",
        "representante_legal","nome_representante",
        "qualificacao_representante_legal","faixa_etaria"
    ],

    "simples": [
        "cnpj_basico","opcao_simples","data_opcao_simples","data_exclusao_simples",
        "opcao_mei","data_opcao_mei","data_exclusao_mei"
    ],
}


# -----------------------------------------------------
# 4. PROCESSAMENTO COM STREAMING (CHUNKS)
# -----------------------------------------------------
CONTROL_CHARS = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F]")

def sanitize_field(s: str) -> str:
    if not s:
        return ""
    s = s.strip()

    # remover \n, \r, \t
    s = s.replace("\n", " ").replace("\r", " ").replace("\t", " ")

    # remover pipes (delimitador final)
    s = s.replace("|", " ")

    # remover caracteres de controle ASCII
    s = CONTROL_CHARS.sub(" ", s)

    # remover aspas duplicadas ou soltas
    s = s.replace('""', '"')

    # normalizar espaços múltiplos
    s = re.sub(r"\s{2,}", " ", s)

    return s


def convert_file_streaming(origem_path, destino_path, colunas,
                           origem_encoding="latin-1",
                           destino_encoding="utf-8",
                           sep_origem=";",
                           sep_destino="|",
                           flush_every=300_000):

    ncols = len(colunas)

    with open(origem_path, "r", encoding=origem_encoding, newline='') as fin, \
         open(destino_path, "ab") as fout:

        reader = csv.reader(fin, delimiter=sep_origem,
                            quotechar='"',
                            escapechar=None)  # Receita NÃO utiliza escape

        buffer = []
        write = fout.write

        for row in reader:

            # excesso de colunas → juntar extras no último campo real
            if len(row) > ncols:
                row = row[:ncols-1] + [sep_origem.join(row[ncols-1:])]

            # pad de colunas faltantes
            if len(row) < ncols:
                row += [''] * (ncols - len(row))

            # sanitização
            row = [sanitize_field(c) for c in row]

            # montar linha final
            line = sep_destino.join(row) + "\n"
            buffer.append(line.encode(destino_encoding))

            # flush periódico
            if len(buffer) >= flush_every:
                write(b"".join(buffer))
                buffer = []

        # flush final
        if buffer:
            write(b"".join(buffer))

# -----------------------------------------------------
# 5. GERAÇÃO AUTOMÁTICA DO .BAT DO BCP
# -----------------------------------------------------

def gerar_bcp_bat(tabelas, servidor, banco, usuario, senha):
    bat = os.path.join(PASTA_CSV_FINAL, "importar_bcp.bat")
    row_terminator = "0x0a"

    with open(bat, "w", encoding="cp1252") as f:
        for tabela in tabelas:
            arq_csv = f"{tabela}.csv"
            f.write(
                f'bcp {banco}.dbo.{tabela} in "{arq_csv}" -S {servidor} -U {usuario} -P "{senha}" '
                f'-c -C 65001 -t "|" -h "TABLOCK" -r {row_terminator} -b 250000 -e "{tabela}_err.txt" \n'
            )

    print("Arquivo .BAT gerado:", bat)


# -----------------------------------------------------
# 6. PIPELINE PRINCIPAL
# -----------------------------------------------------

def processar():
    descompactar_zips()

    # Tabelas a serem geradas
    tabelas = list(colunas.keys())

    for padrao, tabela in pattern_to_table.items():

        arquivos = glob.glob(os.path.join(PASTA_ORIGINAL, f"*.{padrao}*"))
        if not arquivos:
            continue

        destino = os.path.join(PASTA_CSV_FINAL, f"{tabela}.csv")

        # Remove arquivo existente para recriar
        if os.path.exists(destino):
            os.remove(destino)

        wrote_header = False

        print(f"\nProcessando {tabela} (padrão de arquivo: {padrao})")

        for origem in arquivos:
            print("  - Lendo:", origem)
            # wrote_header = normalizar_streaming(origem=origem,destino=destino,colunas=colunas[tabela],wrote_header=wrote_header)
            convert_file_streaming(origem, destino, colunas[tabela])

        print("  → Gerado:", destino)

    gerar_bcp_bat(
        tabelas,
        servidor=DB_SERVER,
        banco=DB_DATABASE,
        usuario=DB_USER_SIMPLE,
        senha=DB_SECRET,
    )

    print("\nProcessamento concluído.")


if __name__ == "__main__":
    processar()
