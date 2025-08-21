import logging
import json 
from typing import List, Dict, Any, Optional
from openai import AzureOpenAI
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from app.config import Config 
from app.clients import azure_clients # Note: azure_clients is imported for Cosmos DB client access

logger = logging.getLogger(__name__)

# Azure OpenAI client (initialized lazily)
_azure_openai_client = None

def _get_azure_openai_client():
    """Lazily initializes and returns the Azure OpenAI client."""
    global _azure_openai_client
    if _azure_openai_client is None:
        # --- TEMPORARY DEBUGGING START ---
        logger.info(f"DEBUG: AZURE_OPENAI_ENDPOINT from Config: {Config.AZURE_OPENAI_ENDPOINT}")
        # Mask most of the key for security in logs
        masked_key = '*' * (len(Config.AZURE_OPENAI_API_KEY) - 4) + Config.AZURE_OPENAI_API_KEY[-4:] if Config.AZURE_OPENAI_API_KEY else 'N/A'
        logger.info(f"DEBUG: AZURE_OPENAI_API_KEY from Config: {masked_key}")
        logger.info(f"DEBUG: AZURE_OPENAI_API_VERSION from Config: {Config.AZURE_OPENAI_API_VERSION}")
        logger.info(f"DEBUG: AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME from Config: {Config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME}")
        # --- TEMPORARY DEBUGGING END ---

        if Config.AZURE_OPENAI_ENDPOINT and Config.AZURE_OPENAI_API_KEY and Config.AZURE_OPENAI_API_VERSION:
            try:
                _azure_openai_client = AzureOpenAI(
                    azure_endpoint=Config.AZURE_OPENAI_ENDPOINT,
                    api_key=Config.AZURE_OPENAI_API_KEY,
                    api_version=Config.AZURE_OPENAI_API_VERSION
                )
                logger.info("Azure OpenAI client initialized.")
            except Exception as e:
                logger.error(f"Failed to initialize Azure OpenAI client: {e}", exc_info=True)
        else:
            logger.warning("Azure OpenAI Endpoint, API Key, or API Version is missing. Client not initialized.")
    return _azure_openai_client

@retry(
    stop=stop_after_attempt(5),
    wait=wait_exponential(multiplier=1, min=4, max=30),
    retry=retry_if_exception_type(Exception), # Retry on any exception for network issues
    before_sleep=lambda retry_state: logger.info(f"Retrying embedding generation due to error: {retry_state.outcome.exception()}")
)
def _generate_embedding(text: str) -> Optional[List[float]]:
    """Generates a single embedding for the given text using Azure OpenAI."""
    client = _get_azure_openai_client() # Get the client instance from the internal helper
    if not client:
        logger.error("Azure OpenAI client not available. Cannot generate embedding.")
        return None

    try:
        response = client.embeddings.create(
            input=text,
            model=Config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME # Use deployment name as model
        )
        if response.data:
            return response.data[0].embedding
        logger.warning(f"Embedding response data was empty for text: {text[:50]}...")
        return None
    except Exception as e:
        logger.error(f"Error generating embedding for text: {text[:50]}... Error: {e}", exc_info=True)
        raise # Re-raise to trigger tenacity retry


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
        content_to_embed = section.get("content")
        
        # Include tables content if available and not just for text sections
        if "tables" in section and section["tables"]:
            try:
                # Ensure that section["tables"] is a string before loading as JSON
                if isinstance(section["tables"], str):
                    parsed_tables = json.loads(section["tables"])
                else:
                    parsed_tables = section["tables"] # Assume it's already a list/object

                if parsed_tables:
                    # Append a simplified string representation of tables to the content
                    # for embedding. Adjust this as needed based on how you want tables embedded.
                    # Ensure table elements are also converted to string if they are lists
                    table_text_parts = []
                    for t in parsed_tables:
                        if isinstance(t, dict) and t.get('structured_content'):
                            # Join content from cells within structured_content if present
                            flat_table_cells = []
                            for row in t['structured_content']:
                                flat_table_cells.extend(cell for cell in row if isinstance(cell, str))
                            if flat_table_cells:
                                table_text_parts.append(" ".join(flat_table_cells))
                            elif t.get('html_content'): # Fallback to HTML if structured_content is empty
                                table_text_parts.append(t['html_content'])
                        elif isinstance(t, list): # Handle if tables are just list of lists
                             table_text_parts.append(" ".join(str(cell) for row in t for cell in row))
                        else:
                            table_text_parts.append(str(t)) # Fallback for other formats

                    table_text = "Tables:\\n" + "\\n".join(table_text_parts)
                    
                    if content_to_embed:
                        content_to_embed += "\\n\\n" + table_text
                    else:
                        content_to_embed = table_text
            except json.JSONDecodeError:
                logger.warning(f"Could not decode 'tables' for embedding in section {section.get('id', 'Unknown')}")
            except Exception as e:
                logger.warning(f"Error processing tables for embedding in section {section.get('id', 'Unknown')}: {e}")
            
        if content_to_embed and content_to_embed.strip():
            embedding = _generate_embedding(content_to_embed) # Correctly calls local _generate_embedding
            if embedding:
                section["content_vector"] = embedding
            else:
                logger.warning(f"Skipping embedding for section {section.get('id', 'Unknown')} due to empty content or failed embedding generation.")
                section["content_vector"] = [] # Ensure it's an empty list if embedding fails
        else:
            logger.debug(f"No content to embed for section {section.get('id', 'Unknown')}")
            section["content_vector"] = [] # Ensure it's an empty list if no content

        doc_with_embeddings["content_sections_with_embeddings"].append(section)
    
    # Assign the collected slide docs with embeddings back to the original key
    # for compatibility with downstream processes like indexing.
    restructured_doc["content_sections"] = doc_with_embeddings["content_sections_with_embeddings"]
    return restructured_doc

def save_embedded_document_to_cosmos_db(embedded_doc_for_cosmos: Dict[str, Any], sp_id: str) -> bool:
    """
    Saves the entire embedded document (restructured data + embeddings) to Cosmos DB.
    The document's 'id' field in Cosmos DB will be the SharePoint ID (sp_id).
    """
    logger.info(f"Attempting to save embedded document to Cosmos DB. Document ID: {sp_id}")

    # Check if Cosmos DB is fully configured
    if not (Config.COSMOS_DB_ENDPOINT and Config.COSMOS_DB_KEY and 
            Config.COSMOS_DB_DATABASE_ID and Config.COSMOS_DB_CONTAINER_ID):
        logger.error("Cosmos DB configuration is incomplete. Skipping save to Cosmos DB.")
        return False
    
    cosmos_db_client = azure_clients.cosmos_db_client
    if not cosmos_db_client:
        logger.error("Cosmos DB client not initialized. Cannot save document to Cosmos DB.")
        return False

    try:
        database = cosmos_db_client.get_database_client(Config.COSMOS_DB_DATABASE_ID)
        container = database.get_container_client(Config.COSMOS_DB_CONTAINER_ID)
        
        # Ensure the document has an 'id' field, which Cosmos DB requires.
        # Use the passed sp_id as the document's ID in Cosmos DB.
        embedded_doc_for_cosmos['id'] = sp_id

        # Upsert the document (create or replace if ID exists)
        container.upsert_item(body=embedded_doc_for_cosmos)
        logger.info(f"✅ Successfully saved document to Cosmos DB with ID: {sp_id}")
        return True

    except exceptions.CosmosResourceNotFoundError as e:
        logger.error(f"Cosmos DB resource not found (database or container). Check configuration. Error: {e}", exc_info=True)
        return False
    except exceptions.CosmosHttpResponseError as e:
        logger.error(f"Cosmos DB HTTP error during save. Status: {e.status_code}, Message: {e.message}", exc_info=True)
        return False
    except Exception as e:
        logger.error(f"An unexpected error occurred while saving to Cosmos DB: {e}", exc_info=True)
        return False
