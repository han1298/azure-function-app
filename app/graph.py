from msal import ConfidentialClientApplication
import requests
from app.config import (
    TENANT_ID,
    CLIENT_ID,
    CLIENT_SECRET,
    HTTP_TIMEOUT
)

def get_graph_token():
    app = ConfidentialClientApplication(
        CLIENT_ID,
        authority=f"https://login.microsoftonline.com/{TENANT_ID}",
        client_credential=CLIENT_SECRET
    )
    res = app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
    return res.get("access_token")

def download_item_as_pdf_bytes(site_id: str, item_id: str, graph_token: str) -> bytes:
    url = f"https://graph.microsoft.com/v1.0/sites/{site_id}/drive/items/{item_id}/content?format=pdf"
    headers = {"Authorization": f"Bearer {graph_token}"}
    resp = requests.get(url, headers=headers, stream=True, timeout=120)
    resp.raise_for_status()
    return resp.content
