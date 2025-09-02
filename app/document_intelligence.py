import logging
import os
import json
import time
from typing import Dict, Any, Optional
from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import HttpResponseError, ServiceRequestError
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from app.config import Config

logger = logging.getLogger(__name__)
_document_intelligence_client = None

def _get_document_intelligence_client() -> DocumentIntelligenceClient:
    """Lazily initializes and returns the Azure Document Intelligence client."""
    global _document_intelligence_client
    if _document_intelligence_client is None:
        if not Config.DI_ENDPOINT or not Config.DI_API_KEY:
            logger.error("Document Intelligence endpoint or key is not configured.")
            logger.error(f"DI_ENDPOINT: {Config.DI_ENDPOINT}")
            logger.error(f"DI_API_KEY: {'***' + Config.DI_API_KEY[-4:] if Config.DI_API_KEY else 'None'}")
            return None
        try:
            _document_intelligence_client = DocumentIntelligenceClient(
                endpoint=Config.DI_ENDPOINT,
                credential=AzureKeyCredential(Config.DI_API_KEY)
            )
            logger.info("Azure Document Intelligence client initialized successfully.")
        except Exception as e:
            logger.error(f"Failed to initialize Document Intelligence client: {e}", exc_info=True)
            _document_intelligence_client = None
    return _document_intelligence_client

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=4, max=10),
    retry=retry_if_exception_type((HttpResponseError, ServiceRequestError)),
    before_sleep=lambda retry_state: logger.warning(
        f"Retrying Document Intelligence analysis due to error: {retry_state.outcome.exception()}. "
        f"Attempt {retry_state.attempt_number}/3"
    )
)
def analyze_pdf_and_extract(pdf_bytes: bytes) -> Optional[Dict[str, Any]]:
    """
    Analyzes a PDF and returns the raw Document Intelligence output.
    """
    logger.info(f"Starting Document Intelligence analysis for PDF of size: {len(pdf_bytes)} bytes")
    
    if not pdf_bytes or len(pdf_bytes) < 1000:
        logger.warning(f"File too small or empty: {len(pdf_bytes) if pdf_bytes else 0} bytes. Skipping analysis.")
        return None
        
    di_client = _get_document_intelligence_client()
    if not di_client:
        logger.error("Document Intelligence client not available. Check DI_ENDPOINT and DI_API_KEY configuration.")
        return None
        
    logger.info("Starting Document Intelligence analysis with 10-minute timeout...")
    start_time = time.time()
    
    try:
        logger.debug(f"Making request to Document Intelligence endpoint: {Config.DI_ENDPOINT}")
        logger.debug(f"PDF size: {len(pdf_bytes)} bytes")
        
        poller = di_client.begin_analyze_document(
            "prebuilt-layout", 
            pdf_bytes,
            content_type="application/octet-stream",
        )
        
        logger.info("Document Intelligence analysis started. Waiting for completion...")
        
        di_result = poller.result()
        analysis_time = time.time() - start_time
        
        logger.info(f"✅ Document Intelligence analysis completed successfully in {analysis_time:.2f} seconds.")
        logger.info(f"Analysis result contains {len(di_result.pages) if di_result.pages else 0} pages")
        logger.info(f"Analysis result contains {len(di_result.paragraphs) if di_result.paragraphs else 0} paragraphs")
        logger.info(f"Analysis result contains {len(di_result.tables) if di_result.tables else 0} tables")
        
        return di_result.as_dict()
        
    except HttpResponseError as e:
        analysis_time = time.time() - start_time
        logger.error(f"❌ Azure Document Intelligence API HTTP Error after {analysis_time:.2f} seconds:")
        logger.error(f"   Status Code: {e.status_code}")
        logger.error(f"   Error Message: {e.message}")
        logger.error(f"   Reason: {e.reason}")
        if e.status_code == 400:
            logger.error("   This is a Bad Request error. Possible causes:")
            logger.error("   - Invalid PDF format")
            logger.error("   - PDF is corrupted")
            logger.error("   - PDF is password protected")
        elif e.status_code == 401:
            logger.error("   Unauthorized error. Check your DI_API_KEY.")
        elif e.status_code == 403:
            logger.error("   Forbidden error. Check your subscription and permissions.")
        elif e.status_code == 404:
            logger.error("   Not Found error. Check your DI_ENDPOINT URL.")
        elif e.status_code == 429:
            logger.error("   Rate limit exceeded. Too many requests.")
        elif e.status_code == 500:
            logger.error("   Internal server error from Document Intelligence service.")
        elif e.status_code == 503:
            logger.error("   Service temporarily unavailable.")
        logger.error(f"   Full error details: {str(e)}", exc_info=True)
        return None
        
    except ServiceRequestError as e:
        analysis_time = time.time() - start_time
        logger.error(f"❌ Service Request Error after {analysis_time:.2f} seconds (network/connection issue):")
        logger.error(f"   Error: {str(e)}")
        logger.error("   Possible causes:")
        logger.error("   - Network connectivity issue")
        logger.error("   - DNS resolution failure")
        logger.error("   - SSL/TLS handshake failure")
        logger.error("   - Firewall blocking the connection")
        logger.error(f"   Full error details:", exc_info=True)
        return None
        
    except TimeoutError as e:
        analysis_time = time.time() - start_time
        logger.error(f"❌ Timeout Error after {analysis_time:.2f} seconds:")
        logger.error(f"   The Document Intelligence analysis took too long (>600 seconds)")
        logger.error(f"   Error: {str(e)}")
        logger.error("   Possible solutions:")
        logger.error("   - Increase the timeout further")
        logger.error("   - Check if the PDF is extremely complex or large")
        logger.error("   - Contact Azure support for service issues")
        return None
        
    except ConnectionError as e:
        analysis_time = time.time() - start_time
        logger.error(f"❌ Connection Error after {analysis_time:.2f} seconds:")
        logger.error(f"   Error: {str(e)}")
        logger.error("   Network connection was lost during the analysis")
        return None
        
    except Exception as e:
        analysis_time = time.time() - start_time
        logger.error(f"❌ Unexpected Error after {analysis_time:.2f} seconds:")
        logger.error(f"   Error Type: {type(e).__name__}")
        logger.error(f"   Error Message: {str(e)}")
        logger.error("   Full traceback:", exc_info=True)
        
        if "certificate" in str(e).lower():
            logger.error("   SSL certificate issue detected. Check your network configuration.")
        elif "connection" in str(e).lower():
            logger.error("   Connection issue detected. Check network connectivity to Azure services.")
        elif "timeout" in str(e).lower():
            logger.error("   Timeout issue detected. The service may be overloaded.")
            
        return None