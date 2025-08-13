import json
import time
from app.storage import download_text, upload_text
from app.config import ID_MAPPING_BLOB, DELTA_TOKEN_BLOB, FOLDER_PATH

def load_mapping():
    txt = download_text(ID_MAPPING_BLOB)
    if not txt:
        return {}
    try:
        return json.loads(txt)
    except Exception:
        return {}

def save_mapping(mapping):
    upload_text(ID_MAPPING_BLOB, json.dumps(mapping, indent=2))

def load_delta_link():
    txt = download_text(DELTA_TOKEN_BLOB)
    if not txt:
        return None
    try:
        j = json.loads(txt)
        return j.get("deltaLink")
    except Exception:
        return txt.strip()

def save_delta_link(link):
    payload = {"folder": FOLDER_PATH, "timestamp": int(time.time()), "deltaLink": link}
    upload_text(DELTA_TOKEN_BLOB, json.dumps(payload))
