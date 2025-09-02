import os
import json
import logging
from typing import Dict, Any, Optional
from app.config import Config
from app.storage import download_text, upload_text

logger = logging.getLogger(__name__)

def load_mapping() -> Optional[Dict[str, Any]]:
    """
    Loads the ID mapping from blob storage or local file.
    Returns the mapping dictionary or None if it doesn't exist.
    """
    try:
        txt = download_text(Config.AZURE_STORAGE_CONTAINER_SILVER, Config.ID_MAPPING_BLOB)
        if txt:
            logger.info("Successfully loaded ID mapping.")
            return json.loads(txt)
        else:
            logger.info("ID mapping file not found. Starting fresh.")
            return None
    except Exception as e:
        logger.error(f"Failed to load ID mapping: {e}. Starting fresh.")
        return None

def save_mapping(mapping: Dict[str, Any]):
    """
    Saves the ID mapping to blob storage or a local file.
    """
    try:
        upload_text(Config.AZURE_STORAGE_CONTAINER_SILVER, json.dumps(mapping, indent=2), Config.ID_MAPPING_BLOB)
        logger.info("Successfully saved ID mapping.")
    except Exception as e:
        logger.error(f"Failed to save ID mapping: {e}")

def load_delta_link() -> Optional[str]:
    """
    Loads the delta token from blob storage or local file.
    Returns the delta token string or None if it doesn't exist.
    """
    try:
        txt = download_text(Config.AZURE_STORAGE_CONTAINER_SILVER, Config.DELTA_TOKEN_BLOB)
        if txt:
            logger.info("Successfully loaded delta link.")
            return txt
        else:
            logger.info("Delta link file not found. Starting fresh.")
            return None
    except Exception as e:
        logger.error(f"Failed to load delta link: {e}. Starting fresh.")
        return None

def save_delta_link(delta_link: str):
    """
    Saves the new delta token to blob storage or a local file.
    """
    try:
        upload_text(Config.AZURE_STORAGE_CONTAINER_SILVER, delta_link, Config.DELTA_TOKEN_BLOB)
        logger.info("Successfully saved delta link.")
    except Exception as e:
        logger.error(f"Failed to save delta link: {e}")