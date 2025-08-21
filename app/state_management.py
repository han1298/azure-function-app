import json
import logging
import time
from typing import Dict, Any, Optional
from app.storage import download_text, upload_text 
from app.config import Config 

logger = logging.getLogger(__name__)

def load_mapping() -> Optional[Dict[str, Any]]:
    """Loads the ID mapping from storage."""
    try:
        txt = download_text(Config.ID_MAPPING_BLOB) 
        if txt:
            return json.loads(txt)
        return {} # Return empty dict for consistency if no mapping file
    except Exception as e:
        logger.warning(f"Failed to load ID mapping: {e}. Starting fresh.", exc_info=True)
        return {} # Return empty dict on error

def save_mapping(mapping: Dict[str, Any]):
    """Saves the ID mapping to storage."""
    try:
        upload_text(Config.ID_MAPPING_BLOB, json.dumps(mapping, indent=2))
    except Exception as e:
        logger.error(f"Failed to save ID mapping: {e}", exc_info=True)

def load_delta_link() -> Optional[str]:
    """Loads the delta link from storage."""
    try:
        txt = download_text(Config.DELTA_TOKEN_BLOB) 
        if txt:
            try:
                j = json.loads(txt)
                return j.get("deltaLink")
            except json.JSONDecodeError:
                # Handle cases where it might be plain text or invalid JSON from older versions
                logger.warning(f"Could not parse delta token JSON. Returning raw text or None. Raw content: {txt[:100]}...")
                return txt.strip()
        return None
    except Exception as e:
        logger.warning(f"Failed to load delta link: {e}. Starting fresh.", exc_info=True)
        return None

def save_delta_link(delta_link: str):
    """Saves the delta link to storage. Includes folder path and timestamp for context."""
    try:
        # FOLDER_PATH now comes from Config
        payload = {"folder": Config.FOLDER_PATH, "timestamp": int(time.time()), "deltaLink": delta_link}
        upload_text(Config.DELTA_TOKEN_BLOB, json.dumps(payload)) 
    except Exception as e:
        logger.error(f"Failed to save delta link: {e}", exc_info=True)

