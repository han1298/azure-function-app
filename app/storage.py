import os
import logging
from typing import Optional
from azure.storage.blob import BlobServiceClient
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from app.config import Config

logger = logging.getLogger(__name__)

def _get_blob_service_client() -> Optional[BlobServiceClient]:
    """
    Lazily initializes and returns the Azure Blob Service Client.
    Returns None if the connection string is not configured.
    """
    if not Config.AZURE_STORAGE_CONNECTION_STRING:
        logger.error("Azure Storage connection string is not configured.")
        return None
    try:
        return BlobServiceClient.from_connection_string(
            Config.AZURE_STORAGE_CONNECTION_STRING
        )
    except ValueError as e:
        logger.error(f"Invalid Azure Storage connection string: {e}", exc_info=True)
        return None
    except Exception as e:
        logger.error(f"Error initializing BlobServiceClient: {e}", exc_info=True)
        return None

def create_container(container_name: str) -> bool:
    """
    Creates an Azure Blob Storage container if it doesn't already exist.
    """
    if Config.LOCAL_MODE:
        logger.info("Local mode is enabled. Skipping Azure container creation.")
        return True
    
    client = _get_blob_service_client()
    if not client:
        return False
    
    try:
        client.create_container(container_name)
        logger.info(f"Container '{container_name}' created successfully.")
        return True
    except ResourceExistsError:
        logger.info(f"Container '{container_name}' already exists.")
        return True
    except Exception as e:
        logger.error(f"Failed to create container '{container_name}': {e}", exc_info=True)
        return False

def upload_file_from_bytes(container_name: str, file_bytes: bytes, blob_name: str) -> bool:
    """
    Uploads bytes to a blob in the specified container.
    """
    if Config.LOCAL_MODE:
        local_path = os.path.join(Config.LOCAL_DATA_DIR, container_name, blob_name)
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        try:
            with open(local_path, "wb") as f:
                f.write(file_bytes)
            logger.info(f"Successfully saved file to local path: {local_path}")
            return True
        except Exception as e:
            logger.error(f"Failed to save file locally: {e}", exc_info=True)
            return False

    client = _get_blob_service_client()
    if not client:
        return False
    
    try:
        blob_client = client.get_blob_client(container=container_name, blob=blob_name)
        blob_client.upload_blob(file_bytes, overwrite=True)
        logger.info(f"Successfully uploaded '{blob_name}' to container '{container_name}'.")
        return True
    except Exception as e:
        logger.error(f"Failed to upload '{blob_name}': {e}", exc_info=True)
        return False

def upload_text(container_name: str, text_content: str, blob_name: str) -> bool:
    """
    Uploads a string to a blob in the specified container.
    """
    if Config.LOCAL_MODE:
        local_path = os.path.join(Config.LOCAL_DATA_DIR, container_name, blob_name)
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        try:
            with open(local_path, "w", encoding="utf-8") as f:
                f.write(text_content)
            logger.info(f"Successfully saved text to local path: {local_path}")
            return True
        except Exception as e:
            logger.error(f"Failed to save text locally: {e}", exc_info=True)
            return False

    client = _get_blob_service_client()
    if not client:
        return False
        
    try:
        blob_client = client.get_blob_client(container=container_name, blob=blob_name)
        blob_client.upload_blob(text_content, overwrite=True, encoding='utf-8')
        logger.info(f"Successfully uploaded text blob '{blob_name}' to container '{container_name}'.")
        return True
    except Exception as e:
        logger.error(f"Failed to upload text blob '{blob_name}': {e}", exc_info=True)
        return False

def download_text(container_name: str, blob_name: str) -> Optional[str]:
    """
    Downloads the content of a text blob and returns it as a string.
    """
    if Config.LOCAL_MODE:
        local_path = os.path.join(Config.LOCAL_DATA_DIR, container_name, blob_name)
        if not os.path.exists(local_path):
            logger.info(f"Local file not found at: {local_path}")
            return None
        try:
            with open(local_path, "r", encoding="utf-8") as f:
                return f.read()
        except Exception as e:
            logger.error(f"Failed to read local file: {e}", exc_info=True)
            return None

    client = _get_blob_service_client()
    if not client:
        return None
    
    try:
        blob_client = client.get_blob_client(container=container_name, blob=blob_name)
        # Check if blob exists before attempting to download
        if not blob_client.exists():
            logger.info(f"Blob '{blob_name}' not found in container '{container_name}'.")
            return None

        data = blob_client.download_blob()
        return data.readall().decode('utf-8')
    except ResourceNotFoundError:
        logger.info(f"Blob '{blob_name}' not found in container '{container_name}'.")
        return None
    except Exception as e:
        logger.error(f"Failed to download text blob '{blob_name}': {e}", exc_info=True)
        return None

def delete_file(blob_name: str, container_name: str = Config.AZURE_STORAGE_CONTAINER_SILVER) -> bool:
    """
    Deletes a blob from the specified container.
    """
    if Config.LOCAL_MODE:
        logger.info(f"Local mode is enabled. Skipping Azure Blob '{blob_name}' deletion.")
        return True
        
    client = _get_blob_service_client()
    if not client:
        return False

    try:
        blob_client = client.get_blob_client(container=container_name, blob=blob_name)
        blob_client.delete_blob()
        logger.info(f"Successfully deleted blob '{blob_name}' from container '{container_name}'.")
        return True
    except ResourceNotFoundError:
        logger.warning(f"Blob '{blob_name}' not found in container '{container_name}'. It may have already been deleted.")
        return True # Treat as a success since the goal is for the blob not to exist
    except Exception as e:
        logger.error(f"Failed to delete blob '{blob_name}': {e}", exc_info=True)
        return False

def initialize_local_storage_dirs():
    """
    Initializes local directories for data and output if in local mode.
    """
    if not Config.LOCAL_MODE:
        logger.info("Not in local mode. Skipping local directory initialization.")
        return

    try:
        if not os.path.exists(Config.LOCAL_DATA_DIR):
            os.makedirs(Config.LOCAL_DATA_DIR)
            logger.info(f"Created local data directory: {Config.LOCAL_DATA_DIR}")

        if not os.path.exists(Config.LOCAL_OUTPUT_DIR):
            os.makedirs(Config.LOCAL_OUTPUT_DIR)
            logger.info(f"Created local output directory: {Config.LOCAL_OUTPUT_DIR}")

        # Ensure the bronze, silver, and gold directories exist as subdirectories
        for container in [Config.BRONZE_CONTAINER_NAME, Config.SILVER_CONTAINER_NAME, Config.GOLD_CONTAINER_NAME]:
            container_path = os.path.join(Config.LOCAL_DATA_DIR, container)
            if not os.path.exists(container_path):
                os.makedirs(container_path)
                logger.info(f"Created local container directory: {container_path}")
                
        logger.info("Local storage directories initialized.")
    except Exception as e:
        logger.error(f"Failed to initialize local storage directories: {e}", exc_info=True)