import logging
import json
import os
import time
from typing import List, Dict, Any
from azure.search.documents import SearchClient
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import ResourceNotFoundError, HttpResponseError

logger = logging.getLogger(__name__)

def validate_indexing(
    id_mapping: Dict[str, Dict[str, Any]],
    search_service: str,
    index_name: str,
    api_key: str,
    newly_processed_files: List[Dict[str, Any]] = None,
    updated_files: List[Dict[str, Any]] = None,
    max_validation_attempts: int = 3,
    validation_delay: int = 5
) -> Dict[str, Any]:
    """
    Validates the documents indexed in Azure AI Search against the expected documents.
    Provides a detailed per-document validation report including recent files.
    
    Args:
        id_mapping: Mapping of SharePoint IDs to file metadata
        search_service: Azure AI Search service endpoint
        index_name: Name of the search index
        api_key: Search API key
        newly_processed_files: List of newly processed files in this run
        updated_files: List of updated files in this run
        max_validation_attempts: Maximum number of validation attempts to account for index propagation
        validation_delay: Delay in seconds between validation attempts
    
    Returns:
        Dictionary with validation results
    """
    validation_summary = {
        "overall_status": "Not Run",
        "total_indexed_search_documents": 0,
        "total_expected_source_sections": 0,
        "total_indexed_tables_overall": 0,
        "recently_processed_files": {
            "new_files": newly_processed_files or [],
            "updated_files": updated_files or [],
            "total_new_files": len(newly_processed_files) if newly_processed_files else 0,
            "total_updated_files": len(updated_files) if updated_files else 0,
            "total_recently_processed": (len(newly_processed_files) if newly_processed_files else 0) + (len(updated_files) if updated_files else 0)
        },
        "document_validations": [],
        "orphaned_sp_ids": [],
        "errors": [],
        "validation_start_time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "validation_end_time": None,
        "validation_duration_ms": 0,
        "validation_attempts": 0
    }

    start_time = time.time()

    if not all([search_service, index_name, api_key]):
        validation_summary["overall_status"] = "Skipped"
        validation_summary["errors"].append("Azure AI Search configuration incomplete for validation.")
        logger.warning(validation_summary["errors"][-1])
        return validation_summary

    # Get list of recently processed file IDs for special handling
    recent_file_ids = set()
    for file_info in (newly_processed_files or []):
        if "name" in file_info:
            recent_file_ids.add(os.path.splitext(file_info["name"])[0])
    for file_info in (updated_files or []):
        if "name" in file_info:
            recent_file_ids.add(os.path.splitext(file_info["name"])[0])

    # Try validation multiple times to account for index propagation delay
    for attempt in range(max_validation_attempts):
        validation_summary["validation_attempts"] = attempt + 1
        logger.info(f"Starting validation attempt {attempt + 1}/{max_validation_attempts}")
        
        try:
            search_client = SearchClient(
                endpoint=search_service,
                index_name=index_name,
                credential=AzureKeyCredential(api_key)
            )

            max_retries = 3
            retry_delay = 2

            # Get total document count with retries
            for retry in range(max_retries):
                try:
                    total_count = search_client.get_document_count()
                    validation_summary["total_indexed_search_documents"] = total_count
                    logger.info(f"Total documents in index '{index_name}': {total_count}")
                    break
                except HttpResponseError as e:
                    logger.warning(f"Attempt {retry+1}/{max_retries} failed getting document count: {e}")
                    if retry < max_retries - 1:
                        time.sleep(retry_delay)
                    else:
                        raise

            # Calculate expected total sections
            expected_total_sections = sum(
                item.get("indexed_sections_count", 0) for item in id_mapping.values() if isinstance(item.get("indexed_sections_count", 0), int)
            )
            validation_summary["total_expected_source_sections"] = expected_total_sections

            # Check for orphaned SP IDs
            try:
                valid_sp_ids = set(id_mapping.keys())
                all_sp_ids = set()
                search_results = search_client.search(search_text="*", select="sp_id", include_total_count=True)
                for result in search_results:
                    sp_id = result.get("sp_id")
                    if sp_id:
                        all_sp_ids.add(sp_id)
                orphaned_sp_ids = all_sp_ids - valid_sp_ids
                if orphaned_sp_ids:
                    validation_summary["orphaned_sp_ids"] = list(orphaned_sp_ids)
                    logger.warning(f"Found orphaned sp_ids: {list(orphaned_sp_ids)}")
            except Exception as e:
                logger.warning(f"Failed to check orphaned sp_ids: {e}")

            # Validate per file
            validation_summary["document_validations"] = []  # Reset for each attempt
            for sp_id, meta in id_mapping.items():
                full_name = meta.get("name", "Unknown.tmp")
                base_name = os.path.splitext(full_name)[0]
                expected_sections = meta.get("indexed_sections_count", 0)

                if expected_sections == 0:
                    doc_val = {
                        "file_id": base_name, 
                        "expected_sections": 0, 
                        "actual_indexed_sections": 0,
                        "indexed_tables": 0,
                        "indexed_text_sections": 0,
                        "status": "Match (No expected sections)"
                    }
                    validation_summary["document_validations"].append(doc_val)
                    logger.info(f"No expected sections for '{base_name}', status Match")
                    continue

                documents_for_file = []
                # Search by sp_id first
                for retry in range(max_retries):
                    try:
                        results = search_client.search(search_text="*", filter=f"sp_id eq '{sp_id}'",
                                                       select=["id","content","tables","document_id","sp_id"], top=1000)
                        documents_for_file = list(results)
                        logger.info(f"Found {len(documents_for_file)} documents for sp_id '{sp_id}'")
                        break
                    except HttpResponseError as e:
                        logger.warning(f"Attempt {retry + 1} search by sp_id '{sp_id}': {e}")
                        if retry < max_retries - 1:
                            time.sleep(retry_delay)
                        else:
                            documents_for_file = []
                            break

                # Fallback exact document_id match
                if not documents_for_file:
                    try:
                        results = search_client.search(search_text="*", filter=f"document_id eq '{base_name}'",
                                                       select=["id","content","tables","document_id","sp_id"], top=1000)
                        docs = list(results)
                        if docs:
                            documents_for_file = docs
                            logger.info(f"Fallback documents found by document_id '{base_name}': {len(docs)}")
                    except Exception as e:
                        logger.warning(f"Fallback document_id search failed: {e}")

                # Fallback targeted content search
                if not documents_for_file:
                    try:
                        results = search_client.search(search_text=f"'{base_name}'",
                                                       select=["id","content","tables","document_id","sp_id"], top=1000)
                        filtered_docs = []
                        for d in results:
                            doc_id = d.get("document_id","")
                            content = d.get("content","")
                            if doc_id == base_name or base_name.lower() in content.lower():
                                filtered_docs.append(d)
                        if filtered_docs:
                            documents_for_file = filtered_docs
                            logger.info(f"Fallback content search found {len(filtered_docs)} documents for '{base_name}'")
                    except Exception as e:
                        logger.warning(f"Fallback content search failed: {e}")

                # Debug multi sp_id or doc_id detection
                if documents_for_file:
                    sp_ids_found = set(d.get("sp_id") for d in documents_for_file)
                    doc_ids_found = set(d.get("document_id") for d in documents_for_file)
                    logger.debug(f"File '{base_name}': expected sp_id '{sp_id}', found sp_ids {sp_ids_found}")
                    logger.debug(f"File '{base_name}': found document_ids {doc_ids_found}")
                    if len(sp_ids_found) > 1 or sp_id not in sp_ids_found:
                        logger.warning(f"Multiple or mismatched sp_ids found for '{base_name}': {sp_ids_found}")
                    if len(doc_ids_found) > 1 or base_name not in doc_ids_found:
                        logger.warning(f"Multiple or mismatched document_ids found for '{base_name}': {doc_ids_found}")

                actual_sections = len(documents_for_file)
                indexed_tables = 0
                indexed_text_sections = 0
                for doc in documents_for_file:
                    if doc.get("content") and doc["content"].strip():
                        indexed_text_sections += 1
                    tables = doc.get("tables")
                    if tables:
                        try:
                            tables_parsed = json.loads(tables) if isinstance(tables, str) else tables
                            if isinstance(tables_parsed, list) and tables_parsed:
                                indexed_tables += 1
                        except Exception:
                            if tables and str(tables).strip():
                                indexed_tables += 1

                validation_summary["total_indexed_tables_overall"] += indexed_tables

                # Special handling for recently processed files
                status = "Mismatch"
                if actual_sections == expected_sections:
                    status = "Match"
                elif base_name in recent_file_ids and attempt < max_validation_attempts - 1:
                    # This is a recently processed file and we have more attempts
                    if actual_sections > 0:
                        status = f"Propagating ({actual_sections}/{expected_sections} indexed)"
                    else:
                        status = "Propagating (Not indexed yet)"
                elif actual_sections > expected_sections:
                    status = "Mismatch (Excess Indexed Docs)"
                elif actual_sections < expected_sections:
                    status = "Mismatch (Fewer Indexed Docs)"
                elif actual_sections == 0 and expected_sections > 0:
                    status = "Missing (No Docs Indexed)"
                elif actual_sections > 0 and expected_sections == 0:
                    status = "Partial (Source Missing Expected Count)"

                validation_summary["document_validations"].append({
                    "file_id": base_name,
                    "expected_sections": expected_sections,
                    "actual_indexed_sections": actual_sections,
                    "indexed_tables": indexed_tables,
                    "indexed_text_sections": indexed_text_sections,
                    "status": status
                })
                logger.info(f"Validation for '{base_name}': Expected {expected_sections}, Actual {actual_sections}, Text Sections: {indexed_text_sections}, Status {status}")

            # Compute overall validation status
            errors_present = validation_summary["errors"]
            if not errors_present:
                total_idx = validation_summary["total_indexed_search_documents"]
                total_exp = validation_summary["total_expected_source_sections"]
                
                # Check if any files are still propagating
                propagating_files = any(
                    "Propagating" in doc_val.get("status", "") 
                    for doc_val in validation_summary["document_validations"]
                )
                
                if total_idx == total_exp and not propagating_files:
                    validation_summary["overall_status"] = "Success"
                    logger.info("Validation successful - all documents indexed correctly")
                    break  # Success, exit retry loop
                elif total_idx == 0 and total_exp == 0:
                    validation_summary["overall_status"] = "Success (No Documents Processed/Expected)"
                    logger.info("Validation successful - no documents expected or processed")
                    break  # Success, exit retry loop
                elif propagating_files and attempt < max_validation_attempts - 1:
                    validation_summary["overall_status"] = f"Propagating (Attempt {attempt + 1}/{max_validation_attempts})"
                    logger.info(f"Index still propagating, waiting {validation_delay} seconds before next attempt")
                elif total_idx < total_exp:
                    validation_summary["overall_status"] = "Partial Success (Missing Indexed Docs)"
                elif total_idx > total_exp:
                    validation_summary["overall_status"] = "Partial Success (Excess Indexed Docs)"
                else:
                    validation_summary["overall_status"] = "Inconclusive"
            else:
                validation_summary["overall_status"] = "Failed (See Errors)"

        except ResourceNotFoundError:
            validation_summary["overall_status"] = "Failed"
            validation_summary["errors"].append(f"Index '{index_name}' not found.")
            logger.error(f"Index '{index_name}' not found.")
        except HttpResponseError as e:
            validation_summary["overall_status"] = "Failed"
            validation_summary["errors"].append(f"HTTP error: {e.reason} (Status: {e.status_code})")
            logger.error(f"HTTP error during validation: {e}")
        except Exception as e:
            validation_summary["overall_status"] = "Failed"
            validation_summary["errors"].append(f"Unexpected error: {e}")
            logger.error(f"Unexpected error during validation: {e}")

        # Wait before next attempt if needed
        if (validation_summary["overall_status"].startswith("Propagating") or 
            validation_summary["overall_status"].startswith("Partial Success")) and \
            attempt < max_validation_attempts - 1:
            logger.info(f"Waiting {validation_delay} seconds for index propagation...")
            time.sleep(validation_delay)

    end_time = time.time()
    validation_summary["validation_end_time"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(end_time))
    validation_summary["validation_duration_ms"] = int((end_time - start_time) * 1000)

    return validation_summary