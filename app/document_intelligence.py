import logging
import os
import json
import uuid
import requests
from typing import Dict, Any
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


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=4, max=10),
    retry=retry_if_exception_type((HttpResponseError,)),
    before_sleep=lambda retry_state: logger.info(f"Retrying document analysis due to transient error: {retry_state.outcome.exception()}")
)
def analyze_document_with_retry(client, document_bytes):
    
    poller = client.begin_analyze_document("prebuilt-layout", document_bytes)
    return poller.result()


def analyze_pdf_bytes_and_upload(pdf_bytes: bytes, original_file_name: str, sp_id: str, id_mapping: Dict[str, Any]) -> bool:
    logger.info(f"Starting analysis and upload for '{original_file_name}' (SharePoint ID: {sp_id}).")
    try:
        if not Config.DI_ENDPOINT or not Config.DI_API_KEY:
            raise EnvironmentError("Document Intelligence endpoint or key is not configured.")

        di_client = DocumentIntelligenceClient(
            endpoint=Config.DI_ENDPOINT,
            credential=AzureKeyCredential(Config.DI_API_KEY)
        )

        di_output_result = analyze_document_with_retry(di_client, pdf_bytes)
        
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
                            for pt in br_obj.polygon:
                                if hasattr(pt, 'x') and hasattr(pt, 'y'):
                                    polygon_points.append({"x": pt.x, "y": pt.y})
                                else:
                                    logger.warning(f"Skipping unexpected polygon point type ({type(pt)}) for paragraph bounding region. Value: {pt}.")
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
                        }
                        table_dict["cells"].append(cell_dict)
                if t_obj.bounding_regions:
                    for br_obj in t_obj.bounding_regions:
                        polygon_points = []
                        if br_obj.polygon:
                            for pt in br_obj.polygon:
                                if hasattr(pt, 'x') and hasattr(pt, 'y'):
                                    polygon_points.append({"x": pt.x, "y": pt.y})
                                else:
                                    logger.warning(f"Skipping unexpected polygon point type ({type(pt)}) for table bounding region. Value: {pt}.")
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
        
        restructured_data = restructure_document_to_desired_format(di_output_result_dict, original_file_name)

        if not restructured_data or 'content_sections' not in restructured_data or not restructured_data['content_sections']:
            logger.warning(f"No content sections found in restructured data for '{original_file_name}'. Skipping.")
            return False

        embedded_data = generate_embeddings_for_restructured_document(restructured_data)

        embedded_data_for_cosmos = embedded_data.copy()
        embedded_data_for_cosmos['id'] = sp_id

        # FIX: Pass sp_id as a separate argument as expected by the version of embedding.py in your environment
        cosmos_db_save_success = save_embedded_document_to_cosmos_db(embedded_data_for_cosmos, sp_id) 
        if not cosmos_db_save_success:
            logger.error(f"Failed to save embedded document to Cosmos DB for '{original_file_name}'.")

        sections_to_upload = embedded_data.get('content_sections', [])
        if not sections_to_upload:
            logger.warning(f"No sections to upload for '{original_file_name}'.")
            return False

        logger.info(f"Uploading {len(sections_to_upload)} sections for '{original_file_name}' to Azure Search.")
        success = upload_embedded_document_to_search(sections_to_upload)

        if success:
            logger.info(f"Successfully uploaded documents for '{original_file_name}'. Updating ID mapping.")
            id_mapping[sp_id] = {
                "name": original_file_name,
                "id": sp_id,
                "last_modified": datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z'),
                "indexed_sections_count": len(sections_to_upload)
            }
            return True
        else:
            logger.error(f"Failed to upload documents for '{original_file_name}'.")
            return False


    except HttpResponseError as e:
        logger.error(f"Azure Document Intelligence API error for '{original_file_name}': {e}", exc_info=True)
    except Exception as e:
        logger.error(f"An unexpected error occurred during processing '{original_file_name}': {e}", exc_info=True)

    return False
