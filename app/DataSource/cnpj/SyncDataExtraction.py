import os
from pathlib import Path
from xml.etree import ElementTree
from urllib.parse import unquote

import requests
import requests as r

TARGET_MONTH = "2026-07"
BASE_URL = "https://arquivos.receitafederal.gov.br"
ROOT_PATH = "/public.php/dav/files/YggdBLfdninEJX9/"
OUTPUT_DIR = Path("downloads")
session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"})

def download_file(url, target_path):
    s = session.get(url, stream=True)
    s.raise_for_status()
    with open(target_path, "wb") as f:
        for chunk in s.iter_content(chunk_size=8192):
            f.write(chunk)

def find_target_dir(target_month:str):
    s = session.request("PROPFIND" ,BASE_URL+ROOT_PATH, headers={"Depth": "1"})
    s.raise_for_status()
    result = s.text

    print(result)

    if not result:
        return None
    return result

def list_folders(xml: str):
    tree = ElementTree.fromstring(xml)
    url_path = None
    for element in tree.iter():
        for child in element.iter():
            if "href" in child.tag and TARGET_MONTH in child.text:
                url_path = child.text
                return url_path

    return url_path

def list_files(url):
    s = session.request("PROPFIND", url, headers={"Depth": "1"})
    s.raise_for_status()
    result = s.text

    if not result:
        return None

    tree = ElementTree.fromstring(result)
    for element in tree.iter():
        for child in element.iter():
            if "href" in child.tag and TARGET_MONTH in child.text:
                print(f"TAG: {child.tag} | CONTENT: {child.text}")

    return result

if __name__ == "__main__":
    xml = find_target_dir(TARGET_MONTH)
    PATH = list_folders(xml)
    list_files(BASE_URL+PATH)