import logging
import os
import json
import uuid
import requests
from typing import Dict, Any, List
from tenacity import retry, wait_exponential, stop_after_attempt, retry_if_exception_type
from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import HttpResponseError
from datetime import datetime, timezone
from app.config import Config
from app.embedding import generate_embeddings_for_restructured_document, save_embedded_document_to_cosmos_db
from app.indexing import upload_embedded_document_to_search
from app.restructuring import restructure_document_to_desired_format


logger = logging.getLogger(__name__)

# Document Intelligence client (initialized lazily)
_document_intelligence_client = None

def _get_document_intelligence_client() -> DocumentIntelligenceClient:
    """Lazily initializes and returns the Azure Document Intelligence client."""
    global _document_intelligence_client
    if _document_intelligence_client is None:
        if not Config.DI_ENDPOINT or not Config.DI_API_KEY:
            raise EnvironmentError("Document Intelligence endpoint or key is not configured.")
        try:
            _document_intelligence_client = DocumentIntelligenceClient(
                endpoint=Config.DI_ENDPOINT,
                credential=AzureKeyCredential(Config.DI_API_KEY)
            )
            logger.info("Azure Document Intelligence client initialized.")
        except Exception as e:
            logger.error(f"Failed to initialize Azure Document Intelligence client: {e}", exc_info=True)
            raise # Re-raise to propagate initialization failure
    return _document_intelligence_client


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=4, max=10),
    retry=retry_if_exception_type((HttpResponseError,)),
    before_sleep=lambda retry_state: logger.info(f"Retrying document analysis due to transient error: {retry_state.outcome.exception()}")
)
def analyze_document_with_retry(client, document_bytes):
    """
    Analyzes document bytes with retry logic using the Document Intelligence client.
    """
    poller = client.begin_analyze_document("prebuilt-layout", document_bytes)
    return poller.result()


def analyze_pdf_bytes_and_upload(pdf_bytes: bytes, original_file_name: str, sp_id: str, id_mapping: Dict[str, Any]) -> bool:
    """
    Orchestrates the analysis of PDF bytes using Document Intelligence,
    restructuring the output, generating embeddings, optionally saving to Cosmos DB,
    and uploading to Azure AI Search. Updates the id_mapping upon success.

    Args:
        pdf_bytes (bytes): The content of the PDF file.
        original_file_name (str): The original name of the PDF file (e.g., 'my_doc.pptx').
        sp_id (str): The SharePoint ID of the document, used for unique identification.
        id_mapping (Dict[str, Any]): The dictionary tracking processed documents.

    Returns:
        bool: True if processing and upload were successful, False otherwise.
    """
    logger.info(f"Starting analysis and processing for '{original_file_name}' (SharePoint ID: {sp_id}).")

    di_client = _get_document_intelligence_client()
    if not di_client:
        logger.error(f"Document Intelligence client not available for '{original_file_name}'. Skipping.")
        return False

    try:
        # Step 1: Analyze the document using Document Intelligence
        logger.info(f"Analyzing document '{original_file_name}' with Document Intelligence...")
        di_output_result = analyze_document_with_retry(di_client, pdf_bytes)

        logger.info(f"Successfully analyzed document '{original_file_name}'.")
        
        # Convert SDK model output to a dictionary for easier consumption by restructuring.py
        di_output_result_dict = {
            "paragraphs": [],
            "tables": [],
            "pages": [],
        }

        if di_output_result.paragraphs:
            for p_obj in di_output_result.paragraphs:
                paragraph_dict = {
                    "content": p_obj.content,
                    "role": p_obj.role,
                    "boundingRegions": []
                }
                if p_obj.bounding_regions:
                    for br_obj in p_obj.bounding_regions:
                        polygon_points = []
                        if br_obj.polygon:
                            # Handle polygon points as flat list of floats or as Point objects
                            # DocumentIntelligenceClient usually returns List[Point], where Point has x, y.
                            # However, if it returns a flat list of floats (e.g., [x1, y1, x2, y2, ...]), we need to pair them up.
                            if all(isinstance(p, (float, int)) for p in br_obj.polygon):
                                for i in range(0, len(br_obj.polygon), 2):
                                    if i + 1 < len(br_obj.polygon):
                                        polygon_points.append({"x": br_obj.polygon[i], "y": br_obj.polygon[i+1]})
                                    else:
                                        logger.warning(f"Skipping odd-numbered polygon point for paragraph bounding region: {br_obj.polygon[i]}.")
                            else:
                                # Assume it's a list of Point objects (or similar)
                                for pt in br_obj.polygon:
                                    if hasattr(pt, 'x') and hasattr(pt, 'y'):
                                        polygon_points.append({"x": pt.x, "y": pt.y})
                                    else:
                                        logger.warning(f"Skipping malformed polygon point type ({type(pt)}) for paragraph bounding region. Value: {pt}.")
                        br_dict = {
                            "pageNumber": br_obj.page_number,
                            "polygon": polygon_points
                        }
                        paragraph_dict["boundingRegions"].append(br_dict)
                di_output_result_dict["paragraphs"].append(paragraph_dict)

        if di_output_result.tables:
            for t_obj in di_output_result.tables:
                table_dict = {
                    "cells": [], 
                    "boundingRegions": []
                }
                if t_obj.cells:
                    for cell_obj in t_obj.cells:
                        cell_dict = {
                            "content": cell_obj.content,
                            "row_index": cell_obj.row_index,
                            "column_index": cell_obj.column_index,
                            # Add other relevant cell properties if needed (e.g., bounding_regions)
                        }
                        table_dict["cells"].append(cell_dict)
                if t_obj.bounding_regions:
                    for br_obj in t_obj.bounding_regions:
                        polygon_points = []
                        if br_obj.polygon:
                            # Handle polygon points as flat list of floats or as Point objects
                            if all(isinstance(p, (float, int)) for p in br_obj.polygon):
                                for i in range(0, len(br_obj.polygon), 2):
                                    if i + 1 < len(br_obj.polygon):
                                        polygon_points.append({"x": br_obj.polygon[i], "y": br_obj.polygon[i+1]})
                                    else:
                                        logger.warning(f"Skipping odd-numbered polygon point for table bounding region: {br_obj.polygon[i]}.")
                            else:
                                for pt in br_obj.polygon:
                                    if hasattr(pt, 'x') and hasattr(pt, 'y'):
                                        polygon_points.append({"x": pt.x, "y": pt.y})
                                    else:
                                        logger.warning(f"Skipping malformed polygon point type ({type(pt)}) for table bounding region. Value: {pt}.")
                        br_dict = {
                            "pageNumber": br_obj.page_number,
                            "polygon": polygon_points
                        }
                        table_dict["boundingRegions"].append(br_dict)
                di_output_result_dict["tables"].append(table_dict)

        if di_output_result.pages:
            for page_obj in di_output_result.pages:
                page_dict = {
                    "page_number": page_obj.page_number,
                    "width": page_obj.width,
                    "height": page_obj.height,
                    "unit": page_obj.unit,
                }
                di_output_result_dict["pages"].append(page_dict)
        
        # Step 2: Restructure the data to the desired format
        # Pass sp_id to restructure_document_to_desired_format
        restructured_data = restructure_document_to_desired_format(di_output_result_dict, original_file_name, sp_id)
        if not restructured_data or not restructured_data.get('content_sections'):
            logger.warning(f"No content sections extracted after restructuring for '{original_file_name}'. Skipping.")
            return False

        # Step 3: Add embeddings to the restructured data
        embedded_data = generate_embeddings_for_restructured_document(restructured_data)
        if not embedded_data:
            logger.warning(f"Failed to generate embeddings for '{original_file_name}'. Skipping further processing.")
            return False

        # Step 4: Optional Save the full restructured document with embeddings to Cosmos DB
        cosmos_db_save_attempted = False
        if Config.COSMOS_DB_ENDPOINT and Config.COSMOS_DB_KEY and \
           Config.COSMOS_DB_DATABASE_ID and Config.COSMOS_DB_CONTAINER_ID:
            cosmos_db_save_attempted = True
            logger.info(f"Cosmos DB fully configured. Attempting to save full document for '{original_file_name}' to Cosmos DB.")
            cosmos_db_save_success = save_embedded_document_to_cosmos_db(embedded_data, sp_id) 
            if not cosmos_db_save_success:
                logger.error(f"Failed to save full document for '{original_file_name}' to Cosmos DB. This will not stop AI Search indexing.")
            else:
                logger.info(f"Successfully saved document to Cosmos DB for '{original_file_name}'.")
        else:
            logger.info("Cosmos DB configuration is incomplete or missing. Skipping Cosmos DB save for this document.")

        # Step 5: Upload to Azure Search
        sections_to_upload = embedded_data.get('content_sections', [])
        if not sections_to_upload:
            logger.warning(f"No sections with embeddings to upload for '{original_file_name}' to Azure AI Search.")
            return False

        logger.info(f"Uploading {len(sections_to_upload)} sections for '{original_file_name}' to Azure AI Search.")
        search_upload_success = upload_embedded_document_to_search(sections_to_upload)

        if search_upload_success:
            logger.info(f"Successfully uploaded documents for '{original_file_name}' to Azure AI Search. Updating ID mapping.")
            id_mapping[sp_id] = {
                "name": original_file_name,
                "id": sp_id,
                "last_modified": datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z'),
                "indexed_sections_count": len(sections_to_upload) # Store the actual count of indexed sections
            }
            return True
        else:
            logger.error(f"Failed to upload documents for '{original_file_name}'.")
            return False


    except HttpResponseError as e:
        logger.error(f"Azure Document Intelligence API error for '{original_file_name}': {e}", exc_info=True)
        return False
    except Exception as e:
        logger.error(f"An unexpected error occurred during processing of '{original_file_name}': {e}", exc_info=True)
        return False
