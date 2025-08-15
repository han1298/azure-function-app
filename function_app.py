import json
import os
import urllib.parse
import requests
import azure.functions as func
from app.config import FOLDER_PATH, SITE_HOSTNAME, SITE_PATH, HTTP_TIMEOUT
from app.graph import get_graph_token, download_item_as_pdf_bytes
from app.state_management import load_mapping, save_mapping, load_delta_link, save_delta_link
from app.document_intelligence import analyze_pdf_bytes_and_upload
from app.storage import delete_file
from app.sharepoint_sync_logs import log_sync_operation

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
                try:
                    delete_file(blob_name)
                    id_mapping.pop(spid, None)
                    log_sync_operation(
                        file_id=spid,
                        success=True,
                        status_code=200,
                        log_message="File deleted successfully"
                    )
                except Exception as e:
                    log_sync_operation(
                        file_id=spid,
                        success=False,
                        status_code=500,
                        log_message=f"Error deleting file: {str(e)}"
                    )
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

        try:
            analyze_pdf_bytes_and_upload(pdf_bytes, base_name, spid, id_mapping)
            processed_names.append(name)
            log_sync_operation(
                file_id=spid,
                success=True,
                status_code=200,
                log_message=f"Successfully processed file: {name}"
            )
        except Exception as e:
            log_sync_operation(
                file_id=spid,
                success=False,
                status_code=500,
                log_message=f"Error processing file {name}: {str(e)}"
            )
            print(f"Error processing {name}: {e}")

    save_mapping(id_mapping)
    if delta_checkpoint:
        save_delta_link(delta_checkpoint)

    summary = {
        "processed_count": len(processed_names),
        "processed_names": processed_names,
        "deleted_ids": deleted_ids
    }

    return func.HttpResponse(json.dumps(summary), mimetype="application/json")
