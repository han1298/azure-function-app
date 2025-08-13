import logging
import os
import json
import time
import tempfile
import urllib.parse
import requests
import io

import azure.functions as func
from msal import ConfidentialClientApplication
from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.core.credentials import AzureKeyCredential
from azure.ai.documentintelligence.models import AnalyzeOutputOption

# ---------------- CONFIG ----------------
LOCAL_MODE = True  # ⬅ Change to False when deploying to Azure

FOLDER_PATH = os.getenv("SHAREPOINT_FOLDER", "Data/Lesson PowerPoints/Mathematics")

# Local folders (only used if LOCAL_MODE=True)
LOCAL_DATA_DIR = "local_data"
LOCAL_OUTPUT_DIR = os.path.join(LOCAL_DATA_DIR, "outputs")
os.makedirs(LOCAL_OUTPUT_DIR, exist_ok=True)

# Blob storage settings (only used if LOCAL_MODE=False)
BLOB_CONTAINER = os.getenv("AZURE_STORAGE_CONTAINER")
ID_MAPPING_BLOB = os.getenv("ID_MAPPING_BLOB", "id_mapping.json")
DELTA_TOKEN_BLOB = os.getenv("DELTA_TOKEN_BLOB", "delta_token.json")

# DI config from env
DI_ENDPOINT = os.getenv("DI_ENDPOINT")
DI_API_KEY = os.getenv("DI_API_KEY")

# Graph auth env vars
TENANT_ID = os.getenv("TENANT_ID")
CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")

# Graph site settings
SITE_HOSTNAME = os.getenv("SITE_HOSTNAME")
SITE_PATH = os.getenv("SITE_PATH")  # example: /sites/AICompanion

HTTP_TIMEOUT = int(os.getenv("HTTP_TIMEOUT", "60"))

# ---------------- Local or Blob storage helpers ----------------
if not LOCAL_MODE:
    from azure.storage.blob import BlobServiceClient
    blob_service_client = BlobServiceClient.from_connection_string(os.getenv("AZURE_STORAGE_CONNECTION_STRING"))
    container_client = blob_service_client.get_container_client(BLOB_CONTAINER)

def download_text(file_name):
    if LOCAL_MODE:
        file_path = os.path.join(LOCAL_DATA_DIR, file_name)
        if os.path.exists(file_path):
            with open(file_path, "r", encoding="utf-8") as f:
                return f.read()
        return None
    else:
        try:
            blob_client = container_client.get_blob_client(file_name)
            data = blob_client.download_blob().readall()
            return data.decode("utf-8")
        except Exception:
            return None

def upload_text(file_name, text):
    if LOCAL_MODE:
        file_path = os.path.join(LOCAL_DATA_DIR, file_name)
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        blob_client = container_client.get_blob_client(file_name)
        blob_client.upload_blob(text.encode("utf-8"), overwrite=True)

def upload_file(file_name, file_path):
    if LOCAL_MODE:
        target_path = os.path.join(LOCAL_OUTPUT_DIR, file_name)
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        import shutil
        shutil.copy(file_path, target_path)
    else:
        blob_client = container_client.get_blob_client(file_name)
        with open(file_path, "rb") as data:
            blob_client.upload_blob(data, overwrite=True)

def delete_file(file_name):
    if LOCAL_MODE:
        path = os.path.join(LOCAL_OUTPUT_DIR, file_name)
        if os.path.exists(path):
            os.remove(path)
    else:
        try:
            blob_client = container_client.get_blob_client(file_name)
            blob_client.delete_blob()
            print(f"Deleted blob: {file_name}")
        except Exception as e:
            print(f"Could not delete blob {file_name}: {e}")

# ---------------- Mapping & delta ----------------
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

# ---------------- Graph auth ----------------
def get_graph_token():
    app = ConfidentialClientApplication(
        CLIENT_ID,
        authority=f"https://login.microsoftonline.com/{TENANT_ID}",
        client_credential=CLIENT_SECRET
    )
    res = app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
    return res.get("access_token")

# ---------------- Document Intelligence ----------------
def analyze_pdf_bytes_and_upload(pdf_bytes: bytes, base_name: str, sp_id: str, id_mapping: dict):
    client = DocumentIntelligenceClient(endpoint=DI_ENDPOINT, credential=AzureKeyCredential(DI_API_KEY))
    with io.BytesIO(pdf_bytes) as fh:
        poller = client.begin_analyze_document(
            model_id="prebuilt-layout",
            body=fh,
            output=[AnalyzeOutputOption.FIGURES]
        )
        result = poller.result()
    structured_output = result.as_dict()
    tmp_json = os.path.join(tempfile.gettempdir(), f"{base_name}_analysis.json")
    with open(tmp_json, "w", encoding="utf-8") as jf:
        json.dump(structured_output, jf, indent=4, ensure_ascii=False)

    upload_file(f"{base_name}_analysis.json", tmp_json)
    id_mapping[sp_id] = f"{base_name}_analysis.json"
    save_mapping(id_mapping)

    try:
        os.remove(tmp_json)
    except Exception:
        pass

# ---------------- Graph download ----------------
def download_item_as_pdf_bytes(site_id: str, item_id: str, graph_token: str) -> bytes:
    url = f"https://graph.microsoft.com/v1.0/sites/{site_id}/drive/items/{item_id}/content?format=pdf"
    headers = {"Authorization": f"Bearer {graph_token}"}
    resp = requests.get(url, headers=headers, stream=True, timeout=120)
    resp.raise_for_status()
    return resp.content

# ---------------- Function ----------------
app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

@app.route(route="delta_sync", auth_level=func.AuthLevel.FUNCTION, methods=["GET", "POST"])
def delta_sync(req: func.HttpRequest) -> func.HttpResponse:
    print("Delta sync function triggered")

    graph_token = get_graph_token()
    if not graph_token:
        return func.HttpResponse("Unable to obtain Graph token", status_code=500)

    headers = {"Authorization": f"Bearer {graph_token}"}

    # get site id
    site_info_url = f"https://graph.microsoft.com/v1.0/sites/{SITE_HOSTNAME}:{SITE_PATH}"
    site_resp = requests.get(site_info_url, headers=headers, timeout=HTTP_TIMEOUT)
    site_resp.raise_for_status()
    site_id = site_resp.json().get("id")
    print("Site ID:", site_id)

    encoded_folder = urllib.parse.quote(FOLDER_PATH)
    saved_delta = load_delta_link()
    if saved_delta:
        delta_url = saved_delta
    else:
        delta_url = f"https://graph.microsoft.com/v1.0/sites/{site_id}/drive/root:/{encoded_folder}:/delta"

    id_mapping = load_mapping()
    changed_items = []
    deleted_ids = []
    delta_checkpoint = None

    while delta_url:
        r = requests.get(delta_url, headers=headers, timeout=HTTP_TIMEOUT)
        if r.status_code == 410:
            delta_url = f"https://graph.microsoft.com/v1.0/sites/{site_id}/drive/root:/{encoded_folder}:/delta"
            changed_items.clear()
            deleted_ids.clear()
            continue

        r.raise_for_status()
        data = r.json()
        for it in data.get("value", []):
            changed_items.append(it)
        if "@odata.nextLink" in data:
            delta_url = data["@odata.nextLink"]
            continue
        delta_checkpoint = data.get("@odata.deltaLink")
        break

    print(f"Found {len(changed_items)} items from delta.")

    processed_names = []
    for item in changed_items:
        if "deleted" in item or item.get("@removed"):
            spid = item.get("id")
            deleted_ids.append(spid)
            blob_name = id_mapping.get(spid)
            if blob_name:
                delete_file(blob_name)
                id_mapping.pop(spid, None)
            continue

        if not item.get("file") or not item.get("name"):
            continue
        name = item["name"]
        if not name.lower().endswith(".pptx"):
            continue

        print(f"Processing: {name}")
        spid = item.get("id")
        base_name = os.path.splitext(name)[0]

        pdf_bytes = download_item_as_pdf_bytes(site_id, spid, graph_token)
        if len(pdf_bytes) < 1000:
            print(f"Skipping tiny PDF for {name}")
            continue

        analyze_pdf_bytes_and_upload(pdf_bytes, base_name, spid, id_mapping)
        processed_names.append(name)

    save_mapping(id_mapping)
    if delta_checkpoint:
        save_delta_link(delta_checkpoint)

    summary = {
        "processed_count": len(processed_names),
        "processed_names": processed_names,
        "deleted_ids": deleted_ids
    }

    return func.HttpResponse(json.dumps(summary), mimetype="application/json")
