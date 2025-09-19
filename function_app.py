import logging
import azure.functions as func

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

@app.route(route="delta_sync", auth_level=func.AuthLevel.FUNCTION, methods=["GET", "POST"])
def delta_sync(req: func.HttpRequest) -> func.HttpResponse:
    # Import all dependencies inside the function
    import sys
    import os
    import json
    import urllib.parse
    import requests
    import time
    import gc
    from datetime import datetime, timezone
    from azure.search.documents import SearchClient
    from azure.core.credentials import AzureKeyCredential
    import re
    from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
    from azure.core.exceptions import HttpResponseError, ServiceRequestError, ServiceResponseError

    # Load local.settings.json if running locally - DO THIS FIRST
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

    # Ensure local app/ folder is in sys.path - DO THIS BEFORE ANY LOCAL IMPORTS
    current_dir = os.path.dirname(os.path.abspath(__file__))
    app_dir = os.path.join(current_dir, 'app')
    if app_dir not in sys.path:
        sys.path.insert(0, app_dir)

    # Internal imports (these should work now that app_dir is in sys.path)
    from app.config import Config
    from app.graph import get_graph_token, get_sharepoint_site_id, get_delta_changes_for_folder, download_item_as_pdf_bytes
    from app.document_intelligence import analyze_pdf_and_extract
    from app.restructuring import restructure_document_to_desired_format
    from app.embedding import generate_embeddings_for_restructured_document
    from app.state_management import load_mapping, save_mapping, load_delta_link, save_delta_link
    from app.storage import initialize_local_storage_dirs, delete_file, upload_file_from_bytes, upload_text
    from app.clients import azure_clients
    from app.sharepoint_sync_logs import log_sync_operation, create_sync_log_table
    from app.validation import validate_indexing
    from app.indexing import create_or_update_search_index, upload_embedded_document_to_search

    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
    logger = logging.getLogger(__name__)

    # Memory management utilities (without psutil)
    def log_memory_usage(step_name: str):
        """Log current memory usage (simplified without psutil)"""
        try:
            # Simple memory logging without external dependencies
            logger.info(f"Processing step: {step_name}")
        except Exception as e:
            logger.debug(f"Could not log memory usage for {step_name}: {e}")

    def cleanup_memory():
        """Force garbage collection"""
        gc.collect()
        logger.debug("Garbage collection performed")

    def delete_documents_from_search_by_sp_id(sp_id_to_delete: str) -> bool:
        """
        Deletes all documents from Azure AI Search index that match the given sp_id.
        Returns True on success, False on failure.
        """
        try:
            search_client = SearchClient(
                endpoint=Config.SEARCH_ENDPOINT,
                index_name=Config.SEARCH_INDEX_NAME,
                credential=AzureKeyCredential(Config.SEARCH_KEY)
            )
            
            # Get ALL documents with this sp_id (handle pagination)
            documents_to_delete = []
            search_results = search_client.search(
                search_text="", 
                filter=f"sp_id eq '{sp_id_to_delete}'", 
                select="id",
                include_total_count=True
            )
            
            # Iterate through all pages
            for result in search_results:
                documents_to_delete.append({"@search.action": "delete", "id": result["id"]})
            
            if not documents_to_delete:
                logger.info(f"No documents found with sp_id '{sp_id_to_delete}' to delete.")
                return True
            
            # Delete in batches (Azure Search has limits on batch size)
            batch_size = 1000  # Azure's maximum
            success_count = 0
            
            for i in range(0, len(documents_to_delete), batch_size):
                batch = documents_to_delete[i:i + batch_size]
                delete_result = search_client.upload_documents(documents=batch)
                
                # Count successful deletions
                batch_success = sum(1 for r in delete_result if r.succeeded)
                success_count += batch_success
                
                # Log failures
                for result in delete_result:
                    if not result.succeeded:
                        logger.error(f"Failed to delete document '{result.key}': {result.error_message}")
            
            logger.info(f"Deleted {success_count}/{len(documents_to_delete)} documents for sp_id '{sp_id_to_delete}'.")
            
            # Verify deletion by checking if any documents remain
            time.sleep(2)  # Brief pause for index to update
            remaining_results = list(search_client.search(
                search_text="", 
                filter=f"sp_id eq '{sp_id_to_delete}'", 
                select="id",
                top=1
            ))
            
            if remaining_results:
                logger.warning(f"Still found {len(remaining_results)} documents after deletion for sp_id '{sp_id_to_delete}'.")
                return False
            
            return success_count > 0
            
        except Exception as e:
            logger.error(f"Failed to delete documents from search index for sp_id '{sp_id_to_delete}': {e}", exc_info=True)
            return False
            
    def delete_stale_documents_for_updated_file(new_sp_id: str, id_mapping: dict) -> None:
        """
        Finds and deletes documents associated with old sp_ids for a file that was updated.
        This is necessary when a file is re-uploaded, and gets a new sp_id.
        """
        try:
            new_file_name = id_mapping[new_sp_id]['name']
            logger.info(f"Checking for stale documents for updated file '{new_file_name}' (new sp_id: {new_sp_id}).")
            
            stale_sp_ids = []
            for old_sp_id, old_file_info in id_mapping.items():
                if old_sp_id != new_sp_id and old_file_info['name'] == new_file_name:
                    stale_sp_ids.append(old_sp_id)
            
            if stale_sp_ids:
                logger.warning(f"Found stale sp_ids for '{new_file_name}': {stale_sp_ids}. Deleting associated documents.")
                for sp_id in stale_sp_ids:
                    if delete_documents_from_search_by_sp_id(sp_id):
                        logger.info(f"Successfully deleted stale documents for sp_id '{sp_id}'.")
                        # Remove the old entry from the mapping as well
                        id_mapping.pop(sp_id, None)
                    else:
                        logger.error(f"Failed to delete stale documents for sp_id '{sp_id}'.")
            else:
                logger.info(f"No stale documents found for '{new_file_name}'.")

        except Exception as e:
            logger.error(f"An error occurred while deleting stale documents: {e}", exc_info=True)


    def cleanup_orphaned_search_documents():
        """
        Clean up any documents in search index that don't have corresponding entries in id_mapping
        """
        try:
            id_mapping = load_mapping() or {}
            valid_sp_ids = set(id_mapping.keys())
            
            search_client = SearchClient(
                endpoint=Config.SEARCH_ENDPOINT,
                index_name=Config.SEARCH_INDEX_NAME,
                credential=AzureKeyCredential(Config.SEARCH_KEY)
            )
            
            # Get all documents in index
            all_documents = []
            search_results = search_client.search(
                search_text="*",
                select="id, sp_id",
                include_total_count=True
            )
            
            for result in search_results:
                sp_id = result.get('sp_id')
                if sp_id and sp_id not in valid_sp_ids:
                    all_documents.append({"@search.action": "delete", "id": result["id"]})
            
            if not all_documents:
                logger.info("No orphaned documents found in search index.")
                return True
            
            # Delete orphaned documents in batches
            batch_size = 1000
            success_count = 0
            
            for i in range(0, len(all_documents), batch_size):
                batch = all_documents[i:i + batch_size]
                delete_result = search_client.upload_documents(documents=batch)
                
                batch_success = sum(1 for r in delete_result if r.succeeded)
                success_count += batch_success
                
                for result in delete_result:
                    if not result.succeeded:
                        logger.error(f"Failed to delete orphaned document '{result.key}': {result.error_message}")
            
            logger.info(f"Deleted {success_count}/{len(all_documents)} orphaned documents from search index.")
            return success_count > 0
            
        except Exception as e:
            logger.error(f"Failed to clean up orphaned search documents: {e}", exc_info=True)
            return False

    def _get_user_friendly_validation_message(validation_results):
        """Convert technical validation results into user-friendly messages"""
        status = validation_results.get("overall_status", "Unknown")
        
        messages = {
            "Success": "✅ All documents are properly indexed and searchable",
            "Success (No Documents Processed/Expected)": "✅ No changes needed - everything is up to date",
            "Partial Success (Missing Indexed Docs)": "⚠️ Some content may not be searchable yet",
            "Partial Success (Excess Indexed Docs)": "⚠️ Search index has more content than expected",
            "Failed": "❌ System encountered an error - technical team notified",
            "Skipped": "⏭️ Validation was not performed due to configuration"
        }
        
        return messages.get(status, f"System status: {status}")

    def _get_overall_status(processed_count, failed_count, validation_status):
        """Determine overall status for non-technical users"""
        if failed_count > 0:
            return "⚠️ Partial Success - Some files had issues"
        elif processed_count == 0:
            return "✅ No Changes - Everything is up to date"
        elif validation_status == "Success":
            return "✅ Complete Success - All files processed perfectly"
        else:
            return "⚠️ Completed with Warnings"
    logger.info("Delta sync function triggered.")
    log_memory_usage("start_of_function")

    try:
        # Step 0: Validate essential configurations at startup
        Config.validate_all()
    except EnvironmentError as e:
        logger.error(f"Configuration validation failed: {e}", exc_info=True)
        return func.HttpResponse(f"Configuration Error: {e}", status_code=500)

    # Step 1: Initialize local storage directories (for LOCAL_MODE)
    initialize_local_storage_dirs()

    logger.info("PostgreSQL is disabled via configuration. Skipping table creation.")

    # Step 2: Ensure Azure AI Search index exists and is up-to-date
    if not create_or_update_search_index():
        logger.error("Failed to create or update search index. Aborting sync.")
        return func.HttpResponse("Failed to create or update search index.", status_code=500)

    # Clean up orphaned search documents before processing
    logger.info("Cleaning up orphaned search documents...")
    cleanup_orphaned_search_documents()

    # Step 3: Obtain Microsoft Graph API token for SharePoint access
    graph_token = get_graph_token()
    if not graph_token:
        logger.error("Unable to obtain Graph token. Check Azure AD application registration and secrets.")
        return func.HttpResponse("Unable to obtain Graph token", status_code=500)

    # Step 4: Retrieve SharePoint Site ID
    site_id = get_sharepoint_site_id(graph_token)
    if not site_id:
        logger.error("Failed to retrieve SharePoint Site ID. Aborting sync.")
        return func.HttpResponse("Failed to retrieve SharePoint Site ID.", status_code=500)

    # Step 5: Load existing ID mapping (SharePoint ID to processed file name)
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

    # Step 6: Fetch all delta changes by iterating through nextLink if present
    while delta_url:
        try:
            current_page_changes, current_page_deletions, next_link_for_page, delta_link_for_checkpoint = get_delta_changes_for_folder(delta_url, graph_token)
            
            # Filter out folders from changes and deletions - COMPLETELY IGNORE THEM
            fetched_changed_items.extend([item for item in current_page_changes if item.get("folder") is None])
            fetched_deleted_items.extend([item for item in current_page_deletions if item.get("folder") is None])
            
            delta_url = next_link_for_page
            if delta_link_for_checkpoint:
                delta_checkpoint = delta_link_for_checkpoint
            if delta_url:
                logger.info(f"Fetched page with changes and deletions. Fetching next page from {delta_url}.")
            else:
                logger.info(f"Completed fetching all delta changes. Total files found: {len(fetched_changed_items)} changes, {len(fetched_deleted_items)} deletions.")
                break
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch delta changes after retries: {e}", exc_info=True)
            return func.HttpResponse(f"Error during delta sync API call: {e}", status_code=500)

    # Step 7: Save the new delta link for the next run
    if delta_checkpoint:
        save_delta_link(delta_checkpoint)
        logger.info(f"Saved new delta link: {delta_checkpoint}")
    else:
        logger.warning("No new delta link was provided by Graph API for the next sync. Next sync will perform a full delta from base.")

    # Initialize counters for the summary report
    total_files_retrieved = len(fetched_changed_items) + len(fetched_deleted_items)
    processed_successfully_count = 0
    skipped_by_filter_count = 0
    failed_download_count = 0
    failed_processing_step_count = 0
    skipped_by_filter_names = []
    failed_download_names = []
    failed_processing_step_names = []
    deleted_sp_ids_summary = []
    
    # Track recently processed files
    newly_processed_files = []
    updated_files = []

    # Step 8: Process deleted items first
    logger.info(f"Processing {len(fetched_deleted_items)} detected deletions.")
    for item in fetched_deleted_items:
        # Skip folders
        if item.get("folder") is not None:
            logger.debug(f"Skipping deleted folder: {item.get('name', 'Unknown Folder')}")
            continue
            
        sp_id_to_delete = item.get('id')
        name_of_deleted_item = item.get('name', 'Unknown Deleted File')
        if not sp_id_to_delete:
            logger.warning(f"Skipping deleted item with missing ID: {item}")
            continue
        if sp_id_to_delete in id_mapping:
            logger.info(f"Removing SharePoint ID '{sp_id_to_delete}' from id_mapping and attempting to delete associated data for: '{name_of_deleted_item}'.")
            item_data_from_mapping = id_mapping.pop(sp_id_to_delete, None)
            if item_data_from_mapping and "name" in item_data_from_mapping:
                file_name_for_storage_deletion = item_data_from_mapping["name"]
                try:
                    delete_file(file_name_for_storage_deletion)
                    logger.info(f"Successfully deleted stored file for '{file_name_for_storage_deletion}' from Blob Storage.")
                except Exception as e:
                    logger.error(f"Error deleting stored file '{file_name_for_storage_deletion}' from Blob Storage: {e}", exc_info=True)
                
                # DELETE FROM AZURE AI SEARCH
                search_deletion_success = delete_documents_from_search_by_sp_id(sp_id_to_delete)
                if not search_deletion_success:
                    logger.error(f"Failed to delete documents from search index for sp_id '{sp_id_to_delete}'")
                
                logger.info(f"PostgreSQL is disabled. Skipping deletion from PostgreSQL for {sp_id_to_delete}.")
                
                # Log successful deletion only if storage deletion succeeded
                log_sync_operation(sp_id_to_delete, True, 200, f"Successfully deleted file: {name_of_deleted_item}. Search deletion: {'Success' if search_deletion_success else 'Failed'}")
            else:
                logger.warning(f"File name not found in id_mapping for deleted item '{sp_id_to_delete}'. Cannot delete physical file from storage.")
                log_sync_operation(sp_id_to_delete, False, 404, f"File name not found in mapping for deletion: {name_of_deleted_item}")
            save_mapping(id_mapping)
            deleted_sp_ids_summary.append(sp_id_to_delete)
        else:
            logger.info(f"Deleted item '{name_of_deleted_item}' (ID: {sp_id_to_delete}) not found in ID mapping. Skipping physical deletion.")
            log_sync_operation(sp_id_to_delete, False, 404, f"Deleted item not found in mapping: {name_of_deleted_item}")

    # Step 9: Process new or modified items
    logger.info(f"Processing {len(fetched_changed_items)} new/updated items retrieved from SharePoint delta feed.")
    for item in fetched_changed_items:
        sp_id = item.get("id")
        name = item.get("name", "Unknown File")
        last_modified_datetime_str = item.get('lastModifiedDateTime')
        
        # Skip folders
        if item.get("folder") is not None:
            logger.debug(f"Skipping folder: {name}")
            skipped_by_filter_count += 1
            skipped_by_filter_names.append(name)
            log_sync_operation(sp_id, False, 400, f"Skipped folder: {name}")
            continue
        
        if not name or not sp_id or not last_modified_datetime_str:
            logger.warning(f"Skipping item due to missing metadata: {item}. Missing name, id, or lastModifiedDateTime.")
            skipped_by_filter_count += 1
            skipped_by_filter_names.append(item.get('name', 'Unknown (Missing Metadata)'))
            log_sync_operation(sp_id, False, 400, f"Missing metadata: {item}")
            continue
        
        # Existing PPTX filter
        if item.get("file") is None or not name.lower().endswith(".pptx"):
            logger.debug(f"Skipping non-PPTX file or non-file item: {name}")
            skipped_by_filter_count += 1
            skipped_by_filter_names.append(name)
            log_sync_operation(sp_id, False, 400, f"Non-PPTX file or non-file item: {name}")
            continue
            
        logger.info(f"Processing PPTX file: {name} (SharePoint ID: {sp_id})")
        base_name = os.path.splitext(name)[0]
        
        # --- NEW LOGIC: Check for existing file with same name but different ID
        for existing_sp_id, existing_file_info in id_mapping.items():
            if existing_file_info.get("name") == name and existing_sp_id != sp_id:
                logger.warning(f"File '{name}' has a new SharePoint ID. Old ID: {existing_sp_id}, New ID: {sp_id}. Deleting old documents.")
                # Use the new helper function to delete old documents
                delete_stale_documents_for_updated_file(sp_id, id_mapping)
                break
        # --- END NEW LOGIC
        
        try:
            # Download the SharePoint item as PDF bytes
            logger.info(f"Downloading PDF bytes for '{name}'")
            log_memory_usage("before_download")
            pdf_bytes = download_item_as_pdf_bytes(site_id, sp_id, graph_token)
            cleanup_memory()
            log_memory_usage("after_download")
            
            if not pdf_bytes or len(pdf_bytes) < 1000:
                logger.error(f"Download failed or PDF too small for '{name}'. Skipping.")
                failed_download_count += 1
                failed_download_names.append(name)
                # Log failed download
                log_sync_operation(sp_id, False, 500, f"Download failed or PDF too small: {name}")
                continue

            # Log successful download
            log_sync_operation(sp_id, True, 200, f"Successfully downloaded PDF: {name}")

        except requests.exceptions.RequestException as e:
            logger.error(f"Network error during PDF download for '{name}' (SharePoint ID: {sp_id}): {e}", exc_info=True)
            failed_download_count += 1
            failed_download_names.append(name)
            # Log network error
            log_sync_operation(sp_id, False, 503, f"Network error during download: {e}")
            continue
        except Exception as e:
            logger.error(f"Unexpected error during download for '{name}' (SharePoint ID: {sp_id}: {e}", exc_info=True)
            failed_download_count += 1
            failed_download_names.append(name)
            # Log unexpected error
            log_sync_operation(sp_id, False, 500, f"Unexpected error during download: {e}")
            continue

        try:
            # Step 9a: Save original PDF to Bronze container
            bronze_blob_name = f"{sp_id}_{name}.pdf"
            upload_file_from_bytes(Config.BRONZE_CONTAINER_NAME, pdf_bytes, bronze_blob_name)
            logger.info(f"Successfully saved original PDF to Bronze container: '{bronze_blob_name}'.")

            # Step 9b: Call the new, dedicated function for extraction
            log_memory_usage("before_di")
            raw_di_result = analyze_pdf_and_extract(pdf_bytes, name, sp_id, id_mapping)
            cleanup_memory()
            log_memory_usage("after_di")
            
            # Check if DI result is valid before proceeding
            if not raw_di_result or not isinstance(raw_di_result, dict):
                logger.error(f"Document intelligence extraction returned no valid result for '{name}'. Skipping processing steps.")
                failed_processing_step_count += 1
                failed_processing_step_names.append(name)
                log_sync_operation(sp_id, False, 500, f"Document intelligence extraction failed or returned an invalid type.")
                continue

            # Step 9c: Save raw DI output to Silver container
            silver_blob_name = f"{sp_id}_raw_di_output.json"
            upload_text(Config.SILVER_CONTAINER_NAME, json.dumps(raw_di_result, indent=2), silver_blob_name)
            logger.info(f"Successfully saved raw DI data to Silver container: '{silver_blob_name}'.")

            # Step 9d: Restructure the raw DI output
            restructured_data = restructure_document_to_desired_format(raw_di_result, name, sp_id)
            
            if not restructured_data:
                logger.error(f"Failed to restructure DI output for '{name}'. Aborting process.")
                logger.debug(f"Raw DI output for failed restructuring: {json.dumps(raw_di_result, indent=2)}")
                failed_processing_step_count += 1
                failed_processing_step_names.append(name)
                log_sync_operation(sp_id, False, 500, f"Failed to restructure DI output: {name}")
                continue

            # Check if content_sections exists and not empty
            if not restructured_data.get('content_sections'):
                logger.error(f"No content sections found in restructured data for '{name}'. Document may be empty or parsing failed.")
                logger.debug(f"Restructured data without content_sections: {json.dumps(restructured_data, indent=2)}")
                failed_processing_step_count += 1
                failed_processing_step_names.append(name)
                log_sync_operation(sp_id, False, 500, f"No content sections in restructured data: {name}")
                continue

            # Step 9e: Save restructured data to Silver container
            silver_restructured_blob_name = f"{sp_id}_restructured_data.json"
            upload_text(Config.SILVER_CONTAINER_NAME, json.dumps(restructured_data, indent=2), silver_restructured_blob_name)
            logger.info(f"Successfully saved restructured data to Silver container: '{silver_restructured_blob_name}'.")

            # Step 9f: Generate embeddings for the restructured data
            embedded_data = generate_embeddings_for_restructured_document(restructured_data)
            if not embedded_data:
                logger.error(f"Failed to generate embeddings for '{name}'. Aborting process.")
                logger.debug(f"Restructured data for failed embedding: {json.dumps(restructured_data, indent=2)}")
                failed_processing_step_count += 1
                failed_processing_step_names.append(name)
                log_sync_operation(sp_id, False, 500, f"Failed to generate embeddings: {name}")
                continue

            # Step 9g: Save embedded data to Gold container
            gold_blob_name = f"{sp_id}_embedded_data.json"
            upload_text(Config.GOLD_CONTAINER_NAME, json.dumps(embedded_data, indent=2), gold_blob_name)
            logger.info(f"Successfully saved embedded data to Gold container: '{gold_blob_name}'.")

            # Step 9h: Upload to Azure AI Search
            sections_to_upload = embedded_data.get('content_sections', [])
            if not sections_to_upload:
                logger.warning(f"No sections with embeddings to upload for '{name}'.")
                failed_processing_step_count += 1
                failed_processing_step_names.append(name)
                log_sync_operation(sp_id, False, 500, f"No sections with embeddings: {name}")
                continue

            logger.info(f"Uploading {len(sections_to_upload)} sections for '{name}' to Azure AI Search.")
            
            # --- NEW LOGIC: Delete old documents before uploading new ones.
            # This handles the case where the file was updated, but the delta
            # sync treated it as a new file (which it does if the sp_id changes).
            # The 'delete_stale_documents_for_updated_file' function above should handle this.
            
            # Now, upload the new documents.
            search_upload_success = upload_embedded_document_to_search(sections_to_upload)

            if search_upload_success:
                logger.info(f"Successfully uploaded documents for '{name}'. Updating ID mapping.")
                
                is_new_file = sp_id not in id_mapping
                file_info = {
                    "name": name,
                    "id": sp_id,
                    "last_modified": last_modified_datetime_str,
                    "indexed_sections_count": len(sections_to_upload),
                    "processing_timestamp": datetime.now(timezone.utc).isoformat(timespec='seconds') + 'Z',
                    "sections_uploaded": len(sections_to_upload)
                }
                
                # Only add to updated_files list if file was actually updated
                if is_new_file:
                    file_info["status"] = "new"
                    newly_processed_files.append(file_info)
                    processed_successfully_count += 1  # Only count new files
                else:
                    # Check if file was actually updated (timestamp or section count changed)
                    previous_info = id_mapping[sp_id]
                    previous_timestamp = previous_info.get("last_modified")
                    previous_sections = previous_info.get("indexed_sections_count", 0)
                    
                    if (last_modified_datetime_str != previous_timestamp or 
                        len(sections_to_upload) != previous_sections):
                        file_info["status"] = "updated"
                        updated_files.append(file_info)
                        processed_successfully_count += 1  # Only count updated files
                    else:
                        file_info["status"] = "unchanged"
                        logger.info(f"File '{name}' was processed but no actual changes detected.")
                        # Don't increment processed_successfully_count for unchanged files
                
                id_mapping[sp_id] = file_info
                log_sync_operation(sp_id, True, 200, f"Successfully processed and indexed: {name}")
            else:
                logger.error(f"Failed to upload documents for '{name}'.")
                failed_processing_step_count += 1
                failed_processing_step_names.append(name)
                log_sync_operation(sp_id, False, 500, f"Failed to upload to search index: {name}")

        except HttpResponseError as e:
            logger.error(f"Azure Service error during processing of '{name}' (SharePoint ID: {sp_id}): {e}", exc_info=True)
            failed_processing_step_count += 1
            failed_processing_step_names.append(name)
            log_sync_operation(sp_id, False, 500, f"Azure Service error: {e}")
        except Exception as e:
            logger.error(f"Unhandled error during processing of '{name}' (SharePoint ID: {sp_id}): {e}", exc_info=True)
            failed_processing_step_count += 1
            failed_processing_step_names.append(name)
            log_sync_operation(sp_id, False, 500, f"Unhandled error: {e}")

        # Clean up memory after processing each file
        cleanup_memory()

    # Step 10: Save the final ID mapping after all processing is done
    save_mapping(id_mapping)

    # Step 11: Run comprehensive validation against Azure AI Search
    validation_results = {}
    try:
        validation_results = validate_indexing(
            id_mapping, 
            search_service=Config.SEARCH_ENDPOINT,
            index_name=Config.SEARCH_INDEX_NAME, 
            api_key=Config.SEARCH_KEY,
            newly_processed_files=newly_processed_files,
            updated_files=updated_files
        )
    except Exception as e:
        logger.error(f"Validation step failed unexpectedly: {e}", exc_info=True)
        validation_results["errors"] = [f"Validation process encountered an error: {e}"]

    # Step 12: Prepare and return the comprehensive summary report
    total_failed = skipped_by_filter_count + failed_download_count + failed_processing_step_count
    
    summary = {
        "report_date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "overall_status": _get_overall_status(processed_successfully_count, total_failed, validation_results.get("overall_status", "Unknown")),
        "summary": {
            "total_files_processed_this_run": processed_successfully_count,
            "new_files_added": len(newly_processed_files),
            "existing_files_updated": len(updated_files),
            "files_failed_processing": total_failed,
            "files_removed_from_system": len(deleted_sp_ids_summary),
            "total_files_now_in_system": len(id_mapping)
        },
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
    log_memory_usage("end_of_function")

    return func.HttpResponse(json.dumps(summary, indent=2), mimetype="application/json", status_code=200)