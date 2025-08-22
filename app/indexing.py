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
            SimpleField(name="slide_number", type=SearchFieldDataType.Int32, filterable=True, sortable=True), # 'sortable=True' is key here
            SearchableField(name="section_title", type=SearchFieldDataType.String, searchable=True, filterable=True, sortable=True, facetable=True),
            SearchableField(name="content", type=SearchFieldDataType.String, searchable=True, analyzer_name="en.microsoft"),
            SearchField(name="content_vector", type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                        searchable=True, vector_search_dimensions=embedding_dimensions, vector_search_profile_name="my-vector-config"),
            SimpleField(name="last_modified", type=SearchFieldDataType.DateTimeOffset, filterable=True, sortable=True),

            # --- Only Tables and main Content field kept as requested ---
            # For 'tables': Storing as a string since direct complex object indexing can be tricky without flattening
            SearchableField(name="tables", type=SearchFieldDataType.String, searchable=True, filterable=False, retrievable=True), 
            # --- ADDED sp_id field ---
            SimpleField(name="sp_id", type=SearchFieldDataType.String, filterable=True),
            # --- End ADDED sp_id field ---
            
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
            'summary', 'reflection_notes', 'file_name',
            # Removed 'sharepoint_item_id' from here as it's now removed earlier in restructuring.py
            # 'sp_id' is now a field in the schema, so it should NOT be in this list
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
