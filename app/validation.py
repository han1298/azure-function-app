import logging
import json
import re
import os
import base64
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional, Tuple
from azure.search.documents import SearchClient
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import ResourceNotFoundError, HttpResponseError

logger = logging.getLogger(__name__)

def sanitize_id_for_search(key: str) -> str:
    """
    Sanitizes an ID for Azure Search, ensuring it matches the format used
    during document upload.
    """
    if not key:
        return "default_key"
    
    # Replace invalid characters with underscores (matching restructuring.py approach)
    sanitized = re.sub(r'[^a-zA-Z0-9_=-]+', '_', key)
    sanitized = sanitized.strip('_')
    sanitized = re.sub(r'_{2,}', '_', sanitized)
    return sanitized

def is_table_document(doc: Dict[str, Any]) -> bool:
    """
    Determines if a document contains table data.
    """
    tables_data = doc.get("tables")
    if not tables_data:
        return False
    
    # Handle different table data formats
    if isinstance(tables_data, str):
        try:
            parsed_tables = json.loads(tables_data)
            return bool(parsed_tables) and parsed_tables != "null" and parsed_tables != "[]"
        except (json.JSONDecodeError, TypeError):
            return tables_data not in ["null", "[]", ""] and len(tables_data.strip()) > 2
    elif isinstance(tables_data, (list, dict)):
        return bool(tables_data)
    
    return False

def validate_document_batch(
    search_client: SearchClient,
    sp_ids: List[str],
    id_mapping: Dict[str, Dict[str, Any]]
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """
    Validate a batch of documents to reduce API calls.
    """
    document_validations = []
    errors = []
    
    if not sp_ids:
        return document_validations, errors
    
    # Create a filter for multiple sp_ids to reduce API calls
    sp_ids_filter = " or ".join([f"sp_id eq '{sp_id}'" for sp_id in sp_ids])
    
    try:
        # Search for all documents that match any of the sp_ids in the batch
        results = search_client.search(
            search_text="*",
            filter=sp_ids_filter,
            select="id, document_id, sp_id, section_title, tables, content",
            include_total_count=False
        )
        
        # Group results by sp_id
        results_by_sp_id = {}
        for doc in results:
            sp_id = doc.get("sp_id")
            if sp_id:
                if sp_id not in results_by_sp_id:
                    results_by_sp_id[sp_id] = []
                results_by_sp_id[sp_id].append(doc)
        
        # Validate each sp_id in the batch
        for sp_id in sp_ids:
            file_info = id_mapping.get(sp_id, {})
            expected_sections = file_info.get("indexed_sections_count", 0)
            file_name = file_info.get("name", "Unknown")
            
            docs_for_sp_id = results_by_sp_id.get(sp_id, [])
            actual_indexed_sections = len(docs_for_sp_id)
            
            indexed_tables = 0
            indexed_text_sections = 0
            section_ids = []
            content_samples = []
            
            for doc in docs_for_sp_id:
                if is_table_document(doc):
                    indexed_tables += 1
                else:
                    indexed_text_sections += 1
                
                section_ids.append(doc.get("id"))
                
                # Sample content for debugging (first 100 chars)
                content = doc.get("content", "")
                if content and len(content) > 100:
                    content_samples.append(content[:100] + "...")
                elif content:
                    content_samples.append(content)
            
            # Determine validation status
            if actual_indexed_sections == expected_sections and expected_sections > 0:
                validation_status = "Success"
            elif actual_indexed_sections == 0 and expected_sections == 0:
                validation_status = "Skipped (No Content)"
            elif actual_indexed_sections == 0 and expected_sections > 0:
                validation_status = "Missing (No Docs Indexed)"
            elif actual_indexed_sections > 0 and actual_indexed_sections < expected_sections:
                validation_status = "Incomplete"
            elif actual_indexed_sections > expected_sections:
                validation_status = "Unexpected (More than expected)"
            else:
                validation_status = "Unknown"
            
            # Log appropriate level based on status
            if validation_status != "Success":
                logger.warning(f"Validation for '{file_name}': Expected: {expected_sections}, Actual: {actual_indexed_sections}. Tables: {indexed_tables}, Text: {indexed_text_sections} - Status: {validation_status}")
            else:
                logger.info(f"Validation for '{file_name}': Expected: {expected_sections}, Actual: {actual_indexed_sections}. Tables: {indexed_tables}, Text: {indexed_text_sections} - Status: {validation_status}")
            
            document_validations.append({
                "sp_id": sp_id,
                "file_name": file_name,
                "expected_sections": expected_sections,
                "actual_indexed_sections": actual_indexed_sections,
                "indexed_tables": indexed_tables,
                "indexed_text_sections": indexed_text_sections,
                "status": validation_status,
                "section_ids": section_ids[:5],  # Include first 5 section IDs for debugging
                "content_samples": content_samples[:3]  # Include first 3 content samples
            })
            
    except Exception as e:
        error_msg = f"Error validating batch of documents: {e}"
        logger.error(error_msg, exc_info=True)
        errors.append(error_msg)
        # Add failed validations for each document in the batch
        for sp_id in sp_ids:
            file_info = id_mapping.get(sp_id, {})
            document_validations.append({
                "sp_id": sp_id,
                "file_name": file_info.get("name", "Unknown"),
                "expected_sections": file_info.get("indexed_sections_count", 0),
                "actual_indexed_sections": 0,
                "indexed_tables": 0,
                "indexed_text_sections": 0,
                "status": "Failed",
                "section_ids": [],
                "content_samples": []
            })
    
    return document_validations, errors

def validate_indexing(
    id_mapping: Dict[str, Dict[str, Any]],
    search_service: str,
    index_name: str,
    api_key: str,
    batch_size: int = 20
) -> Dict[str, Any]:
    """
    Validates the documents indexed in Azure AI Search against the expected documents
    derived from id_mapping. Provides a detailed per-document validation report.
    """
    start_time = datetime.now(timezone.utc)
    logger.info(f"Starting Azure AI Search validation for {len(id_mapping)} documents at {start_time.isoformat()}.")
    
    validation_summary = {
        "overall_status": "Success",
        "total_indexed_search_documents": 0,
        "total_expected_source_sections": 0,
        "total_indexed_tables_overall": 0,
        "total_indexed_text_sections_overall": 0,
        "validation_start_time_utc": start_time.isoformat(),
        "validation_end_time_utc": None,
        "validation_duration_minutes": 0,
        "document_validations": [],
        "errors": [],
        "index_info": {},
        "performance_metrics": {}
    }
    
    try:
        search_client = SearchClient(
            endpoint=f"https://{search_service}.search.windows.net/",
            index_name=index_name,
            credential=AzureKeyCredential(api_key)
        )
        
        # Get index statistics first
        try:
            stats = search_client.get_index_statistics()
            validation_summary["index_info"] = {
                "document_count": stats.document_count,
                "storage_size": stats.storage_size,
                "vector_index_size": getattr(stats, 'vector_index_size', 'N/A')
            }
            validation_summary["total_indexed_search_documents"] = stats.document_count
            logger.info(f"Index statistics: {stats.document_count} documents, {stats.storage_size} bytes storage")
        except Exception as stats_error:
            logger.warning(f"Could not get index statistics: {stats_error}")
            # Fallback to document count
            validation_summary["total_indexed_search_documents"] = search_client.get_document_count()
        
        # Process documents in batches for better performance
        sp_ids = list(id_mapping.keys())
        total_expected = sum(file_info.get("indexed_sections_count", 0) for file_info in id_mapping.values())
        validation_summary["total_expected_source_sections"] = total_expected
        
        # Process in batches
        for i in range(0, len(sp_ids), batch_size):
            batch_sp_ids = sp_ids[i:i + batch_size]
            logger.info(f"Processing validation batch {i//batch_size + 1}/{(len(sp_ids)-1)//batch_size + 1} with {len(batch_sp_ids)} documents")
            
            batch_validations, batch_errors = validate_document_batch(search_client, batch_sp_ids, id_mapping)
            validation_summary["document_validations"].extend(batch_validations)
            validation_summary["errors"].extend(batch_errors)
        
        # Calculate overall statistics
        total_indexed_tables = sum(v["indexed_tables"] for v in validation_summary["document_validations"])
        total_indexed_text = sum(v["indexed_text_sections"] for v in validation_summary["document_validations"])
        validation_summary["total_indexed_tables_overall"] = total_indexed_tables
        validation_summary["total_indexed_text_sections_overall"] = total_indexed_text
        
        # Determine overall status
        successful_validations = sum(1 for v in validation_summary["document_validations"] if v["status"] == "Success")
        failed_validations = sum(1 for v in validation_summary["document_validations"] if v["status"] in ["Failed", "Missing (No Docs Indexed)"])
        incomplete_validations = sum(1 for v in validation_summary["document_validations"] if v["status"] in ["Incomplete", "Unexpected (More than expected)"])
        
        if failed_validations > 0:
            validation_summary["overall_status"] = "Failed"
        elif incomplete_validations > 0:
            validation_summary["overall_status"] = "Incomplete"
        elif successful_validations == len(id_mapping):
            validation_summary["overall_status"] = "Success"
        else:
            validation_summary["overall_status"] = "Partial Success"
        
        # Add detailed summary statistics
        validation_summary["summary_statistics"] = {
            "total_documents_validated": len(validation_summary["document_validations"]),
            "successful_validations": successful_validations,
            "failed_validations": failed_validations,
            "incomplete_validations": incomplete_validations,
            "skipped_validations": sum(1 for v in validation_summary["document_validations"] if v["status"] == "Skipped (No Content)"),
            "success_rate": f"{(successful_validations / len(validation_summary['document_validations']) * 100):.1f}%" if validation_summary['document_validations'] else "0%"
        }
        
        logger.info(f"Validation completed: {successful_validations} successful, {failed_validations} failed, {incomplete_validations} incomplete")

    except ResourceNotFoundError:
        validation_summary["overall_status"] = "Failed"
        validation_summary["errors"].append(f"Azure AI Search index '{index_name}' not found. Please ensure it exists and is correctly named in config.")
        logger.error(f"Validation failed: Index '{index_name}' not found.")
    except HttpResponseError as e:
        validation_summary["overall_status"] = "Failed"
        validation_summary["errors"].append(f"HTTP Error during Azure AI Search validation: {e.reason} (Status: {e.status_code}). Please check search service endpoint and API key.")
        validation_summary["errors"].append(f"Details: {e.message}")
        logger.error(f"HTTP Error during AI Search validation: {e}", exc_info=True)
    except Exception as e:
        validation_summary["overall_status"] = "Failed"
        validation_summary["errors"].append(f"An unexpected error occurred during Azure AI Search validation: {e}")
        logger.error(f"Unexpected error during AI Search validation: {e}", exc_info=True)
    
    end_time = datetime.now(timezone.utc)
    duration = (end_time - start_time).total_seconds()
    
    validation_summary["validation_end_time_utc"] = end_time.isoformat()
    validation_summary["validation_duration_minutes"] = round(duration / 60, 2)
    validation_summary["validation_duration_seconds"] = round(duration, 2)
    
    # Add performance metrics
    validation_summary["performance_metrics"] = {
        "documents_per_second": round(len(id_mapping) / duration, 2) if duration > 0 else 0,
        "total_api_calls_estimated": (len(id_mapping) + batch_size - 1) // batch_size,
        "average_batch_size": batch_size
    }
    
    logger.info(f"Validation completed in {validation_summary['validation_duration_seconds']} seconds. Overall status: {validation_summary['overall_status']}")
    
    return validation_summary