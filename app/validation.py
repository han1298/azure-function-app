import logging
import json
import re
import os
import time
from typing import List, Dict, Any, Optional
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
    updated_files: List[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Validates the documents indexed in Azure AI Search against the expected documents
    derived from id_mapping. Provides a detailed per-document validation report.
    Includes information about recently processed files.
    """
    validation_summary = {
        "overall_status": "Not Run",
        "total_indexed_search_documents": 0,
        "total_expected_source_sections": 0,
        "total_indexed_tables_overall": 0,
        "total_indexed_text_sections_overall": 0,
        "recently_processed_files": {
            "new_files": newly_processed_files or [],
            "updated_files": updated_files or [],
            "total_new_files": len(newly_processed_files) if newly_processed_files else 0,
            "total_updated_files": len(updated_files) if updated_files else 0,
            "total_recently_processed": (len(newly_processed_files) if newly_processed_files else 0) + 
                                      (len(updated_files) if updated_files else 0)
        },
        "document_validations": [],
        "orphaned_sp_ids": [],
        "errors": [],
        "validation_start_time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "validation_end_time": None,
        "validation_duration_ms": 0
    }

    start_time = time.time()

    if not all([search_service, index_name, api_key]):
        validation_summary["overall_status"] = "Skipped"
        validation_summary["errors"].append("Azure AI Search configuration (endpoint, index name, or key) is incomplete for validation.")
        logger.warning(validation_summary["errors"][0])
        return validation_summary

    try:
        search_client = SearchClient(
            endpoint=search_service,
            index_name=index_name,
            credential=AzureKeyCredential(api_key)
        )

        # Validate id_mapping entries
        for sharepoint_item_id, item_data in id_mapping.items():
            if not item_data.get("name") or not isinstance(item_data.get("indexed_sections_count", 0), int):
                validation_summary["errors"].append(f"Invalid id_mapping entry for sp_id '{sharepoint_item_id}': Missing name or invalid indexed_sections_count")
                logger.warning(f"Invalid id_mapping entry for sp_id '{sharepoint_item_id}': {item_data}")

        # Retry document count to handle eventual consistency
        max_retries = 3
        retry_delay = 2  # seconds
        total_indexed_count_in_search = 0
        for attempt in range(max_retries):
            try:
                total_indexed_count_in_search = search_client.get_document_count()
                validation_summary["total_indexed_search_documents"] = total_indexed_count_in_search
                logger.info(f"Total documents found in Azure AI Search index '{index_name}': {total_indexed_count_in_search}")
                break
            except HttpResponseError as e:
                logger.warning(f"Attempt {attempt + 1}/{max_retries}: Failed to get document count: {e}")
                if attempt < max_retries - 1:
                    time.sleep(retry_delay)
                else:
                    raise

        # DEBUG: Get sample documents to see actual ID structure
        if total_indexed_count_in_search > 0:
            try:
                sample_docs = list(search_client.search(search_text="*", select=["id", "document_id", "sp_id"], top=3))
                logger.info(f"Sample document IDs in index: {[doc.get('id', 'N/A') for doc in sample_docs]}")
                logger.info(f"Sample document_id fields: {[doc.get('document_id', 'N/A') for doc in sample_docs]}")
                logger.info(f"Sample sp_id fields: {[doc.get('sp_id', 'N/A') for doc in sample_docs]}")
            except Exception as debug_e:
                logger.warning(f"Could not fetch sample documents for debugging: {debug_e}")

        # Calculate expected sections - FIXED: Ensure we're counting all sections properly
        expected_total_sections = 0
        for item_data in id_mapping.values():
            sections_count = item_data.get("indexed_sections_count", 0)
            if isinstance(sections_count, int) and sections_count > 0:
                expected_total_sections += sections_count
        validation_summary["total_expected_source_sections"] = expected_total_sections

        # Check for orphaned documents (sp_ids not in id_mapping)
        try:
            valid_sp_ids = set(id_mapping.keys())
            all_indexed_sp_ids = set()
            search_results = search_client.search(
                search_text="*",
                select="sp_id",
                include_total_count=True
            )
            for result in search_results:
                sp_id = result.get("sp_id")
                if sp_id:
                    all_indexed_sp_ids.add(sp_id)
            orphaned_sp_ids = all_indexed_sp_ids - valid_sp_ids
            if orphaned_sp_ids:
                validation_summary["orphaned_sp_ids"] = list(orphaned_sp_ids)
                logger.warning(f"Found {len(orphaned_sp_ids)} orphaned sp_ids in index: {list(orphaned_sp_ids)}")
        except Exception as e:
            logger.warning(f"Failed to check for orphaned sp_ids: {e}")

        # Validate each file
        for sharepoint_item_id, item_data in id_mapping.items():
            original_file_name_full = item_data.get("name", "Unknown File.tmp")
            original_file_name_base = os.path.splitext(original_file_name_full)[0]
            expected_sections_for_file = item_data.get("indexed_sections_count", 0)
            
            if expected_sections_for_file == 0:
                doc_validation_result = {
                    "file_id": original_file_name_base,
                    "expected_sections": 0,
                    "actual_indexed_sections": 0,
                    "indexed_tables": 0,
                    "indexed_text_sections": 0,
                    "status": "Match (No expected sections)"
                }
                validation_summary["document_validations"].append(doc_validation_result)
                logger.info(f"Validation for '{original_file_name_base}': No expected sections. Status: Match")
                continue
            
            # Primary search strategy: sp_id filter
            documents_for_file = []
            max_search_retries = 3
            for attempt in range(max_search_retries):
                try:
                    search_results = search_client.search(
                        search_text="*",
                        filter=f"sp_id eq '{sharepoint_item_id}'",
                        select=["id", "content", "tables", "slide_number", "document_id", "sp_id"],
                        top=1000
                    )
                    documents_for_file = list(search_results)
                    logger.info(f"Found {len(documents_for_file)} documents for sp_id '{sharepoint_item_id}' using sp_id_filter")
                    break
                except HttpResponseError as e:
                    logger.warning(f"Attempt {attempt + 1}/{max_search_retries}: Search for sp_id '{sharepoint_item_id}' failed: {e}")
                    if attempt < max_search_retries - 1:
                        time.sleep(retry_delay)
                    else:
                        logger.error(f"Failed to search for sp_id '{sharepoint_item_id}' after {max_search_retries} attempts")
                        documents_for_file = []
                        break

            # Fallback strategies if no documents found
            if not documents_for_file:
                search_strategies = [
                    ("document_id_search", f"search.ismatch('{original_file_name_base}', 'document_id')"),
                    ("content_search", f"search.ismatch('{original_file_name_base}', 'content')"),
                    ("broad_search", None)
                ]
                for strategy_name, search_filter in search_strategies:
                    try:
                        if strategy_name == "broad_search":
                            search_results = search_client.search(
                                search_text=original_file_name_base,
                                select=["id", "content", "tables", "slide_number", "document_id", "sp_id"],
                                top=1000
                            )
                        else:
                            search_results = search_client.search(
                                search_text="*",
                                filter=search_filter,
                                select=["id", "content", "tables", "slide_number", "document_id", "sp_id"],
                                top=1000
                            )
                        found_docs = list(search_results)
                        if found_docs:
                            documents_for_file = found_docs
                            logger.info(f"✅ Found {len(found_docs)} documents using {strategy_name}")
                            break
                        else:
                            logger.info(f"❌ No results with {strategy_name}")
                    except Exception as strategy_error:
                        logger.warning(f"Search strategy '{strategy_name}' failed: {strategy_error}")
                        continue

            actual_indexed_sections_for_file = len(documents_for_file)
            indexed_tables_for_file = 0
            indexed_text_sections_for_file = 0

            for doc_section in documents_for_file:
                if doc_section.get("content") and doc_section["content"].strip():
                    indexed_text_sections_for_file += 1
                
                if doc_section.get("tables"):
                    try:
                        tables_data = doc_section["tables"]
                        if isinstance(tables_data, str):
                            parsed_tables = json.loads(tables_data)
                        else:
                            parsed_tables = tables_data
                            
                        if isinstance(parsed_tables, list) and len(parsed_tables) > 0:
                            indexed_tables_for_file += 1
                    except (json.JSONDecodeError, TypeError):
                        if tables_data and tables_data.strip():
                            indexed_tables_for_file += 1
                    except Exception as inner_e:
                        logger.warning(f"Validation: Unexpected error checking 'tables' for document '{doc_section.get('id', 'Unknown')}': {inner_e}")

            validation_summary["total_indexed_tables_overall"] += indexed_tables_for_file
            validation_summary["total_indexed_text_sections_overall"] += indexed_text_sections_for_file

            status = "Mismatch (Count Difference)"
            if actual_indexed_sections_for_file == expected_sections_for_file:
                status = "Match"
            elif actual_indexed_sections_for_file > 0 and expected_sections_for_file == 0:
                status = "Partial (Source Missing Expected Count)"
            elif actual_indexed_sections_for_file == 0 and expected_sections_for_file > 0:
                status = "Missing (No Docs Indexed)"
            elif actual_indexed_sections_for_file > expected_sections_for_file:
                status = "Mismatch (Excess Indexed Docs)"
            elif actual_indexed_sections_for_file < expected_sections_for_file and actual_indexed_sections_for_file > 0:
                status = "Mismatch (Fewer Indexed Docs)"
                
            doc_validation_result = {
                "file_id": original_file_name_base,
                "expected_sections": expected_sections_for_file,
                "actual_indexed_sections": actual_indexed_sections_for_file,
                "indexed_tables": indexed_tables_for_file,
                "indexed_text_sections": indexed_text_sections_for_file,
                "status": status
            }
            validation_summary["document_validations"].append(doc_validation_result)
            logger.info(f"Validation for '{original_file_name_base}': Expected: {expected_sections_for_file}, Actual: {actual_indexed_sections_for_file}. Status: {status}")

        # Overall status calculation
        if not validation_summary["errors"]:
            if validation_summary["total_indexed_search_documents"] == validation_summary["total_expected_source_sections"]:
                validation_summary["overall_status"] = "Success"
                logger.info("✅ Overall AI Search validation: Indexed document count matches total expected sections.")
            elif validation_summary["total_indexed_search_documents"] == 0 and validation_summary["total_expected_source_sections"] == 0:
                validation_summary["overall_status"] = "Success (No Documents Processed/Expected)"
                logger.info("✅ Overall AI Search validation: No documents processed or expected, counts match.")
            elif validation_summary["total_indexed_search_documents"] < validation_summary["total_expected_source_sections"]:
                validation_summary["overall_status"] = "Partial Success (Missing Indexed Docs)"
                logger.warning(f"⚠️ Overall AI Search validation: Indexed documents ({validation_summary['total_indexed_search_documents']}) are fewer than expected ({validation_summary['total_expected_source_sections']}).")
            elif validation_summary["total_indexed_search_documents"] > validation_summary["total_expected_source_sections"]:
                validation_summary["overall_status"] = "Partial Success (Excess Indexed Docs)"
                logger.warning(f"⚠️ Overall AI Search validation: Indexed documents ({validation_summary['total_indexed_search_documents']}) are more than expected ({validation_summary['total_expected_source_sections']}). Orphaned sp_ids: {validation_summary['orphaned_sp_ids']}")
            else:
                validation_summary["overall_status"] = "Inconclusive"
                logger.warning("Overall AI Search validation status is inconclusive.")
        else:
            validation_summary["overall_status"] = "Failed (See Errors in Validation Log)"

    except ResourceNotFoundError:
        validation_summary["overall_status"] = "Failed"
        validation_summary["errors"].append(f"Azure AI Search index '{index_name}' not found. Please ensure it exists and is correctly named in config.")
        logger.error(f"Validation failed: Index '{index_name}' not found.")
    except HttpResponseError as e:
        validation_summary["overall_status"] = "Failed"
        validation_summary["errors"].append(f"HTTP Error during Azure AI Search validation: {e.reason} (Status: {e.status_code}). Please check search service endpoint and API key.")
        logger.error(f"HTTP Error during AI Search validation: {e}", exc_info=True)
    except Exception as e:
        validation_summary["overall_status"] = "Failed"
        validation_summary["errors"].append(f"An unexpected error occurred during Azure AI Search validation: {e}")
        logger.error(f"Unexpected error during AI Search validation: {e}", exc_info=True)
    
    # Add timing information
    end_time = time.time()
    validation_summary["validation_end_time"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(end_time))
    validation_summary["validation_duration_ms"] = int((end_time - start_time) * 1000)
    
    return validation_summary
