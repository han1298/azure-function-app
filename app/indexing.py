import json
import os
import logging
import time
from typing import List, Dict, Any, Optional
from azure.search.documents.indexes.models import (
  SearchIndex,
  SearchField,
  SearchableField,
  SimpleField,
  VectorSearch,
  VectorSearchProfile,
  HnswAlgorithmConfiguration,
  SearchFieldDataType
)
from azure.core.exceptions import ResourceNotFoundError
from azure.cosmos import CosmosClient, exceptions # Import CosmosClient and exceptions
from dotenv import load_dotenv

# Assuming Config and azure_clients are correctly defined in app/
from app.config import Config
from app.clients import azure_clients 

# Load environment variables (important for Config)
load_dotenv()

# --- Logging Configuration ---
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def create_or_update_search_index() -> bool:
    """
    Creates or updates the search index with the required schema, including vector search.
    Returns True on success, False on failure.
    """
    logger.info(f"Attempting to create or update search index '{Config.SEARCH_INDEX_NAME}'...")
    
    # Use the shared client instance
    search_index_client = azure_clients.search_index_client

    if not search_index_client:
        logger.error("SearchIndexClient is not initialized. Check your configuration.")
        return False
        
    # Get embedding dimensions from Config
    try:
        embedding_dimensions = int(Config.AZURE_OPENAI_EMBEDDING_DIMENSIONS)
    except (ValueError, TypeError, AttributeError): # Added AttributeError for safety
        logger.error(f"Invalid or missing AZURE_OPENAI_EMBEDDING_DIMENSIONS in config: {Config.AZURE_OPENAI_EMBEDDING_DIMENSIONS}. Using default 1536.")
        embedding_dimensions = 1536 # Default to common OpenAI embedding dimension
            
    try:
        # Define the fields of the index
        fields = [
            SimpleField(name="id", type=SearchFieldDataType.String, key=True, filterable=True),
            # --- ADDED document_id field ---
            SearchableField(name="document_id", type=SearchFieldDataType.String, searchable=True, filterable=True, sortable=True),
            # --- End ADDED document_id field ---
            SimpleField(name="slide_number", type=SearchFieldDataType.Int32, filterable=True),
            SearchableField(name="section_title", type=SearchFieldDataType.String, searchable=True, filterable=True, sortable=True, facetable=True),
            SearchableField(name="content", type=SearchFieldDataType.String, searchable=True, analyzer_name="en.microsoft"),
            SearchField(name="content_vector", type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                        searchable=True, vector_search_dimensions=embedding_dimensions, vector_search_profile_name="my-vector-config"),
            SimpleField(name="last_modified", type=SearchFieldDataType.DateTimeOffset, filterable=True, sortable=True),

            # --- Only Tables and main Content field kept as requested ---
            # For 'tables': Storing as a string since direct complex object indexing can be tricky without flattening
            SearchableField(name="tables", type=SearchFieldDataType.String, searchable=True, filterable=False, retrievable=True), 
            
            # Removed: hpl_skills, cultural_link, meaningful_connections, date, learning_objective, outcomes,
            # criteria, vocabulary, questions, challenge_prompt, challenge_answer, answers, summary, reflection_notes
        ]

        vector_search = VectorSearch(
            profiles=[
                VectorSearchProfile(
                    name="my-vector-config",
                    algorithm_configuration_name="my-hnsw"
                )
            ],
            algorithms=[
                HnswAlgorithmConfiguration(
                    name="my-hnsw"
                )
            ]
        )

        index = SearchIndex(name=Config.SEARCH_INDEX_NAME, fields=fields, vector_search=vector_search)
        
        try:
            search_index_client.get_index(Config.SEARCH_INDEX_NAME)
            logger.warning(f"Index '{Config.SEARCH_INDEX_NAME}' already exists. Deleting and re-creating to apply the latest schema.")
            search_index_client.delete_index(Config.SEARCH_INDEX_NAME)
        except ResourceNotFoundError:
            logger.info(f"Index '{Config.SEARCH_INDEX_NAME}' not found. It will be created.")

        search_index_client.create_index(index)
        logger.info(f"✅ Successfully created or updated search index '{Config.SEARCH_INDEX_NAME}'.")
        return True
    
    except Exception as e:
        logger.error(f"Failed to create or update the search index: {e}", exc_info=True)
        return False

def upload_embedded_document_to_search(documents_to_upload: List[Dict[str, Any]]) -> bool:
    """
    Uploads a list of embedded documents to the Azure Search index.
    """
    logger.info(f"Uploading {len(documents_to_upload)} embedded documents to search index '{Config.SEARCH_INDEX_NAME}'...")
    
    # Use the shared client instance
    search_data_client = azure_clients.search_data_client
    
    if not search_data_client:
        logger.error("SearchDataClient is not initialized. Check your configuration.")
        return False

    # IMPORTANT: Flatten complex objects into strings or remove fields not in the schema
    flattened_documents = []
    for doc in documents_to_upload:
        flattened_doc = doc.copy()
        
        # Ensure 'document_id' is present and matches the file_name_base
        # It should come from the restructured document now, but adding a safeguard
        if 'document_id' not in flattened_doc:
            logger.warning(f"Document missing 'document_id' before upload. Using doc 'id' as fallback if available.")
            flattened_doc['document_id'] = doc.get('document_id') or doc.get('id')

        # Flatten tables - this is still needed as 'tables' is kept
        if 'tables' in flattened_doc and flattened_doc['tables']:
            flattened_doc['tables'] = json.dumps(flattened_doc['tables'])
        else:
            flattened_doc['tables'] = None # Ensure it's explicitly None if empty

        # --- Remove fields not present in the simplified index schema ---
        fields_to_remove = [
            'hpl_skills', 'cultural_link', 'meaningful_connections',
            'date', 'learning_objective', 'outcomes',
            'criteria', 'vocabulary',
            'questions', 'challenge', 'challenge_prompt', 'challenge_answer', 'answers',
            'summary', 'reflection_notes', 'file_name' # 'file_name' was already removed from schema
        ]
        for field in fields_to_remove:
            flattened_doc.pop(field, None) # Use .pop(field, None) to safely remove if present

        flattened_documents.append(flattened_doc)

        # Log the flattened document for debugging purposes
        logger.debug(f"Attempting to upload document: {json.dumps(flattened_doc, indent=2)}")

    try:
        results = search_data_client.upload_documents(documents=flattened_documents)
        success_count = sum(1 for r in results if r.succeeded)
        
        if success_count == len(flattened_documents):
            logger.info(f"✅ Successfully uploaded {success_count} documents.")
            return True
        else:
            logger.warning(f"⚠️ Upload completed with some failures. Succeeded: {success_count}, Failed: {len(flattened_documents) - success_count}")
            for r in results:
                if not r.succeeded:
                    logger.error(f"Failed to upload document with key '{r.key}': {r.error_message}")
            return False
            
    except Exception as e:
        # Improved error logging to include the document ID causing the issue
        first_doc_id = flattened_documents[0].get('id', 'N/A') if flattened_documents else 'N/A'
        logger.error(f"Failed to upload embedded documents to search index for document starting with ID '{first_doc_id}': {e}", exc_info=True)
        return False

def validate_index_count() -> None:
    """
    Validates that the number of documents in the search index matches the
    number of sections in the source restructured JSON documents in Cosmos DB.
    Also reports the count of PDFs indexed, their names, and the counts
    of extracted tables and text content sections on a per-PDF basis.
    """
    logger.info("Starting validation of indexed documents count...")

    # Use the shared client instances
    search_data_client = azure_clients.search_data_client
    cosmos_db_client = azure_clients.cosmos_db_client # Get Cosmos DB client

    if not search_data_client or not cosmos_db_client: # Check both clients
        logger.error("Validation aborted: Azure Search or Cosmos DB clients are not initialized. Ensure all related configurations are set.")
        return

    search_count = search_data_client.get_document_count()
    logger.info(f"Total documents found in search index '{Config.SEARCH_INDEX_NAME}': {search_count}")

    source_content_sections_total = 0
    total_tables_extracted_overall = 0
    total_text_sections_extracted_overall = 0 

    indexed_pdf_details: Dict[str, Dict[str, Any]] = {} # Stores details for each PDF

    try:
        # Get database and container from Cosmos DB client
        database = cosmos_db_client.get_database_client(Config.COSMOS_DB_DATABASE_ID)
        container = database.get_container_client(Config.COSMOS_DB_CONTAINER_ID)

        # Query Cosmos DB for restructured documents
        # Assuming each document in Cosmos DB container is a restructured document
        # with a 'content_sections' array and a 'document_id'
        # Query to fetch documents that have a 'content_sections' array
        query = "SELECT * FROM c WHERE ARRAY_CONTAINS(c.content_sections, {}, true)" # true for partial match

        for item in container.query_items(query=query, enable_cross_partition_query=True):
            restructured_data = item
            
            if restructured_data and "content_sections" in restructured_data:
                pdf_base_name = restructured_data.get("document_id")
                if not pdf_base_name:
                    logger.warning(f"Skipping restructured document (ID: {restructured_data.get('id', 'Unknown')}) from Cosmos DB due to missing 'document_id'.")
                    continue

                pdf_file_name = pdf_base_name + ".pdf"
                
                # Initialize entry for this PDF if it doesn't exist
                if pdf_file_name not in indexed_pdf_details:
                    indexed_pdf_details[pdf_file_name] = {
                        "total_slides_extracted": 0,
                        "tables_found": 0,
                        "text_sections_found": 0
                    }

                num_sections_in_file = len(restructured_data["content_sections"])
                source_content_sections_total += num_sections_in_file
                indexed_pdf_details[pdf_file_name]["total_slides_extracted"] += num_sections_in_file
                
                # Count tables and text sections within this file
                for section in restructured_data["content_sections"]:
                    # Each section is considered a text section if it has content
                    if section.get("content") and section["content"].strip():
                        indexed_pdf_details[pdf_file_name]["text_sections_found"] += 1
                        total_text_sections_extracted_overall += 1

                    # Check if tables were extracted for this section
                    # Note: In Cosmos DB, 'tables' would be a JSON string from restructuring,
                    # so we need to parse it back to check its length for counting.
                    if section.get("tables"):
                        try:
                            parsed_tables = json.loads(section["tables"])
                            if isinstance(parsed_tables, list) and len(parsed_tables) > 0:
                                indexed_pdf_details[pdf_file_name]["tables_found"] += 1
                                total_tables_extracted_overall += 1
                        except json.JSONDecodeError:
                            logger.warning(f"Could not decode 'tables' field for section {section.get('id', 'Unknown')}. Skipping table count.")
                        except Exception as inner_e:
                            logger.warning(f"Unexpected error checking 'tables' for section {section.get('id', 'Unknown')}: {inner_e}")
                
        logger.info("Successfully queried Cosmos DB for restructured documents.")

    except exceptions.CosmosResourceNotFoundError as e:
        logger.error(f"Cosmos DB resource not found: {e}. Check database ID and container ID in config.", exc_info=True)
        return
    except exceptions.CosmosHttpResponseError as e:
        logger.error(f"Cosmos DB HTTP error during query: {e}. Status code: {e.status_code}", exc_info=True)
        return
    except Exception as e:
        logger.error(f"Error during Cosmos DB query for validation: {e}", exc_info=True)
        return
    
    # --- Ingestion Validation Summary ---
    logger.info(f"\n--- Ingestion Validation Summary ({time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}) ---")
    
    if indexed_pdf_details:
        logger.info(f"\nDetailed Statistics Per PDF:")
        for pdf_name, details in sorted(indexed_pdf_details.items()):
            logger.info(f"  PDF: {pdf_name}")
            logger.info(f"    - Total Slides Extracted: {details['total_slides_extracted']}")
            logger.info(f"    - Tables Found: {details['tables_found']}")
            logger.info(f"    - Text Sections Found: {details['text_sections_found']}")
    else:
        logger.info("No restructured documents found in Cosmos DB to provide detailed PDF statistics.")

    logger.info(f"\nOverall Ingestion Statistics:")
    logger.info(f"Total documents found in search index '{Config.SEARCH_INDEX_NAME}': {search_count}")
    logger.info(f"Total content sections (slides) extracted from source files: {source_content_sections_total}")
    logger.info(f"Total sections with extracted tables (overall): {total_tables_extracted_overall}")
    logger.info(f"Total sections with extracted text content (overall): {total_text_sections_extracted_overall}")
    logger.info(f"Total unique PDFs processed (overall): {len(indexed_pdf_details)}")
    

    if search_count == source_content_sections_total:
      logger.info("✅ Validation successful: Indexed documents count matches total content sections extracted.")
    else:
      logger.warning(f"❌ Validation failed: Mismatch found. Indexed documents ({search_count}) vs. Total content sections extracted ({source_content_sections_total}).")
      logger.warning("This might indicate skipped sections during upload. Check previous logs for errors.")
    logger.info(f"--- End Ingestion Validation Summary ---")
