import logging
import json
from typing import List, Dict, Any, Optional
from openai import AzureOpenAI
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
import httpx # NEW: Import httpx

from app.config import Config 

logger = logging.getLogger(__name__)

# Azure OpenAI client (initialized lazily)
_azure_openai_client = None

def _get_azure_openai_client():
    """Lazily initializes and returns the Azure OpenAI client."""
    global _azure_openai_client
    if _azure_openai_client is None:
        # --- DEBUGGING START ---
        import openai
        logger.info(f"DEBUG: openai library version: {openai.__version__}")
        logger.info(f"DEBUG: AZURE_OPENAI_ENDPOINT from Config: {Config.AZURE_OPENAI_ENDPOINT}")
        # Mask most of the key for security in logs
        masked_key = '*' * (len(Config.AZURE_OPENAI_API_KEY) - 4) + Config.AZURE_OPENAI_API_KEY[-4:] if Config.AZURE_OPENAI_API_KEY else 'N/A'
        logger.info(f"DEBUG: AZURE_OPENAI_API_KEY from Config: {masked_key}")
        logger.info(f"DEBUG: AZURE_OPENAI_API_VERSION from Config: {Config.AZURE_OPENAI_API_VERSION}")
        logger.info(f"DEBUG: AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME from Config: {Config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME}")
        logger.info(f"DEBUG: AZURE_OPENAI_EMBEDDING_DIMENSIONS from Config: {Config.AZURE_OPENAI_EMBEDDING_DIMENSIONS}")
        # --- DEBUGGING END ---

        if not Config.AZURE_OPENAI_ENDPOINT or not Config.AZURE_OPENAI_API_KEY or \
           not Config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME:
            logger.error("Azure OpenAI configuration for embeddings is incomplete.")
            raise EnvironmentError("Azure OpenAI configuration for embeddings is incomplete.")
        try:
            # Create an httpx.Client explicitly without proxies.
            # This is the recommended way to configure proxies (or disable them)
            # for openai v1.x and prevents implicit environment-variable-driven
            # proxy settings from causing conflicts.
            custom_http_client = httpx.Client(proxies={}) 

            _azure_openai_client = AzureOpenAI(
                azure_endpoint=Config.AZURE_OPENAI_ENDPOINT,
                api_key=Config.AZURE_OPENAI_API_KEY,
                api_version=Config.AZURE_OPENAI_API_VERSION,
                azure_deployment=Config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME,
                http_client=custom_http_client # Pass the custom client
            )
            logger.info("Azure OpenAI client initialized for embeddings.")
        except Exception as e:
            logger.error(f"Failed to initialize Azure OpenAI client: {e}", exc_info=True)
            _azure_openai_client = None
            raise
    return _azure_openai_client

@retry(
    stop=stop_after_attempt(5),
    wait=wait_exponential(multiplier=1, min=4, max=10),
    retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)), # Use httpx exceptions for OpenAI v1.x
    before_sleep=lambda retry_state: logger.warning(f"Retrying embedding generation due to transient error: {retry_state.outcome.exception()}"))
def generate_embeddings_with_retry(client, text: str, model_name: str) -> List[float]:
    """
    Generates embeddings for a given text using the Azure OpenAI client with retry logic.
    """
    # Defensive check: if text is empty or too short, return an empty vector rather than failing API call
    if not text or not text.strip():
        logger.warning("Attempted to generate embedding for empty or whitespace-only text after fallback. Returning empty vector.")
        return []
    response = client.embeddings.create(input=text, model=model_name)
    return response.data[0].embedding

def generate_embeddings_for_restructured_document(restructured_doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Generates embeddings for each content section in a restructured document.
    Adds the 'content_vector' to each section.
    """
    client = _get_azure_openai_client()
    if not client:
        logger.error("Azure OpenAI client is not available. Cannot generate embeddings.")
        return None

    embedding_deployment_name = Config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME
    if not embedding_deployment_name:
        logger.error("AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME is not configured for embeddings.")
        return None

    content_sections = restructured_doc.get("content_sections", [])
    if not content_sections:
        logger.warning("No content sections found in the restructured document to generate embeddings for.")
        return restructured_doc

    logger.info(f"Generating embeddings for {len(content_sections)} sections using deployment '{embedding_deployment_name}'...")

    for section in content_sections:
        embedding_source_text_parts = []
        
        # 1. Prioritize the main 'content' field
        main_content = section.get("content")
        if main_content and main_content.strip():
            embedding_source_text_parts.append(main_content.strip())
        
        # 2. Fallback to 'section_title' if main content is empty
        if not embedding_source_text_parts: # Check if still empty
            section_title = section.get("section_title")
            if section_title and section_title.strip():
                embedding_source_text_parts.append(f"Title: {section_title.strip()}")

        # 3. Incorporate other structured data if primary text is still missing
        # This ensures that if a slide has *only* structured data and no 'content'/'title', it still gets an embedding
        # We append these rather than setting, to combine all available information.
        
        # Tables
        tables_data = section.get("tables")
        if tables_data:
            # Tables can be list of lists (structured data) or a string (json.dumps'd)
            if isinstance(tables_data, list):
                flattened_tables = []
                for table in tables_data:
                    # Each 'table' here is expected to be a list of rows from extract_table_data
                    if isinstance(table, list): 
                        # Flatten cells in each row, ensuring non-empty cells
                        flattened_tables.extend([str(cell) for row in table for cell in row if str(cell).strip()])
                    # If restructuring.py passed dicts with 'html_content'
                    elif isinstance(table, dict) and table.get('html_content'):
                         flattened_tables.append(table['html_content'])
                if flattened_tables:
                    embedding_source_text_parts.append("Table Data: " + " ".join(flattened_tables))
            elif isinstance(tables_data, str) and tables_data.strip(): # If it's already a JSON string
                try:
                    parsed_tables = json.loads(tables_data)
                    if isinstance(parsed_tables, list): # Check if it parsed to a list of tables
                        flattened_tables = []
                        for table in parsed_tables:
                            if isinstance(table, list):
                                flattened_tables.extend([str(cell) for row in table for cell in row if str(cell).strip()])
                            elif isinstance(table, dict) and table.get('html_content'):
                                flattened_tables.append(table['html_content'])
                        if flattened_tables:
                            embedding_source_text_parts.append("Table Data: " + " ".join(flattened_tables))
                    else: # If it parsed to something else, treat the string as plain text
                        embedding_source_text_parts.append("Table Data: " + tables_data.strip())
                except json.JSONDecodeError:
                    # If it's a string but not valid JSON, treat it as plain text
                    embedding_source_text_parts.append("Table Data: " + tables_data.strip())
        
        # Criteria
        criteria_data = section.get("criteria")
        if criteria_data and isinstance(criteria_data, list):
            criteria_text = " ".join([c.get('description', '') for c in criteria_data if c.get('description') and c['description'].strip()])
            if criteria_text.strip():
                embedding_source_text_parts.append(f"Criteria: {criteria_text.strip()}")
        
        # Vocabulary
        vocabulary_data = section.get("vocabulary")
        if vocabulary_data and isinstance(vocabulary_data, list):
            vocab_text = " ".join([f"{v.get('term', '')}: {v.get('definition', '')}" for v in vocabulary_data if v.get('term') and v.get('definition') and v['term'].strip() and v['definition'].strip()])
            if vocab_text.strip():
                embedding_source_text_parts.append(f"Vocabulary: {vocab_text.strip()}")
        
        # Questions
        questions_data = section.get("questions")
        if questions_data and isinstance(questions_data, list):
            questions_text = " ".join([q for q in questions_data if q.strip()])
            if questions_text.strip():
                embedding_source_text_parts.append(f"Questions: {questions_text.strip()}")
        
        # Challenge
        challenge_data = section.get("challenge")
        if challenge_data and isinstance(challenge_data, dict):
            challenge_text = challenge_data.get('prompt', '')
            if challenge_data.get('answer'):
                challenge_text += f" Answer: {challenge_data['answer']}"
            if challenge_text.strip():
                embedding_source_text_parts.append(f"Challenge: {challenge_text.strip()}")

        # Join all collected parts to form the final text for embedding
        embedding_source_text = " ".join(embedding_source_text_parts).strip()
        
        if embedding_source_text:
            try:
                embedding = generate_embeddings_with_retry(client, embedding_source_text, embedding_deployment_name)
                section["content_vector"] = embedding
            except Exception as e:
                logger.error(f"Failed to generate embedding for section '{section.get('id', 'N/A')}' (source text: '{embedding_source_text[:100]}...'): {e}", exc_info=True)
                # Assign empty vector on failure, but don't skip the section from the pipeline
                section["content_vector"] = [] 
        else:
            # Only log this warning if NO meaningful text was found from any source
            logger.warning(f"Section with ID {section.get('id', 'N/A')} has no meaningful content for embedding after all fallbacks. Assigning empty vector.")
            section["content_vector"] = [] # Assign empty vector if nothing useful was found

    restructured_doc["content_sections"] = content_sections
    logger.info("Embeddings generation complete for all available sections.")
    return restructured_doc
