import sys
import os
import json
import urllib.parse
import requests
import azure.functions as func
import logging
import time
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from datetime import datetime, timezone 

# Load local settings if available
settings_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'local.settings.json')
if os.path.exists(settings_path):
    with open(settings_path, 'r') as f:
        try:
            settings = json.load(f)
            for key, value in settings.get('Values', {}).items():
                if key not in os.environ:
                    os.environ[key] = str(value)
            logging.info("Explicitly loaded environment variables from local.settings.json.")
        except json.JSONDecodeError as e:
            logging.warning(f"Failed to parse local.settings.json: {e}")
        except Exception as e:
            logging.error(f"Error loading local.settings.json: {e}", exc_info=True)

# Add app directory to Python path
current_dir = os.path.dirname(os.path.abspath(__file__))
app_dir = os.path.join(current_dir, 'app')
if app_dir not in sys.path:
    sys.path.insert(0, app_dir)

# Import all necessary modules
from app.config import Config
from app.graph import get_graph_token, get_sharepoint_site_id, get_delta_changes_for_folder, download_item_as_pdf_bytes
from app.document_intelligence import analyze_pdf_bytes_and_upload
from app.indexing import create_or_update_search_index 
from app.state_management import load_mapping, save_mapping, load_delta_link, save_delta_link
from app.storage import initialize_local_storage_dirs, delete_file
from app.clients import azure_clients 
from app.postgres_db import create_tables, delete_document_from_postgres, close_pg_connection 
from app.validation import validate_indexing
from app.sharepoint_sync_logs import log_sync_operation  # Import logging functionality

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Initialize Azure Function App
app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

@app.route(route="delta_sync", auth_level=func.AuthLevel.FUNCTION, methods=["GET", "POST"])
def delta_sync(req: func.HttpRequest) -> func.HttpResponse:
    """
    Azure Function HTTP Trigger for performing a delta synchronization of SharePoint documents.
    It fetches changes from SharePoint, processes documents, optionally saves them to PostgreSQL,
    indexes them into Azure AI Search, logs all operations, and provides a detailed summary report.
    """
    logger.info("Delta sync function triggered.")

    try:
        # Step 0: Validate essential configurations at startup
        Config.validate_all()
    except EnvironmentError as e:
        logger.error(f"Configuration validation failed: {e}", exc_info=True)
        return func.HttpResponse(f"Configuration Error: {e}", status_code=500)

    # Step 1: Initialize local storage directories (for LOCAL_MODE)
    initialize_local_storage_dirs()

    # Step 2: Initialize PostgreSQL tables (will create if not exist) if enabled
    if Config.POSTGRES_ENABLED:
        try:
            create_tables()
        except Exception as e:
            logger.error(f"Failed to initialize PostgreSQL tables: {e}", exc_info=True)
            return func.HttpResponse(f"PostgreSQL Initialization Error: {e}", status_code=500)
    else:
        logger.info("PostgreSQL is disabled via configuration. Skipping table creation.")

    # Step 3: Ensure Azure AI Search index exists and is up-to-date
    if not create_or_update_search_index(): 
        logger.error("Failed to create or update search index. Aborting sync.")
        return func.HttpResponse("Failed to create or update search index.", status_code=500)

    # Step 4: Obtain Microsoft Graph API token for SharePoint access
    graph_token = get_graph_token()
    if not graph_token:
        logger.error("Unable to obtain Graph token. Check Azure AD application registration and secrets.")
        return func.HttpResponse("Unable to obtain Graph token", status_code=500)

    # Step 5: Retrieve SharePoint Site ID
    site_id = get_sharepoint_site_id(graph_token)
    if not site_id:
        logger.error("Failed to retrieve SharePoint Site ID. Aborting sync.")
        return func.HttpResponse("Failed to retrieve SharePoint Site ID.", status_code=500)

    # Step 6: Load existing ID mapping (SharePoint ID to processed file name)
    id_mapping = load_mapping() or {}
    fetched_changed_items = []
    fetched_deleted_items = []

    delta_url_base = f"https://graph.microsoft.com/v1.0/sites/{site_id}/drive/root:/{Config.FOLDER_PATH}:/delta"
    delta_url = load_delta_link() 
    if not delta_url:
        delta_url = delta_url_base
        logger.info("No previous delta link found. Starting a full delta sync.")
    else:
        logger.info(f"Continuing delta sync from saved delta link: {delta_url}")
    delta_checkpoint = None 

    # Step 7: Fetch all delta changes by iterating through nextLink if present
    while delta_url:
        try:
            # Call helper function to fetch a page of delta changes
            current_page_changes, current_page_deletions, next_link_for_page, delta_link_for_checkpoint = get_delta_changes_for_folder(delta_url, graph_token)
            
            # Extend the overall lists with changes and deletions from the current page
            fetched_changed_items.extend(current_page_changes)
            fetched_deleted_items.extend(current_page_deletions) 

            # Update delta_url for the next iteration (pagination)
            delta_url = next_link_for_page 
            
            # Always store the latest deltaLink provided by Graph API as the checkpoint
            if delta_link_for_checkpoint:
                delta_checkpoint = delta_link_for_checkpoint 

            if delta_url: # If nextLink is present, there are more pages to fetch
                logger.info(f"Fetched {len(current_page_changes)} changes and {len(current_page_deletions)} deletions. Fetching next page from {delta_url}.")
            else: # No more nextLink, meaning all delta changes have been retrieved
                logger.info(f"Completed fetching all delta changes. Total unique items found: {len(fetched_changed_items)} changes, {len(fetched_deleted_items)} deletions.")
                break # Exit the loop
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch delta changes after retries: {e}", exc_info=True)
            return func.HttpResponse(f"Error during delta sync API call: {e}", status_code=500)

    # Step 8: Save the new delta link for the next run
    if delta_checkpoint: # Only save if a delta link was provided by Graph API
        save_delta_link(delta_checkpoint)
        logger.info(f"Saved new delta link: {delta_checkpoint}")
    else:
        logger.warning("No new delta link was provided by Graph API for the next sync. Next sync will perform a full delta from base.")

    # Initialize counters for the summary report
    total_items_retrieved = len(fetched_changed_items) + len(fetched_deleted_items)
    processed_successfully_count = 0
    skipped_by_filter_count = 0
    failed_download_count = 0
    failed_processing_step_count = 0

    skipped_by_filter_names = []
    failed_download_names = []
    failed_processing_step_names = []
    processed_names = []  # Track successfully processed files for logging compatibility
    deleted_sp_ids_summary = [] # To list IDs of deleted items in the final report

    # Step 9: Process deleted items first
    logger.info(f"Processing {len(fetched_deleted_items)} detected deletions.")
    for item in fetched_deleted_items: 
        sp_id_to_delete = item.get('id')
        name_of_deleted_item = item.get('name', 'Unknown Deleted File') 

        if not sp_id_to_delete:
            logger.warning(f"Skipping deleted item with missing ID: {item}")
            continue

        # Check if the deleted item was previously indexed based on id_mapping
        if sp_id_to_delete in id_mapping:
            logger.info(f"Removing SharePoint ID '{sp_id_to_delete}' from id_mapping and attempting to delete associated data for: '{name_of_deleted_item}'.")
            
            # Retrieve the item data which contains the 'name' (original_file_name) for storage deletion
            item_data_from_mapping = id_mapping.pop(sp_id_to_delete, None)
            if item_data_from_mapping and "name" in item_data_from_mapping:
                file_name_for_storage_deletion = item_data_from_mapping["name"]
                
                try:
                    # Delete from Blob Storage
                    delete_file(file_name_for_storage_deletion) 
                    logger.info(f"Successfully deleted stored file for '{file_name_for_storage_deletion}' from Blob Storage.")
                    
                    # Delete from PostgreSQL if enabled
                    if Config.POSTGRES_ENABLED:
                        try:
                            delete_document_from_postgres(sp_id_to_delete)
                            logger.info(f"Successfully deleted document {sp_id_to_delete} from PostgreSQL.")
                        except Exception as e:
                            logger.error(f"Error deleting document {sp_id_to_delete} from PostgreSQL: {e}", exc_info=True)
                    else:
                        logger.info(f"PostgreSQL is disabled. Skipping deletion from PostgreSQL for {sp_id_to_delete}.")

                    # Log successful deletion operation
                    log_sync_operation(
                        file_id=sp_id_to_delete,
                        success=True,
                        status_code=200,
                        log_message="File deleted successfully"
                    )
                    
                except Exception as e:
                    logger.error(f"Error deleting stored file '{file_name_for_storage_deletion}' from Blob Storage: {e}", exc_info=True)
                    
                    # Log failed deletion operation
                    log_sync_operation(
                        file_id=sp_id_to_delete,
                        success=False,
                        status_code=500,
                        log_message=f"Error deleting file: {str(e)}"
                    )

            else:
                logger.warning(f"File name not found in id_mapping for deleted item '{sp_id_to_delete}'. Cannot delete physical file from storage and Postgres.")

            save_mapping(id_mapping) # Save mapping after each deletion to persist state
            deleted_sp_ids_summary.append(sp_id_to_delete) # Add to summary list for reporting
        else:
            logger.info(f"Deleted item '{name_of_deleted_item}' (ID: {sp_id_to_delete}) not found in ID mapping. Skipping physical deletion (already gone or not indexed previously).")

    # Step 10: Process new or modified items
    logger.info(f"Processing {len(fetched_changed_items)} new/updated items retrieved from SharePoint delta feed.")

    for item in fetched_changed_items: 
        sp_id = item.get("id")
        name = item.get("name", "Unknown File")
        last_modified_datetime_str = item.get('lastModifiedDateTime')

        # Basic validation for essential item metadata
        if not name or not sp_id or not last_modified_datetime_str:
            logger.warning(f"Skipping item due to missing metadata: {item}. Missing name, id, or lastModifiedDateTime.")
            skipped_by_filter_count += 1
            skipped_by_filter_names.append(item.get('name', 'Unknown (Missing Metadata)'))
            continue

        # Filter out non-PPTX files or non-file items
        if item.get("file") is None or not name.lower().endswith(".pptx"): 
            logger.debug(f"Skipping non-PPTX file or non-file item: {name}")
            skipped_by_filter_count += 1
            skipped_by_filter_names.append(name)
            continue
        
        # --- File Modification Check (currently commented out to force re-processing) ---
        # Uncomment this block if you only want to process files that have truly been modified
        # since their last successful indexing.
        # try:
        #     current_item_last_modified = datetime.fromisoformat(last_modified_datetime_str.replace('Z', '+00:00'))
        # except ValueError:
        #     logger.warning(f"Could not parse lastModifiedDateTime for '{name}'. Treating as new/modified.")
        #     current_item_last_modified = datetime.min.replace(tzinfo=timezone.utc)

        # existing_item_data = id_mapping.get(sp_id)
        # if existing_item_data:
        #     try:
        #         indexed_last_modified = datetime.fromisoformat(existing_item_data['last_modified'].replace('Z', '+00:00'))
        #         if indexed_last_modified >= current_item_last_modified:
        #             logger.info(f"File '{name}' (ID: {sp_id}) has not been modified since last index. Skipping.")
        #             processed_successfully_count += 1 
        #             continue
        #     except ValueError:
        #         logger.warning(f"Could not parse indexed last_modified for '{name}'. Forcing re-processing.")
        # --- End File Modification Check ---
        
        logger.info(f"Processing PPTX file: {name} (SharePoint ID: {sp_id})")
        base_name = os.path.splitext(name)[0] # Extract base name without extension

        try:
            # Download the SharePoint item as PDF bytes
            pdf_bytes = download_item_as_pdf_bytes(site_id, sp_id, graph_token)

            # Handle download failures or tiny (likely empty/corrupt) PDFs
            if not pdf_bytes: 
                failed_download_count += 1
                failed_download_names.append(name)
                logger.error(f"Download failed for '{name}', cannot proceed with processing. Skipping.")
                
                # Log failed download
                log_sync_operation(
                    file_id=sp_id,
                    success=False,
                    status_code=500,
                    log_message=f"Download failed for file: {name}"
                )
                continue

            if len(pdf_bytes) < 1000: # Assuming less than 1KB PDF is too small to be meaningful
                logger.info(f"Skipping tiny PDF for file: {name} (size: {len(pdf_bytes)} bytes).")
                skipped_by_filter_count += 1
                skipped_by_filter_names.append(name)
                continue

            # Call the main processing function which handles Document Intelligence, embeddings,
            # PostgreSQL save, and Azure AI Search upload.
            processing_successful_flag = analyze_pdf_bytes_and_upload(pdf_bytes, base_name, sp_id, id_mapping)
            
            if processing_successful_flag:
                processed_successfully_count += 1
                processed_names.append(name)  # Add to processed names list
                logger.info(f"Successfully processed and indexed: {name} (SharePoint ID: {sp_id})")
                
                # Log successful processing
                log_sync_operation(
                    file_id=sp_id,
                    success=True,
                    status_code=200,
                    log_message=f"Successfully processed file: {name}"
                )
            else:
                logger.error(f"Failed to fully process and upload '{name}' (SharePoint ID: {sp_id}). Skipping.")
                failed_processing_step_count += 1
                failed_processing_step_names.append(name)
                
                # Log failed processing
                log_sync_operation(
                    file_id=sp_id,
                    success=False,
                    status_code=500,
                    log_message=f"Error processing file {name}: Processing failed during analyze_pdf_bytes_and_upload"
                )
                
        except requests.exceptions.RequestException as e:
            logger.error(f"Error downloading PDF for '{name}' (SharePoint ID: {sp_id}): {e}", exc_info=True)
            failed_download_count += 1
            failed_download_names.append(name)
            
            # Log failed download due to request exception
            log_sync_operation(
                file_id=sp_id,
                success=False,
                status_code=500,
                log_message=f"Error downloading file {name}: {str(e)}"
            )
            
        except Exception as e:
            logger.error(f"Unhandled error during processing of '{name}' (SharePoint ID: {sp_id}): {e}", exc_info=True)
            failed_processing_step_count += 1
            failed_processing_step_names.append(name)
            
            # Log unhandled error
            log_sync_operation(
                file_id=sp_id,
                success=False,
                status_code=500,
                log_message=f"Error processing file {name}: {str(e)}"
            )

    # Step 11: Save the final ID mapping after all processing is done
    save_mapping(id_mapping) 

    # Step 12: Run comprehensive validation against Azure AI Search and (optionally) PostgreSQL
    validation_results = {} 
    try:
        validation_results = validate_indexing(
            id_mapping, 
            search_service=Config.SEARCH_ENDPOINT,
            index_name=Config.SEARCH_INDEX_NAME,
            api_key=Config.SEARCH_KEY
        )
    except Exception as e:
        logger.error(f"Validation step failed unexpectedly: {e}", exc_info=True)
        validation_results = {"errors": [f"Validation process encountered an error: {e}"]}

    # Step 13: Prepare and return the comprehensive summary report
    summary = {
        "report_date_utc": datetime.now(timezone.utc).isoformat(timespec='seconds') + 'Z',
        "total_items_retrieved_from_sharepoint": total_items_retrieved,
        "processed_successfully_count": processed_successfully_count,
        "processed_names": processed_names,  # Include for backward compatibility with original logging
        "skipped_summary": {
            "total_skipped_count": skipped_by_filter_count + failed_download_count + failed_processing_step_count,
            "skipped_by_filter_count": skipped_by_filter_count,
            "skipped_by_filter_names": skipped_by_filter_names,
            "failed_download_count": failed_download_count,
            "failed_download_names": failed_download_names,
            "failed_processing_step_count": failed_processing_step_count,
            "failed_processing_step_names": failed_processing_step_names
        },
        "deleted_ids": deleted_sp_ids_summary, 
        "final_id_mapping_size": len(id_mapping), 
        "validation_results": validation_results 
    }

    logger.info(f"Delta sync complete. Summary: {json.dumps(summary, indent=2)}")

    # Close PostgreSQL connection if enabled
    if Config.POSTGRES_ENABLED:
        close_pg_connection() 

    return func.HttpResponse(json.dumps(summary), mimetype="application/json", status_code=200)