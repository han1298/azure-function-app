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
from app.embedding import generate_embeddings_for_restructured_document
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
    """
    Analyzes a PDF document from bytes, restructures the content, and uploads it to Azure Search.
    
    Args:
        pdf_bytes: The byte stream of the PDF file.
        original_file_name: The original name of the PDF file.
        sp_id: The SharePoint ID of the file.
        id_mapping: The dictionary for managing document IDs and versions.

    Returns:
        bool: True if the process was successful, False otherwise.
    """
    logger.info(f"Starting analysis and upload for '{original_file_name}' (SharePoint ID: {sp_id}).")
    try:
        if not Config.DI_ENDPOINT or not Config.DI_API_KEY:
            raise EnvironmentError("Document Intelligence endpoint or key is not configured.")

        di_client = DocumentIntelligenceClient(
            endpoint=Config.DI_ENDPOINT,
            credential=AzureKeyCredential(Config.DI_API_KEY)
        )

        di_output_result = analyze_document_with_retry(di_client, pdf_bytes)
        
        # Step 2: Restructure the data
        restructured_data = restructure_document_to_desired_format(di_output_result, original_file_name)

        if not restructured_data or 'content_sections' not in restructured_data:
            logger.warning(f"No content sections found in restructured data for '{original_file_name}'. Skipping.")
            return False

        # Step 3: Add embeddings to the restructured data
        embedded_data = generate_embeddings_for_restructured_document(restructured_data)

        # Step 4: Upload to Azure Search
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
                "last_modified": datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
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
