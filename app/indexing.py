import json
import os
import logging
import time
import re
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
from dotenv import load_dotenv


from app.config import Config
from app.clients import azure_clients 


load_dotenv()


logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def create_or_update_search_index() -> bool:
    """
    Creates or updates the search index with the required schema, including vector search.
    Returns True on success, False on failure.
    """
    logger.info(f"Attempting to create or update search index '{Config.SEARCH_INDEX_NAME}'...")
    
    
    search_index_client = azure_clients.search_index_client

    if not search_index_client:
        logger.error("SearchIndexClient is not initialized. Check your configuration.")
        return False
        
    
    try:
        embedding_dimensions = int(Config.AZURE_OPENAI_EMBEDDING_DIMENSIONS)
    except (ValueError, TypeError, AttributeError):
        logger.error(f"Invalid or missing AZURE_OPENAI_EMBEDDING_DIMENSIONS in config: {Config.AZURE_OPENAI_EMBEDDING_DIMENSIONS}. Using default 1536.")
        embedding_dimensions = 1536 
            
    try:
       
        fields = [
            SimpleField(name="id", type=SearchFieldDataType.String, key=True, filterable=True),
            SearchableField(name="document_id", type=SearchFieldDataType.String, searchable=True, filterable=True, sortable=True),
            SimpleField(name="slide_number", type=SearchFieldDataType.Int32, filterable=True, sortable=True), 
            SearchableField(name="section_title", type=SearchFieldDataType.String, searchable=True, filterable=True, sortable=True, facetable=True),
            SearchableField(name="content", type=SearchFieldDataType.String, searchable=True, analyzer_name="en.microsoft"),
            SearchField(name="content_vector", type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                        searchable=True, vector_search_dimensions=embedding_dimensions, vector_search_profile_name="my-vector-config"),
            SimpleField(name="last_modified", type=SearchFieldDataType.DateTimeOffset, filterable=True, sortable=True),

            # NEW: Use a Collection of strings to properly store table content
            SearchableField(name="tables", type=SearchFieldDataType.Collection(SearchFieldDataType.String), searchable=True, filterable=False, retrievable=True),
            SimpleField(name="sp_id", type=SearchFieldDataType.String, filterable=True),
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

def sanitize_key(key: str) -> str:
    """
    Sanitizes a string to be a valid Azure Search document key.
    Replaces characters not in [a-zA-Z0-9_-=] with a single underscore.
    """
    if not key:
        return ""
    # Corrected regex: place the hyphen at the end of the character set to avoid range issues
    sanitized = re.sub(r'[^a-zA-Z0-9_=-]+', '_', key)
    # Remove leading/trailing underscores and multiple consecutive underscores
    sanitized = sanitized.strip('_')
    sanitized = re.sub(r'_{2,}', '_', sanitized)
    return sanitized

def upload_embedded_document_to_search(documents_to_upload: List[Dict[str, Any]]) -> bool:
    """
    Uploads a list of embedded documents to the Azure Search index.
    """
    logger.info(f"Uploading {len(documents_to_upload)} embedded documents to search index '{Config.SEARCH_INDEX_NAME}'...")
    
    
    search_data_client = azure_clients.search_data_client
    
    if not search_data_client:
        logger.error("SearchDataClient is not initialized. Check your configuration.")
        return False

   
    flattened_documents = []
    for doc in documents_to_upload:
        flattened_doc = doc.copy()
    
        if 'document_id' not in flattened_doc:
            logger.warning(f"Document missing 'document_id' before upload. Using doc 'id' as fallback if available.")
            flattened_doc['document_id'] = doc.get('document_id') or doc.get('id')

        # Sanitize the document ID before use
        if 'id' in flattened_doc:
            flattened_doc['id'] = sanitize_key(flattened_doc['id'])
        
        # MODIFIED: Correctly flatten the table data
        # 'restructuring.py' now provides a list of lists. We need to flatten it
        # into a list of strings for the 'tables' field.
        if 'tables' in flattened_doc and isinstance(flattened_doc['tables'], list) and flattened_doc['tables']:
            flattened_doc['tables'] = [" | ".join(row) for table_data in flattened_doc['tables'] for row in table_data]
        else:
            flattened_doc['tables'] = []
            
        fields_to_remove = [
            'cultural_link', 'meaningful_connections',
            'date', 'learning_objective', 'outcomes',
            'criteria', 'vocabulary',
            'questions', 'challenge', 'challenge_prompt', 'challenge_answer', 'answers',
            'summary', 'reflection_notes', 'file_name', 'hpl_skills',
            'extracted_keywords', # This field should be removed as it's now part of 'content'
            'tables_content',
        ]
        for field in fields_to_remove:
            # MODIFIED: Flatten list values to strings before removal check
            value = flattened_doc.get(field, None)
            if isinstance(value, list) and all(isinstance(item, str) for item in value):
                flattened_doc[field] = " ".join(value)
            
            # NOTE: We keep the field and its string content here, so we no longer need the pop.
            # The content field is built from these sections.

        flattened_documents.append(flattened_doc)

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
        first_doc_id = flattened_documents[0].get('id', 'N/A') if flattened_documents else 'N/A'
        logger.error(f"Failed to upload embedded documents to search index for document starting with ID '{first_doc_id}': {e}", exc_info=True)
        return False