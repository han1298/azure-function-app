import sys
import os
import json
import urllib.parse
import requests
import azure.functions as func
import logging
import time
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

# --- START: Robust Local Settings Loading ---
# This block ensures local.settings.json variables are loaded into os.environ
# This should run BEFORE app.config is imported, which defines the Config class attributes.
settings_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'local.settings.json')
if os.path.exists(settings_path):
    with open(settings_path, 'r') as f:
        try:
            settings = json.load(f)
            for key, value in settings.get('Values', {}).items():
                if key not in os.environ: # Only set if not already set by the host (avoids overwriting if loads it)
                    os.environ[key] = str(value)
            logging.info("Explicitly loaded environment variables from local.settings.json.")
        except json.JSONDecodeError as e:
            logging.warning(f"Failed to parse local.settings.json: {e}")
        except Exception as e:
            logging.error(f"Error loading local.settings.json: {e}", exc_info=True)
# --- END: Robust Local Settings Loading ---


# Add the 'app' directory to sys.path
current_dir = os.path.dirname(os.path.abspath(__file__))
app_dir = os.path.join(current_dir, 'app')
if app_dir not in sys.path:
    sys.path.insert(0, app_dir)

# Now import Config and other app modules from their respective locations
# Config must be imported AFTER local.settings.json is loaded into os.environ
from app.config import Config
from app.graph import get_graph_token, get_sharepoint_site_id, get_delta_changes_for_folder, download_item_as_pdf_bytes
from app.state_management import load_mapping, save_mapping, load_delta_link, save_delta_link
from app.document_intelligence import analyze_pdf_bytes_and_upload
from app.indexing import create_or_update_search_index, validate_index_count
from app.storage import initialize_local_storage_dirs # Import the new initialization function

# Re-initialize logger after basicConfig in case it was setup earlier
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

@app.route(route="delta_sync", auth_level=func.AuthLevel.FUNCTION, methods=["GET", "POST"])
def delta_sync(req: func.HttpRequest) -> func.HttpResponse:
    """
    Azure Function to perform a delta sync of PowerPoint files from SharePoint,
    process them as PDFs, and index them in Azure Search.

    Returns:
        func.HttpResponse: JSON summary of processed items, deleted IDs, and id_mapping size.
    """
    logger.info("Delta sync function triggered.")

    try:
        # Config.validate_all() will now rely on variables set by the new loading block
        Config.validate_all()
    except EnvironmentError as e:
        logger.error(f"Configuration validation failed: {e}", exc_info=True)
        return func.HttpResponse(f"Configuration Error: {e}", status_code=500)

    # Initialize local storage directories if in local mode
    initialize_local_storage_dirs()

    # Create or update Azure Search index
    if not create_or_update_search_index():
        logger.error("Failed to create or update search index 'aldar-index'.")
        return func.HttpResponse("Failed to create or update search index.", status_code=500)

    # Acquire Microsoft Graph token
    graph_token = get_graph_token()
    if not graph_token:
        logger.error("Unable to obtain Graph token. Check Azure AD application registration and secrets.")
        return func.HttpResponse("Unable to obtain Graph token", status_code=500)

    # --- Debugging: Log Config variables before using them for site ID ---
    logger.info(f"DEBUG_CONFIG: SITE_HOSTNAME = {Config.SITE_HOSTNAME}")
    logger.info(f"DEBUG_CONFIG: SITE_PATH = {Config.SITE_PATH}")
    logger.info(f"DEBUG_CONFIG: FOLDER_PATH = {Config.FOLDER_PATH}")
    # --- End Debugging ---

    # Get SharePoint site ID
    site_id = get_sharepoint_site_id(graph_token)
    if not site_id:
        logger.error("Failed to retrieve SharePoint Site ID.")
        return func.HttpResponse("Failed to retrieve SharePoint Site ID.", status_code=500)

    # Initialize state
    id_mapping = load_mapping() or {}
    changed_items = []
    deleted_sp_ids = []
    
    # --- FIX: Construct delta_url_base using site_id ---
    # This is the correct and robust way to reference the drive root of a specific SharePoint site.
    delta_url_base = f"https://graph.microsoft.com/v1.0/sites/{site_id}/drive/root:/{Config.FOLDER_PATH}:/delta"
    
    # --- TEMPORARY CHANGE FOR FULL RE-CRAWL TESTING ---
    # This line ensures delta_url always starts from the beginning, ignoring saved delta tokens.
    delta_url = delta_url_base 
    # To revert to normal delta sync behavior, change this back to:
    # delta_url = load_delta_link() or delta_url_base
    # --- END TEMPORARY CHANGE ---

    logger.info(f"Starting delta sync from: {delta_url}")

    # Fetch delta changes
    while delta_url:
        try:
            # --- Debugging: Log the actual URL being used for delta changes ---
            logger.info(f"DEBUG_GRAPH_CALL: Attempting to fetch delta changes with URL: {delta_url}")
            # --- End Debugging ---
            items_page, next_link, delta_checkpoint = get_delta_changes_for_folder(delta_url, graph_token)
            changed_items.extend(items_page)
            delta_url = next_link
            if delta_url:
                logger.info(f"Fetched {len(items_page)} items. Fetching next page.")
            else:
                logger.info(f"Completed fetching all delta changes. Total unique items found: {len(changed_items)}")
                if delta_checkpoint:
                    save_delta_link(delta_checkpoint)
                    logger.info(f"Saved delta checkpoint: {delta_checkpoint}")
                break
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch delta changes after retries: {e}", exc_info=True)
            return func.HttpResponse(f"Error during delta sync API call: {e}", status_code=500)

    # Initialize counters for detailed stats
    total_items_retrieved = len(changed_items)
    processed_successfully_count = 0
    skipped_by_filter_count = 0
    failed_download_count = 0
    failed_processing_step_count = 0
    
    skipped_by_filter_names = []
    failed_download_names = []
    failed_processing_step_names = []

    # Process items
    logger.info(f"Processing {total_items_retrieved} items retrieved from SharePoint delta feed.")
    
    for item in changed_items:
        sp_id = item.get("id")
        name = item.get("name", "Unknown File") 
        
        # --- Skipping Logic ---
        if not sp_id:
            logger.debug(f"Skipping item with missing ID: {item}")
            skipped_by_filter_count += 1
            skipped_by_filter_names.append(name)
            continue

        if "deleted" in item or item.get("@removed"):
            logger.info(f"Detected deleted item with SharePoint ID: {sp_id} (Name: {name})")
            deleted_sp_ids.append(sp_id)
            if sp_id in id_mapping:
                logger.info(f"Removing SharePoint ID '{sp_id}' from id_mapping as it was deleted.")
                id_mapping.pop(sp_id, None)
                save_mapping(id_mapping)
            continue

        if not item.get("file"):
            logger.debug(f"Skipping item (not a file): {sp_id} (Name: {name})")
            skipped_by_filter_count += 1
            skipped_by_filter_names.append(name)
            continue

        if not name.lower().endswith(".pptx"):
            logger.debug(f"Skipping non-PPTX file: {name}")
            skipped_by_filter_count += 1
            skipped_by_filter_names.append(name)
            continue

        logger.info(f"Processing new/updated file: {name} (SharePoint ID: {sp_id})")
        base_name = os.path.splitext(name)[0]

        # --- Processing Logic ---
        try:
            pdf_bytes = download_item_as_pdf_bytes(site_id, sp_id, graph_token)
            
            processing_successful = analyze_pdf_bytes_and_upload(pdf_bytes, base_name, sp_id, id_mapping)
            
            if processing_successful:
                processed_successfully_count += 1
                logger.info(f"Successfully processed and indexed: {name} (SharePoint ID: {sp_id})")
            else:
                logger.error(f"Failed to fully process and upload '{name}' (SharePoint ID: {sp_id}). This file was skipped from processing due to an internal error.")
                failed_processing_step_count += 1
                failed_processing_step_names.append(name)
        except requests.exceptions.RequestException as e:
            logger.error(f"Error downloading PDF for '{name}' (SharePoint ID: {sp_id}): {e}", exc_info=True)
            failed_download_count += 1
            failed_download_names.append(name)
        except Exception as e:
            logger.error(f"Unhandled error during processing of '{name}' (SharePoint ID: {sp_id}): {e}", exc_info=True)
            failed_processing_step_count += 1 # Count as processing failure for general errors
            failed_processing_step_names.append(name)

    # Save final id_mapping
    save_mapping(id_mapping)

    # Prepare and return summary
    summary = {
        "report_date_utc": time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        "total_items_retrieved_from_sharepoint": total_items_retrieved,
        "processed_successfully_count": processed_successfully_count,
        "skipped_summary": {
            "total_skipped_count": skipped_by_filter_count + failed_download_count + failed_processing_step_count,
            "skipped_by_filter_count": skipped_by_filter_count,
            "skipped_by_filter_names": skipped_by_filter_names,
            "failed_download_count": failed_download_count,
            "failed_download_names": failed_download_names,
            "failed_processing_step_count": failed_processing_step_count,
            "failed_processing_step_names": failed_processing_step_names
        },
        "deleted_ids": deleted_sp_ids,
        "final_id_mapping_size": len(id_mapping)
    }

    logger.info(f"Delta sync complete. Summary: {json.dumps(summary, indent=2)}")

    # Conditionally call Cosmos DB validation only if config available
    if Config.COSMOS_DB_ENDPOINT and Config.COSMOS_DB_KEY and \
       Config.COSMOS_DB_DATABASE_ID and Config.COSMOS_DB_CONTAINER_ID:
        logger.info("Cosmos DB config detected, running index validation against Cosmos DB.")
        validate_index_count()
    else:
        logger.warning("Cosmos DB config missing or incomplete, skipping validation against Cosmos DB.")

    return func.HttpResponse(json.dumps(summary), mimetype="application/json", status_code=200)

