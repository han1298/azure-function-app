import os
import json
from azure.storage.blob import BlobServiceClient
from app.config import (
    LOCAL_MODE, LOCAL_DATA_DIR, LOCAL_OUTPUT_DIR,
    BLOB_CONTAINER
)

if not LOCAL_MODE:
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
