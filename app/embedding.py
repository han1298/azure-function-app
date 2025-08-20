import logging
import json
import re
from typing import List, Dict, Any, Optional
from openai import AzureOpenAI
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from app.config import Config
from app.clients import azure_clients # Import AzureClients for Cosmos DB

logger = logging.getLogger(__name__)

# Azure OpenAI client (initialized lazily)
_azure_openai_client = None

def _get_azure_openai_client() -> Optional[AzureOpenAI]:
    """Lazily initializes and returns the Azure OpenAI client."""
    global _azure_openai_client
    if _azure_openai_client is None:
        # Validate required configuration
        required_configs = {
            "AZURE_OPENAI_ENDPOINT": Config.AZURE_OPENAI_ENDPOINT,
            "AZURE_OPENAI_API_KEY": Config.AZURE_OPENAI_API_KEY,
            "AZURE_OPENAI_API_VERSION": Config.AZURE_OPENAI_API_VERSION,
            "AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME": Config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME
        }
        missing_configs = [key for key, value in required_configs.items() if not value or (isinstance(value, str) and not value.strip())]
        if missing_configs:
            logger.error(f"Missing or empty Azure OpenAI configuration: {', '.join(missing_configs)}")
            raise EnvironmentError(f"Missing Azure OpenAI configuration: {', '.join(missing_configs)}")

        # Log configuration for debugging (mask API key for security)
        masked_key = Config.AZURE_OPENAI_API_KEY[:4] + '*' * (len(Config.AZURE_OPENAI_API_KEY) - 8) + Config.AZURE_OPENAI_API_KEY[-4:] if Config.AZURE_OPENAI_API_KEY else 'N/A'
        logger.info(f"Azure OpenAI Config: ENDPOINT={Config.AZURE_OPENAI_ENDPOINT}, API_KEY={masked_key}, "
                    f"API_VERSION={Config.AZURE_OPENAI_API_VERSION}, DEPLOYMENT={Config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME}")

        try:
            _azure_openai_client = AzureOpenAI(
                azure_endpoint=Config.AZURE_OPENAI_ENDPOINT,
                api_key=Config.AZURE_OPENAI_API_KEY,
                api_version=Config.AZURE_OPENAI_API_VERSION
            )
            logger.info("Azure OpenAI client initialized successfully.")
        except Exception as e:
            logger.error(f"Failed to initialize Azure OpenAI client: {e}", exc_info=True)
            raise
    return _azure_openai_client

@retry(
    stop=stop_after_attempt(5),
    wait=wait_exponential(multiplier=1, min=4, max=30),
    retry=retry_if_exception_type(Exception),
    before_sleep=lambda retry_state: logger.info(f"Retrying embedding generation due to error: {retry_state.outcome.exception()}")
)
def _generate_embedding(text: str) -> Optional[List[float]]:
    """Generates a single embedding for the given text using Azure OpenAI."""
    if not text or not isinstance(text, str):
        logger.warning("Invalid or empty text provided for embedding.")
        return None

    # Clean and encode text to handle non-ASCII characters
    try:
        text = text.encode('utf-8').decode('utf-8', errors='ignore')
        text = re.sub(r'[^\x00-\x7F]+', ' ', text)  # Replace non-ASCII with spaces if needed
        if not text.strip():
            logger.warning("Text is empty after cleaning.")
            return None
    except Exception as e:
        logger.error(f"Error cleaning text for embedding: {e}", exc_info=True)
        return None

    client = _get_azure_openai_client()
    if not client:
        logger.error("Azure OpenAI client not available. Cannot generate embedding.")
        return None

    try:
        logger.debug(f"Generating embedding for text (first 50 chars): {text[:50]}...")
        response = client.embeddings.create(
            input=text,
            model=Config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME
        )
        if response.data and response.data[0].embedding:
            logger.debug("Embedding generated successfully.")
            return response.data[0].embedding
        logger.warning(f"Embedding response data was empty for text: {text[:50]}...")
        return None
    except Exception as e:
        logger.error(f"Error generating embedding for text: {text[:50]}... Error: {e}", exc_info=True)
        raise

def generate_embeddings_for_restructured_document(restructured_doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Generates embeddings for content sections within a restructured document.
    Adds 'content_vector' to each section.
    """
    if not restructured_doc or "content_sections" not in restructured_doc:
        logger.warning("No restructured document or content sections found to generate embeddings.")
        return None

    doc_with_embeddings = restructured_doc.copy()
    doc_with_embeddings["content_sections_with_embeddings"] = []

    for section in doc_with_embeddings["content_sections"]:
        content_to_embed = section.get("content", "")

        # Include tables content if available
        if "tables" in section and section["tables"]:
            try:
                # Ensure tables is a parsed JSON or list
                parsed_tables = json.loads(section["tables"]) if isinstance(section["tables"], str) else section["tables"]
                if parsed_tables:
                    table_text_parts = []
                    for t in parsed_tables:
                        if isinstance(t, dict) and t.get('structured_content'):
                            flat_table_cells = []
                            for row in t['structured_content']:
                                flat_table_cells.extend(cell for cell in row if isinstance(cell, str))
                            if flat_table_cells:
                                table_text_parts.append(" ".join(flat_table_cells))
                            elif t.get('html_content'):
                                table_text_parts.append(t['html_content'])
                        elif isinstance(t, list):
                            table_text_parts.append(" ".join(str(cell) for row in t for cell in row))
                        else:
                            table_text_parts.append(str(t))

                    table_text = "Tables:\n" + "\n".join(table_text_parts)
                    content_to_embed = f"{content_to_embed}\n\n{table_text}" if content_to_embed else table_text
            except json.JSONDecodeError:
                logger.warning(f"Could not decode 'tables' for embedding in section {section.get('id', 'Unknown')}")
            except Exception as e:
                logger.warning(f"Error processing tables for embedding in section {section.get('id', 'Unknown')}: {e}")

        if content_to_embed and content_to_embed.strip():
            embedding = _generate_embedding(content_to_embed)
            section["content_vector"] = embedding if embedding else []
            if not embedding:
                logger.warning(f"Failed to generate embedding for section {section.get('id', 'Unknown')}.")
        else:
            logger.debug(f"No content to embed for section {section.get('id', 'Unknown')}")
            section["content_vector"] = []

        doc_with_embeddings["content_sections_with_embeddings"].append(section)

    # Assign back to original key for compatibility
    doc_with_embeddings["content_sections"] = doc_with_embeddings["content_sections_with_embeddings"]
    return doc_with_embeddings

def save_embedded_document_to_cosmos_db(embedded_doc: Dict[str, Any], sp_id: str) -> bool:
    """
    Saves the entire embedded (restructured with embeddings) document to Cosmos DB.
    The primary key for the Cosmos DB document will be the SharePoint ID (sp_id).
    """
    logger.info(f"Attempting to save embedded document to Cosmos DB for SharePoint ID: {sp_id}")

    # Check for Cosmos DB configuration
    if not (Config.COSMOS_DB_ENDPOINT and Config.COSMOS_DB_KEY and
            Config.COSMOS_DB_DATABASE_ID and Config.COSMOS_DB_CONTAINER_ID):
        logger.warning("Cosmos DB configuration is incomplete. Skipping Cosmos DB upload.")
        return False

    cosmos_db_client = azure_clients.cosmos_db_client
    if not cosmos_db_client:
        logger.error("Cosmos DB client not initialized. Cannot save embedded document.")
        return False
    
    try:
        database = cosmos_db_client.get_database_client(Config.COSMOS_DB_DATABASE_ID)
        container = database.get_container_client(Config.COSMOS_DB_CONTAINER_ID)

        # Prepare the document for Cosmos DB.
        # Cosmos DB requires an 'id' field for the document itself. We'll use sp_id.
        # Ensure all sub-objects/lists are JSON serializable.
        doc_to_save = embedded_doc.copy()
        doc_to_save['id'] = sp_id # Set the Cosmos DB document ID to the SharePoint ID
        
        # Ensure tables are stored as strings if they are not already
        if 'content_sections' in doc_to_save:
            for section in doc_to_save['content_sections']:
                if 'tables' in section and section['tables'] is not None:
                    # If tables are a list of lists (parsed from DI), stringify them for storage
                    if isinstance(section['tables'], list):
                        section['tables'] = json.dumps(section['tables'])
                
        # Upsert the document (insert or update if ID exists)
        container.upsert_item(body=doc_to_save)
        logger.info(f"✅ Successfully saved embedded document for SharePoint ID '{sp_id}' to Cosmos DB.")
        return True

    except Exception as e:
        logger.error(f"Failed to save embedded document for SharePoint ID '{sp_id}' to Cosmos DB: {e}", exc_info=True)
        return False

