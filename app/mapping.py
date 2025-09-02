import json
import time
from app.storage import download_text, upload_text
from app.config import Config

def load_mapping():
    txt = download_text(Config.AZURE_STORAGE_CONTAINER_NAME, Config.ID_MAPPING_BLOB)
    if not txt:
        return {}
    try:
        return json.loads(txt)
    except Exception:
        return {}

def save_mapping(mapping):
    upload_text(Config.AZURE_STORAGE_CONTAINER_NAME, Config.ID_MAPPING_BLOB, json.dumps(mapping, indent=2))

def load_delta_link():
    txt = download_text(Config.AZURE_STORAGE_CONTAINER_NAME, Config.DELTA_TOKEN_BLOB)
    if not txt:
        return None
    try:
        j = json.loads(txt)
        return j.get("deltaLink")
    except Exception:
        return txt.strip()

def save_delta_link(link):
    payload = {"folder": Config.FOLDER_PATH, "timestamp": int(time.time()), "deltaLink": link}
    upload_text(Config.AZURE_STORAGE_CONTAINER_NAME, Config.DELTA_TOKEN_BLOB, json.dumps(payload))