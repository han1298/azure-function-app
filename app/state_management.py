import json
import time
# Import Config class instead of individual attributes
from app.config import Config
from app.storage import download_text, upload_text # Assuming storage.py is also updated to use Config

def load_mapping():
  """
  Loads the ID mapping from blob storage.
  Returns an empty dictionary if the mapping file does not exist or is invalid.
  """
  txt = download_text(Config.ID_MAPPING_BLOB) # Access ID_MAPPING_BLOB via Config
  if not txt:
    return {}
  try:
    return json.loads(txt)
  except Exception:
    # Log the error if JSON parsing fails, but return empty dict to proceed
    import logging
    logger = logging.getLogger(__name__)
    logger.warning(f"Could not parse ID mapping JSON. Returning empty mapping. Raw content: {txt[:100]}...")
    return {}

def save_mapping(mapping):
  """
  Saves the ID mapping to blob storage.
  """
  upload_text(Config.ID_MAPPING_BLOB, json.dumps(mapping, indent=2)) # Access ID_MAPPING_BLOB via Config

def load_delta_link():
  """
  Loads the delta link (checkpoint for SharePoint sync) from blob storage.
  Returns None if the delta token file does not exist or is invalid.
  """
  txt = download_text(Config.DELTA_TOKEN_BLOB) # Access DELTA_TOKEN_BLOB via Config
  if not txt:
    return None
  try:
    j = json.loads(txt)
    return j.get("deltaLink")
  except Exception:
    # Handle cases where it might be plain text or invalid JSON
    import logging
    logger = logging.getLogger(__name__)
    logger.warning(f"Could not parse delta token JSON. Returning raw text or None. Raw content: {txt[:100]}...")
    return txt.strip() if txt else None

def save_delta_link(link):
  """
  Saves the delta link (checkpoint for SharePoint sync) to blob storage.
  Includes folder path and timestamp for context.
  """
  # Access FOLDER_PATH and DELTA_TOKEN_BLOB via Config
  payload = {"folder": Config.FOLDER_PATH, "timestamp": int(time.time()), "deltaLink": link}
  upload_text(Config.DELTA_TOKEN_BLOB, json.dumps(payload))

