import os
import json
import logging
import azure.functions as func
from azure.core.exceptions import ResourceNotFoundError

# Corrected imports
from app.indexing import create_or_update_search_index, upload_embedded_document_to_search, validate_index_count
from app.embedding import generate_embeddings_for_restructured_document
from app.storage import download_text
from app.clients import azure_clients
from app.config import Config

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

RESTRUCTURED_JSON_CONTAINER_OR_LOCAL_FOLDER = Config.AZURE_STORAGE_CONTAINER_NAME if not Config.LOCAL_MODE else os.path.join(Config.LOCAL_OUTPUT_DIR, "restructured_jsons")

# Define the timer-triggered function
@func.timer_trigger(schedule="0 */5 * * * *")
def timer_main(mytimer: func.TimerRequest):
    logger.info("Running indexing job from timer trigger...")
    try:
        Config.validate_all()
        create_or_update_search_index()

        container_client = azure_clients.blob_service_client.get_container_client(RESTRUCTURED_JSON_CONTAINER_OR_LOCAL_FOLDER)
        restructured_data_blobs = [blob.name for blob in container_client.list_blobs() if blob.name.endswith('_restructured.json')]
        
        if not restructured_data_blobs:
            logger.warning("No restructured JSON blobs found to index.")
            return

        for blob_name in restructured_data_blobs:
            logger.info(f"Processing restructured JSON blob: {blob_name}")
            try:
                blob_content = download_text(blob_name) 
                if blob_content:
                    restructured_data = json.loads(blob_content)
                    if restructured_data:
                        embedded_data = generate_embeddings_for_restructured_document(restructured_data)
                        success_count = upload_embedded_document_to_search(embedded_data.get("content_sections", []))
                        logger.info(f"Processed blob '{blob_name}'. Indexed {success_count} sections.")
                    else:
                        logger.warning(f"No restructured data in blob '{blob_name}'. Skipping.")
                else:
                    logger.warning(f"Could not download content for blob '{blob_name}'. Skipping.")
            except Exception as e:
                logger.error(f"An error occurred while processing blob '{blob_name}': {e}", exc_info=True)

        validate_index_count()

    except Exception as e:
        logger.error(f"An error occurred during overall indexing orchestration: {e}", exc_info=True)


if __name__ == "__main__":
    # This block is for local execution and testing.
    pass