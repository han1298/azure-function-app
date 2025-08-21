import logging
import json
import re
import os 
from typing import List, Dict, Any, Optional
from azure.search.documents import SearchClient
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import ResourceNotFoundError, HttpResponseError

logger = logging.getLogger(__name__)

def validate_indexing(
    id_mapping: Dict[str, Dict[str, Any]],
    search_service: str,
    index_name: str,
    api_key: str
) -> Dict[str, Any]:
    """
    Validates the documents indexed in Azure AI Search against the expected documents
    derived from id_mapping. Provides a detailed per-document validation report.
    """
    validation_summary = {
        "overall_status": "Not Run",
        "total_indexed_search_documents": 0,
        "total_expected_source_sections": 0,
        "total_indexed_tables_overall": 0,
        "total_indexed_text_sections_overall": 0,
        "document_validations": [],
        "errors": []
    }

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

        total_indexed_count_in_search = search_client.get_document_count()
        validation_summary["total_indexed_search_documents"] = total_indexed_count_in_search
        logger.info(f"Total documents found in Azure AI Search index '{index_name}': {total_indexed_count_in_search}")

        expected_total_sections = sum(item_data.get("indexed_sections_count", 0) for item_data in id_mapping.values())
        validation_summary["total_expected_source_sections"] = expected_total_sections
        
        # Iterate through id_mapping which is keyed by SharePoint ID
        for sharepoint_item_id, item_data in id_mapping.items():
            original_file_name_full = item_data.get("name", "Unknown File.tmp") 
            original_file_name_base = os.path.splitext(original_file_name_full)[0]

            expected_sections_for_file = item_data.get("indexed_sections_count", 0)
            
            # Sanitize the file name and SharePoint ID to match how section IDs are created in restructuring.py
            sanitized_file_name_for_section_id = original_file_name_base.lower().replace(' ', '_').replace('-', '_')
            sanitized_sp_id = sharepoint_item_id.replace('-', '').lower() # Get the sanitized SP ID
            
            # If no sections are expected for this file, just log and continue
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

            # Construct the expected section IDs exactly as they are formed in restructuring.py
            expected_indexed_document_ids_in_search = [
                f"{sanitized_file_name_for_section_id}_{sanitized_sp_id}_slide-{i + 1}" 
                for i in range(expected_sections_for_file)
            ]
            
            # Build an OData filter to search for all sections belonging to this specific document
            filter_clauses = [f"id eq '{doc_id}'" for doc_id in expected_indexed_document_ids_in_search]
            combined_filter = " or ".join(filter_clauses)
            
            documents_for_file = []
            try:
                # Query Azure AI Search using the constructed filter
                search_results = search_client.search(
                    search_text="*", # Use wildcard to get all documents matching filter
                    filter=combined_filter, 
                    select=["id", "content", "tables", "slide_number"] # Select relevant fields
                )
                documents_for_file = list(search_results)
                
            except HttpResponseError as e:
                logger.error(f"HTTP Error during AI Search validation for '{original_file_name_base}': {e.reason} (Status: {e.status_code}). Filter used: {combined_filter}", exc_info=True)
                doc_validation_result = {
                    "file_id": original_file_name_base,
                    "expected_sections": expected_sections_for_file,
                    "actual_indexed_sections": -1, # Indicate error
                    "indexed_tables": -1,
                    "indexed_text_sections": -1,
                    "status": "Error during search query"
                }
                validation_summary["document_validations"].append(doc_validation_result)
                validation_summary["errors"].append(f"Search query error for {original_file_name_base}: {e.message}")
                continue
            except Exception as e:
                logger.error(f"An unexpected error occurred during search query for '{original_file_name_base}': {e}", exc_info=True)
                doc_validation_result = {
                    "file_id": original_file_name_base,
                    "expected_sections": expected_sections_for_file,
                    "actual_indexed_sections": -1, # Indicate error
                    "indexed_tables": -1,
                    "indexed_text_sections": -1,
                    "status": "Unexpected error during search query"
                }
                validation_summary["document_validations"].append(doc_validation_result)
                validation_summary["errors"].append(f"Unexpected search query error for {original_file_name_base}: {e}")
                continue


            actual_indexed_sections_for_file = len(documents_for_file)
            indexed_tables_for_file = 0
            indexed_text_sections_for_file = 0

            # Count tables and text sections found in the actual indexed documents for this file
            for doc_section in documents_for_file:
                if doc_section.get("content") and doc_section["content"].strip():
                    indexed_text_sections_for_file += 1
                
                if doc_section.get("tables"):
                    try:
                        parsed_tables = json.loads(doc_section["tables"])
                        if isinstance(parsed_tables, list) and len(parsed_tables) > 0:
                            indexed_tables_for_file += 1
                    except json.JSONDecodeError:
                        logger.warning(f"Validation: Could not decode 'tables' for section ID '{doc_section.get('id', 'Unknown')}' of '{original_file_name_base}'. Skipping table count for this section.")
                    except Exception as inner_e:
                        logger.warning(f"Validation: Unexpected error checking 'tables' for section ID '{doc_section.get('id', 'Unknown')}' of '{original_file_name_base}': {inner_e}")

            # Accumulate overall counts for the summary
            validation_summary["total_indexed_tables_overall"] += indexed_tables_for_file
            validation_summary["total_indexed_text_sections_overall"] += indexed_text_sections_for_file

            # Determine the status for the individual document
            status = "Mismatch (Count Difference)"
            if actual_indexed_sections_for_file == expected_sections_for_file:
                status = "Match"
            elif actual_indexed_sections_for_file > 0 and expected_sections_for_file == 0:
                 status = "Partial (Source Missing Expected Count)" 
            elif actual_indexed_sections_for_file == 0 and expected_sections_for_file > 0:
                status = "Missing (No Docs Indexed)" # Crucial for your scenario
            # Added for clarity, though covered by Mismatch (Count Difference)
            elif actual_indexed_sections_for_file > expected_sections_for_file:
                status = "Mismatch (Excess Indexed Docs)"
            elif actual_indexed_sections_for_file < expected_sections_for_file and actual_indexed_sections_for_file > 0:
                status = "Mismatch (Fewer Indexed Docs)"

            doc_validation_result = {
                "file_id": original_file_name_base, # Display the base file name
                "expected_sections": expected_sections_for_file,
                "actual_indexed_sections": actual_indexed_sections_for_file,
                "indexed_tables": indexed_tables_for_file,
                "indexed_text_sections": indexed_text_sections_for_file,
                "status": status
            }
            validation_summary["document_validations"].append(doc_validation_result)
            logger.info(f"Validation for '{original_file_name_base}': Expected sections: {expected_sections_for_file}, Actual indexed: {actual_indexed_sections_for_file}. "
                        f"Indexed Tables: {indexed_tables_for_file}, Indexed Text Sections: {indexed_text_sections_for_file} - Status: {status}")

        # Final overall status determination based on the accumulated results
        if not validation_summary["errors"] and \
           validation_summary["total_indexed_search_documents"] == validation_summary["total_expected_source_sections"] and \
           validation_summary["total_indexed_search_documents"] > 0: # Ensure it's not a 0 == 0 match
            validation_summary["overall_status"] = "Success"
            logger.info("✅ Overall AI Search validation: Indexed document count matches total expected sections.")
        elif validation_summary["total_indexed_search_documents"] == 0 and validation_summary["total_expected_source_sections"] == 0:
            validation_summary["overall_status"] = "Success (No Documents Processed/Expected)"
            logger.info("✅ Overall AI Search validation: No documents processed or expected, counts match.")
        elif validation_summary["errors"]:
            validation_summary["overall_status"] = "Failed (See Errors in Validation Log)"
        elif validation_summary["total_indexed_search_documents"] < validation_summary["total_expected_source_sections"]:
            validation_summary["overall_status"] = "Partial Success (Missing Indexed Docs)"
            logger.warning(f"⚠️ Overall AI Search validation: Indexed documents ({validation_summary['total_indexed_search_documents']}) are fewer than expected ({validation_summary['total_expected_source_sections']}). Check for skipped uploads.")
        elif validation_summary["total_indexed_search_documents"] > validation_summary["total_expected_source_sections"]:
            validation_summary["overall_status"] = "Partial Success (Excess Indexed Docs)"
            logger.warning(f"⚠️ Overall AI Search validation: Indexed documents ({validation_summary['total_indexed_search_documents']}) are more than expected ({validation_summary['total_expected_source_sections']}). This might indicate issues with deletion or ID mapping.")
        else: # Generic fallback for complex scenarios
            validation_summary["overall_status"] = "Inconclusive (Further investigation needed)"
            logger.warning("Overall AI Search validation status is inconclusive. Check logs for details.")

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
    
    return validation_summary