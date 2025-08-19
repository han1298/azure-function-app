import json
import os
import logging
import time
from typing import List, Dict, Any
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
from azure.cosmos import exceptions

from app.config import Config
from app.clients import azure_clients

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def create_or_update_search_index() -> bool:
    """
    Creates or updates the Azure Search index with vector search configuration.
    """
    logger.info(f"Attempting to create or update search index '{Config.SEARCH_INDEX_NAME}'...")

    search_index_client = azure_clients.search_index_client
    if not search_index_client:
        logger.error("SearchIndexClient is not initialized. Check your configuration.")
        return False

    try:
        fields = [
            SimpleField(name="id", type=SearchFieldDataType.String, key=True, filterable=True),
            SimpleField(name="slide_number", type=SearchFieldDataType.Int32, filterable=True),
            SearchableField(name="section_title", type=SearchFieldDataType.String, searchable=True,
                            filterable=True, sortable=True, facetable=True),
            SearchableField(name="content", type=SearchFieldDataType.String, searchable=True,
                            analyzer_name="en.microsoft"),
            SearchField(name="content_vector", type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                        searchable=True, vector_search_dimensions=1536, vector_search_profile_name="my-vector-config"),
            SimpleField(name="last_modified", type=SearchFieldDataType.DateTimeOffset, filterable=True, sortable=True),

            # Only 'tables' and main content field kept as requested
            SearchableField(name="tables", type=SearchFieldDataType.String,
                            searchable=True, filterable=False, retrievable=True),
        ]

        vector_search = VectorSearch(
            profiles=[
                VectorSearchProfile(
                    name="my-vector-config",
                    algorithm_configuration_name="my-hnsw"
                )
            ],
            algorithms=[
                HnswAlgorithmConfiguration(name="my-hnsw")
            ]
        )

        index = SearchIndex(name=Config.SEARCH_INDEX_NAME, fields=fields, vector_search=vector_search)

        try:
            search_index_client.get_index(Config.SEARCH_INDEX_NAME)
            logger.warning(f"Index '{Config.SEARCH_INDEX_NAME}' already exists. Deleting and recreating to apply latest schema.")
            search_index_client.delete_index(Config.SEARCH_INDEX_NAME)
        except ResourceNotFoundError:
            logger.info(f"Index '{Config.SEARCH_INDEX_NAME}' not found. It will be created.")

        search_index_client.create_index(index)
        logger.info(f"✅ Successfully created or updated search index '{Config.SEARCH_INDEX_NAME}'.")
        return True

    except Exception as e:
        logger.error(f"Failed to create or update search index: {e}", exc_info=True)
        return False


def upload_embedded_document_to_search(documents_to_upload: List[Dict[str, Any]]) -> bool:
    """
    Uploads embedded documents to the Azure Search index, flattening complex fields as needed.
    """
    logger.info(f"Uploading {len(documents_to_upload)} embedded documents to search index '{Config.SEARCH_INDEX_NAME}'...")

    search_data_client = azure_clients.search_data_client
    if not search_data_client:
        logger.error("SearchDataClient is not initialized. Check your configuration.")
        return False

    flattened_documents = []

    for doc in documents_to_upload:
        flattened_doc = doc.copy()

        # Flatten 'tables' field from list/object to JSON string or None
        if 'tables' in flattened_doc and flattened_doc['tables']:
            flattened_doc['tables'] = json.dumps(flattened_doc['tables'])
        else:
            flattened_doc['tables'] = None

        # Remove fields not in simplified index schema to avoid upload errors
        fields_to_remove = [
            'hpl_skills', 'cultural_link', 'meaningful_connections',
            'date', 'learning_objective', 'outcomes',
            'criteria', 'vocabulary',
            'questions', 'challenge', 'challenge_prompt', 'challenge_answer', 'answers',
            'summary', 'reflection_notes', 'file_name'  # remove unneeded
        ]
        for field in fields_to_remove:
            flattened_doc.pop(field, None)

        flattened_documents.append(flattened_doc)
        logger.debug(f"Prepared document for upload: {json.dumps(flattened_doc, indent=2)}")

    try:
        results = search_data_client.upload_documents(documents=flattened_documents)
        success_count = sum(1 for r in results if r.succeeded)

        if success_count == len(flattened_documents):
            logger.info(f"✅ Successfully uploaded {success_count} documents.")
            return True
        else:
            logger.warning(f"⚠️ Upload completed with some failures. Succeeded: {success_count}, "
                           f"Failed: {len(flattened_documents) - success_count}")
            for r in results:
                if not r.succeeded:
                    logger.error(f"Failed to upload document with key '{r.key}': {r.error_message}")
            return False

    except Exception as e:
        first_doc_id = flattened_documents[0].get('id', 'N/A') if flattened_documents else 'N/A'
        logger.error(f"Failed to upload embedded documents, starting with ID '{first_doc_id}': {e}", exc_info=True)
        return False


def validate_index_count() -> None:
    """
    Validates the number of indexed documents matches the number of restructured content sections in Cosmos DB.
    Logs detailed statistics per PDF and overall summary.
    """
    logger.info("Starting validation of indexed documents count...")

    search_data_client = azure_clients.search_data_client
    cosmos_db_client = azure_clients.cosmos_db_client

    if not search_data_client or not cosmos_db_client:
        logger.error("Validation aborted: Azure Search or Cosmos DB clients not initialized.")
        return

    try:
        search_count = search_data_client.get_document_count()
        logger.info(f"Total documents in Azure Search index '{Config.SEARCH_INDEX_NAME}': {search_count}")

        database = cosmos_db_client.get_database_client(Config.COSMOS_DB_DATABASE_ID)
        container = database.get_container_client(Config.COSMOS_DB_CONTAINER_ID)

        # Consider using a query such as to check docs with content_sections defined
        query = "SELECT * FROM c WHERE IS_DEFINED(c.content_sections)"

        source_content_sections_total = 0
        total_tables_extracted_overall = 0
        total_text_sections_extracted_overall = 0
        indexed_pdf_details: Dict[str, Dict[str, Any]] = {}

        for item in container.query_items(query=query, enable_cross_partition_query=True):
            restructured_data = item

            if "content_sections" not in restructured_data:
                continue

            pdf_base_name = restructured_data.get("document_id")
            if not pdf_base_name:
                logger.warning(f"Skipping document without 'document_id' in Cosmos DB record ID: {restructured_data.get('id', 'Unknown')}")
                continue

            pdf_file_name = f"{pdf_base_name}.pdf"

            if pdf_file_name not in indexed_pdf_details:
                indexed_pdf_details[pdf_file_name] = {"total_slides_extracted": 0, "tables_found": 0, "text_sections_found": 0}

            num_sections = len(restructured_data["content_sections"])
            source_content_sections_total += num_sections
            indexed_pdf_details[pdf_file_name]["total_slides_extracted"] += num_sections

            for section in restructured_data["content_sections"]:
                if section.get("content") and section["content"].strip():
                    indexed_pdf_details[pdf_file_name]["text_sections_found"] += 1
                    total_text_sections_extracted_overall += 1

                if section.get("tables"):
                    try:
                        parsed_tables = json.loads(section["tables"])
                        if isinstance(parsed_tables, list) and parsed_tables:
                            indexed_pdf_details[pdf_file_name]["tables_found"] += 1
                            total_tables_extracted_overall += 1
                    except Exception as inner_e:
                        logger.warning(f"Error parsing 'tables' for section {section.get('id', 'Unknown')}: {inner_e}")

        logger.info("Queried Cosmos DB for restructured documents.")

        logger.info(f"--- Detailed Statistics Per PDF ({time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}) ---")
        for pdf_name, details in sorted(indexed_pdf_details.items()):
            logger.info(f"PDF: {pdf_name}")
            logger.info(f"  - Total Slides Extracted: {details['total_slides_extracted']}")
            logger.info(f"  - Tables Found: {details['tables_found']}")
            logger.info(f"  - Text Sections Found: {details['text_sections_found']}")

        logger.info(f"--- Overall Ingestion Statistics ---")
        logger.info(f"Indexed documents in search index: {search_count}")
        logger.info(f"Total content sections extracted from source: {source_content_sections_total}")
        logger.info(f"Sections with tables extracted: {total_tables_extracted_overall}")
        logger.info(f"Sections with text extracted: {total_text_sections_extracted_overall}")
        logger.info(f"Unique PDFs processed: {len(indexed_pdf_details)}")

        if search_count == source_content_sections_total:
            logger.info("✅ Validation success: Indexed document count matches source content sections.")
        else:
            logger.warning(f"❌ Validation failure: Indexed documents ({search_count}) do not match "
                           f"content sections ({source_content_sections_total}). Check for skipped uploads.")
        logger.info("--- End of Validation Summary ---")

    except exceptions.CosmosHttpResponseError as e:
        logger.error(f"Cosmos DB HTTP error during validation: {e}", exc_info=True)
    except Exception as e:
        logger.error(f"Unexpected error during index validation: {e}", exc_info=True)
