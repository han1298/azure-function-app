import os
import json
import logging
from typing import Optional
from app.config import Config 
from app.clients import azure_clients 

# Initialize logger for this module
logger = logging.getLogger(__name__)

# --- NO MODULE-LEVEL CODE ACCESSING CONFIG OR INITIALIZING CLIENTS HERE ---
# All initialization that relies on Config will now be done within functions
# that are called explicitly from function_app.py after Config is ready.

def initialize_local_storage_dirs():
    """
    Initializes local data directories if LOCAL_MODE is enabled.
    This function MUST be called from function_app.py after Config.validate_all().
    """
    if Config.LOCAL_MODE:
        try:
            # These lines are safely inside this function
            os.makedirs(Config.LOCAL_DATA_DIR, exist_ok=True)
            os.makedirs(Config.LOCAL_OUTPUT_DIR, exist_ok=True)
            logger.info(f"Local data directories initialized: {Config.LOCAL_DATA_DIR}, {Config.LOCAL_OUTPUT_DIR}")
        except Exception as e:
            logger.error(f"Failed to create local data directories: {e}", exc_info=True)

def download_text(file_name: str) -> Optional[str]:
    """Downloads text content from Azure Blob Storage or reads from local file."""
    if Config.LOCAL_MODE:
        file_path = os.path.join(Config.LOCAL_DATA_DIR, file_name)
        if os.path.exists(file_path):
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    logger.info(f"Downloaded (read from local): {file_name}")
                    return f.read()
            except Exception as e:
                logger.error(f"Failed to read local file '{file_path}': {e}", exc_info=True)
                return None
        else:
            logger.warning(f"Local file not found for download: {file_path}")
            return None
    else:
        # Get blob container client from the shared AzureClients instance
        # This will trigger initialization of BlobServiceClient if not already done.
        blob_container_client = azure_clients.get_blob_container_client(Config.AZURE_STORAGE_CONTAINER_NAME)
        if not blob_container_client:
            logger.error("Blob Container Client not initialized. Cannot download text from Azure Blob Storage.")
            return None
        
        try:
            blob_client = blob_container_client.get_blob_client(file_name)
            downloader = blob_client.download_blob()
            text_content = downloader.readall().decode('utf-8')
            logger.info(f"Downloaded from Azure Blob: {file_name}")
            return text_content
        except Exception as e:
            logger.error(f"Failed to download text blob '{file_name}' from Azure Blob Storage: {e}", exc_info=True)
            return None

def upload_text(file_name: str, text: str) -> bool:
    """Uploads text content to Azure Blob Storage or writes to local file."""
    if Config.LOCAL_MODE:
        file_path = os.path.join(Config.LOCAL_DATA_DIR, file_name)
        try:
            os.makedirs(os.path.dirname(file_path), exist_ok=True) # Ensure directory for file exists
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(text)
            logger.info(f"Uploaded (written to local): {file_name}")
            return True
        except Exception as e:
            logger.error(f"Failed to write local file '{file_path}': {e}", exc_info=True)
            return False
    else:
        # Get blob container client from the shared AzureClients instance
        blob_container_client = azure_clients.get_blob_container_client(Config.AZURE_STORAGE_CONTAINER_NAME)
        if not blob_container_client:
            logger.error("Blob Container Client not initialized. Cannot upload text to Azure Blob Storage.")
            return False
        
        try:
            blob_client = blob_container_client.get_blob_client(file_name)
            blob_client.upload_blob(text.encode("utf-8"), overwrite=True)
            logger.info(f"Uploaded to Azure Blob: {file_name}")
            return True
        except Exception as e:
            logger.error(f"Failed to upload text blob '{file_name}' to Azure Blob Storage: {e}", exc_info=True)
            return False

def upload_file(file_name: str, file_path: str) -> bool:
    """Uploads a file from a local path to storage."""
    if Config.LOCAL_MODE:
        target_path = os.path.join(Config.LOCAL_OUTPUT_DIR, file_name) 
        try:
            os.makedirs(os.path.dirname(target_path), exist_ok=True) 
            import shutil
            shutil.copy(file_path, target_path)
            logger.info(f"Uploaded (copied locally): {file_name} to {target_path}")
            return True
        except Exception as e:
            logger.error(f"Failed to copy local file '{file_path}' to '{target_path}': {e}", exc_info=True)
            return False
    else:
        # Get blob container client from the shared AzureClients instance
        blob_container_client = azure_clients.get_blob_container_client(Config.AZURE_STORAGE_CONTAINER_NAME)
        if not blob_container_client:
            logger.error("Blob Container Client not initialized. Cannot upload file to Azure Blob Storage.")
            return False
        
        try:
            blob_client = blob_container_client.get_blob_client(file_name)
            with open(file_path, "rb") as data:
                blob_client.upload_blob(data, overwrite=True)
            logger.info(f"Uploaded file to Azure Blob: {file_name}")
            return True
        except Exception as e:
            logger.error(f"Failed to upload file '{file_name}' from '{file_path}': {e}", exc_info=True)
            return False

def delete_file(file_name: str) -> bool:
    """Deletes a file from storage."""
    if Config.LOCAL_MODE:
        path = os.path.join(Config.LOCAL_OUTPUT_DIR, file_name) 
        if os.path.exists(path):
            try:
                os.remove(path)
                logger.info(f"Deleted local file: {path}")
                return True
            except Exception as e:
                logger.error(f"Failed to delete local file '{path}': {e}", exc_info=True)
                return False
        else:
            logger.warning(f"Local file not found for deletion: {path}")
            return False
    else:
        # Get blob container client from the shared AzureClients instance
        blob_container_client = azure_clients.get_blob_container_client(Config.AZURE_STORAGE_CONTAINER_NAME)
        if not blob_container_client:
            logger.error("Blob Container Client not initialized. Cannot delete file from Azure Blob Storage.")
            return False
        
        try:
            blob_client = blob_container_client.get_blob_client(file_name)
            blob_client.delete_blob()
            logger.info(f"Deleted Azure Blob: {file_name}")
            return True
        except Exception as e:
            logger.error(f"Failed to delete blob '{file_name}': {e}", exc_info=True)
            return False

