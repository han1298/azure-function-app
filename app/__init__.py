import logging
import json
import os
from openai import AzureOpenAI
from app.config import Config
from app.embedding import generate_embeddings_for_restructured_document as add_embeddings_to_restructured_data # Corrected import

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def get_restructurer():
    """
    Returns an instance of MathsDocumentRestructurer.
    """
    try:
        from app.restructuring import MathsDocumentRestructurer
        return MathsDocumentRestructurer()
    except ImportError as e:
        logger.error(f"Failed to import MathsDocumentRestructurer: {e}")
        raise

def main_document_processing(blob_path: str):
    """
    Main function to orchestrate the processing of a single document from blob storage.
    Note: This function appears to be part of a legacy pipeline.
    """
    try:
        logger.info(f"Starting processing for blob: {blob_path}")

        endpoint = Config.DI_ENDPOINT
        key = Config.DI_API_KEY
        if not endpoint or not key:
            raise ValueError("DI_ENDPOINT and DI_API_KEY must be set.")
            
        di_output_result = None
        # Placeholder for fetching DI output from blob storage
        
        if not di_output_result:
            logger.error("Invalid or empty DI output.")
            return

        file_name = os.path.basename(blob_path).replace('_analysis.json', '.pdf')
        restructurer = get_restructurer()
        restructured_data = restructurer.restructure_maths_lesson(di_output_result, file_name)
        embedded_data = add_embeddings_to_restructured_data(restructured_data)
        
        output_json = os.path.join(Config.LOCAL_OUTPUT_DIR, "cosmos_output.json")
        with open(output_json, "w", encoding="utf-8") as f:
            json.dump(embedded_data, f, indent=2)
        logger.info(f"Stored {len(embedded_data)} sections to {output_json}")

    except Exception as e:
        logger.error(f"Processing failed for {blob_path}: {e}", exc_info=True)
        raise

__all__ = [
    'Config',
    'main_document_processing'
]