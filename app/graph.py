import os
import requests
import json
import logging
from typing import Optional, Any, List, Dict 
from msal import ConfidentialClientApplication
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from app.config import Config

logger = logging.getLogger(__name__)

# --- MSAL/Authentication Functions ---

def get_graph_token() -> Optional[str]:
    """
    Acquires an access token for Microsoft Graph API using client credentials.
    
    Returns:
        str: The access token, or None if acquisition fails.
    """
    tenant_id = Config.TENANT_ID
    client_id = Config.CLIENT_ID
    client_secret = Config.CLIENT_SECRET
    try:
        app = ConfidentialClientApplication(
            client_id,
            authority=f"https://login.microsoftonline.com/{tenant_id}",
            client_credential=client_secret
        )
        # The .default scope is a dynamic value for client credentials flow
        res = app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
        if "access_token" in res:
            logger.info("Successfully acquired Microsoft Graph token.")
            return res["access_token"]
        else:
            logger.error(f"Failed to acquire Graph token: {res.get('error_description', res.get('error'))}")
            return None
    except Exception as e:
        logger.error(f"Error acquiring Graph token: {e}", exc_info=True)
        return None

# --- SharePoint/Graph API Utility Functions ---

def get_sharepoint_site_id(graph_token: str) -> Optional[str]:
    """
    Retrieves the SharePoint site ID using the site's hostname and path.

    Args:
        graph_token (str): The access token for Microsoft Graph API.

    Returns:
        str: The SharePoint site ID, or None if not found.
    """
    url = f"https://graph.microsoft.com/v1.0/sites/{Config.SITE_HOSTNAME}:{Config.SITE_PATH}"
    headers = {"Authorization": f"Bearer {graph_token}"}
    try:
        resp = requests.get(url, headers=headers, timeout=Config.HTTP_TIMEOUT)
        resp.raise_for_status()
        site_info = resp.json()
        site_id = site_info.get('id')
        if site_id:
            logger.info(f"Successfully retrieved SharePoint site ID: {site_id}")
            return site_id
        else:
            logger.error("Site ID not found in the response from Graph API.")
            return None
    except requests.exceptions.HTTPError as http_err:
        logger.error(f"HTTP error occurred while getting site ID: {http_err.response.status_code} - {http_err.response.text}", exc_info=True)
    except Exception as e:
        logger.error(f"An unexpected error occurred while getting site ID: {e}", exc_info=True)
    return None

def get_delta_changes_for_folder(delta_url: str, graph_token: str) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]], Optional[str], Optional[str]]:
    """
    Fetches a single page of delta changes for a specific SharePoint folder.

    Args:
        delta_url (str): The delta URL to fetch changes from (can be initial or @odata.nextLink).
        graph_token (str): The access token for Microsoft Graph API.

    Returns:
        tuple: (list of changed items on this page, list of deleted items on this page,
                @odata.nextLink for next page, @odata.deltaLink for next full sync)
        Returns empty lists and None for links on error.
    """
    headers = {"Authorization": f"Bearer {graph_token}"}
    page_changes = []
    page_deletions = []
    next_link = None
    delta_link = None # This will be the delta_checkpoint

    try:
        logger.info(f"Fetching changes from {delta_url}...")
        response = requests.get(delta_url, headers=headers, timeout=Config.HTTP_TIMEOUT)
        response.raise_for_status()
        data = response.json()
        
        for item in data.get('value', []):
            if item.get('deleted') is not None or '@removed' in item:
                page_deletions.append(item)
            else:
                page_changes.append(item)

        next_link = data.get('@odata.nextLink') # For pagination within the current delta session
        delta_link = data.get('@odata.deltaLink') # The final delta link to save for the *next* sync

        logger.info(f"Fetched {len(page_changes)} changes and {len(page_deletions)} deletions from current page.")
        if next_link:
            logger.info(f"Next page link available: {next_link}")
        if delta_link:
            logger.info(f"Delta link (checkpoint) for this fetch: {delta_link}")

        return page_changes, page_deletions, next_link, delta_link

    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching delta changes from '{delta_url}': {e}", exc_info=True)
        return [], [], None, None # Return empty lists and None on error

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=4, max=10),
    retry=retry_if_exception_type(requests.exceptions.RequestException)
)
def download_item_as_pdf_bytes(site_id: str, item_id: str, graph_token: str) -> Optional[bytes]:
    """
    Downloads a SharePoint drive item's content as a PDF.

    Args:
        site_id (str): The SharePoint site ID.
        item_id (str): The ID of the drive item (file) to download.
        graph_token (str): The access token for Microsoft Graph API.

    Returns:
        bytes: The content of the file as PDF bytes, or None if download fails.

    Raises:
        requests.exceptions.RequestException: If the download fails after retries.
    """
    url = f"https://graph.microsoft.com/v1.0/sites/{site_id}/drive/items/{item_id}/content?format=pdf"
    headers = {"Authorization": f"Bearer {graph_token}"}
    try:
        timeout = getattr(Config, 'HTTP_TIMEOUT', 300)
        logger.debug(f"Downloading PDF from {url} with timeout {timeout}s")
        resp = requests.get(url, headers=headers, stream=True, timeout=timeout)
        resp.raise_for_status()
        
        content = b""
        for chunk in resp.iter_content(chunk_size=8192):
            content += chunk
        logger.info(f"Successfully downloaded PDF (size: {len(content)} bytes).")
        return content
    except requests.exceptions.RequestException as e:
        logger.error(f"An error occurred while downloading file {item_id}: {e}", exc_info=True)
        return None 
