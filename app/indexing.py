import json
import os
import logging
import re
from typing import List, Dict, Any, Optional
from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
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
from azure.storage.blob import BlobServiceClient
from openai import AzureOpenAI, APIConnectionError, AuthenticationError, BadRequestError
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# --- Logging Configuration ---
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# --- Configuration ---
class Config:
    SEARCH_ENDPOINT = os.getenv("AZURE_SEARCH_ENDPOINT")
    SEARCH_KEY = os.getenv("AZURE_SEARCH_KEY")
    SEARCH_INDEX_NAME = os.getenv("AZURE_SEARCH_INDEX_NAME")
    AZURE_OPENAI_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")
    AZURE_OPENAI_KEY = os.getenv("AZURE_OPENAI_KEY")
    AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME", "text-embedding-ada-002")
    AZURE_OPENAI_EMBEDDING_DIMENSIONS = int(os.getenv("AZURE_OPENAI_EMBEDDING_DIMENSIONS", 1536))
    AZURE_STORAGE_CONNECTION_STRING = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
    AZURE_STORAGE_CONTAINER_NAME = os.getenv("AZURE_STORAGE_CONTAINER_NAME")

    @classmethod
    def get_required_config(cls, var_name: str) -> str:
        value = getattr(cls, var_name)
        if value is None:
            raise EnvironmentError(f"Missing required environment variable for {var_name}.")
        return value

    @classmethod
    def validate_all(cls):
        required_vars = [
            "SEARCH_ENDPOINT",
            "SEARCH_KEY",
            "AZURE_OPENAI_ENDPOINT",
            "AZURE_OPENAI_KEY",
            "AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME",
            "AZURE_STORAGE_CONNECTION_STRING",
            "AZURE_STORAGE_CONTAINER_NAME"
        ]
        missing = [var for var in required_vars if getattr(cls, var) is None]
        if missing:
            raise EnvironmentError(f"Missing configuration for: {', '.join(sorted(list(set(missing))))}.")

# --- Azure Client Management ---
class AzureClients:
    _search_credential: Optional[AzureKeyCredential] = None
    _search_index_client: Optional[SearchIndexClient] = None
    _search_data_client: Optional[SearchClient] = None
    _openai_client: Optional[AzureOpenAI] = None
    _blob_service_client: Optional[BlobServiceClient] = None

    @property
    def search_credential(self) -> Optional[AzureKeyCredential]:
        if self._search_credential is None:
            try:
                key = Config.get_required_config("SEARCH_KEY")
                self._search_credential = AzureKeyCredential(key)
            except EnvironmentError as e:
                logger.error(f"Missing config for Azure Search credentials: {e}")
        return self._search_credential

    @property
    def search_index_client(self) -> Optional[SearchIndexClient]:
        if self._search_index_client is None:
            if self.search_credential:
                try:
                    endpoint = Config.get_required_config("SEARCH_ENDPOINT")
                    self._search_index_client = SearchIndexClient(endpoint, self.search_credential)
                    logger.info("SearchIndexClient initialized.")
                except Exception as e:
                    logger.error(f"Failed to initialize SearchIndexClient: {e}", exc_info=True)
            else:
                logger.warning("Search credentials not available, cannot initialize SearchIndexClient.")
        return self._search_index_client

    def get_search_data_client(self, index_name: str) -> Optional[SearchClient]:
        if self.search_credential:
            try:
                endpoint = Config.get_required_config("SEARCH_ENDPOINT")
                return SearchClient(endpoint, index_name, self.search_credential)
            except Exception as e:
                logger.error(f"Failed to initialize SearchClient: {e}", exc_info=True)
        logger.warning("Search credentials not available, cannot initialize SearchClient.")
        return None

    @property
    def openai_client(self) -> Optional[AzureOpenAI]:
        if self._openai_client is None:
            try:
                endpoint = Config.get_required_config("AZURE_OPENAI_ENDPOINT")
                key = Config.get_required_config("AZURE_OPENAI_KEY")
                api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-01")
                self._openai_client = AzureOpenAI(azure_endpoint=endpoint, api_key=key, api_version=api_version)
                self._openai_client.models.list()
                logger.info("AzureOpenAI client initialized and connected.")
            except Exception as e:
                logger.error(f"Failed to initialize AzureOpenAI client: {e}. Embeddings will not be generated.", exc_info=True)
                self._openai_client = None
        return self._openai_client
    
    @property
    def blob_service_client(self) -> Optional[BlobServiceClient]:
        if self._blob_service_client is None:
            try:
                connection_string = Config.get_required_config("AZURE_STORAGE_CONNECTION_STRING")
                self._blob_service_client = BlobServiceClient.from_connection_string(connection_string)
                logger.info("BlobServiceClient initialized.")
            except EnvironmentError as e:
                logger.error(f"Missing config for Blob Storage credentials: {e}")
            except Exception as e:
                logger.error(f"Failed to initialize BlobServiceClient: {e}", exc_info=True)
        return self._blob_service_client

azure_clients = AzureClients()

# --- Indexing Functions ---
def generate_embeddings(text: str) -> Optional[List[float]]:
    if azure_clients.openai_client is None:
        logger.error("OpenAI client not initialized.")
        return None
    if not text:
        text = " "
    try:
        response = azure_clients.openai_client.embeddings.create(input=text, model=Config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME)
        return response.data[0].embedding
    except Exception as e:
        logger.error(f"Error generating embedding for text: {e}", exc_info=True)
        return None

def create_search_index() -> None:
    search_index_client = azure_clients.search_index_client
    if not search_index_client:
        return
    index_name = Config.SEARCH_INDEX_NAME
    try:
        logger.info(f"Creating search index '{index_name}'...")
        fields = [
            SearchField(name="id", type=SearchFieldDataType.String, key=True),
            SearchableField(name="source_pdf_filename", type=SearchFieldDataType.String, filterable=True, sortable=True, facetable=True),
            SimpleField(name="slide_number", type=SearchFieldDataType.Int32, filterable=True, sortable=True),
            SearchableField(name="section_title", type=SearchFieldDataType.String, filterable=True),
            SearchableField(name="content", type=SearchFieldDataType.String),
            SearchField(name="content_vector", type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                        vector_search_dimensions=Config.AZURE_OPENAI_EMBEDDING_DIMENSIONS,
                        vector_search_profile_name="my-vector-profile",
                        searchable=True),
        ]
        vector_search = VectorSearch(profiles=[VectorSearchProfile(name="my-vector-profile", algorithm_configuration_name="my-hnsw-config")], algorithms=[HnswAlgorithmConfiguration(name="my-hnsw-config")])
        index = SearchIndex(name=index_name, fields=fields, vector_search=vector_search)
        search_index_client.create_or_update_index(index=index)
        logger.info(f"Index '{index_name}' created or updated successfully.")
    except Exception as e:
        logger.error(f"Failed to create or update search index: {e}", exc_info=True)

def index_restructured_data(restructured_data_object: Dict[str, Any]) -> int:
    search_data_client = azure_clients.get_search_data_client(Config.SEARCH_INDEX_NAME)
    if not search_data_client:
        return 0
    
    documents_to_upload = []
    
    document_id_prefix = restructured_data_object.get("document_id")
    source_filename = restructured_data_object.get("metadata", {}).get("source_pdf_filename")
    
    if not document_id_prefix or not source_filename:
        logger.error("Restructured data object is missing 'document_id' or 'source_pdf_filename'. Cannot index.")
        return 0

    content_sections = restructured_data_object.get("content_sections", [])
    
    for section in content_sections:
        try:
            section_id = f"{document_id_prefix}_{section.get('page_number')}"
            
            content_list = []
            section_title = section.get('section_title', '')
            
            if section_title and not re.match(r'^Slide \d+$', section_title, re.IGNORECASE):
                content_list.append(section_title)

            if isinstance(section.get('full_text'), str):
                 content_list.append(section['full_text'])
            
            def extract_nested_content(obj):
                if isinstance(obj, dict):
                    for value in obj.values():
                        if isinstance(value, (dict, list)):
                            extract_nested_content(value)
                        elif isinstance(value, str):
                            content_list.append(value)
                elif isinstance(obj, list):
                    for item in obj:
                        extract_nested_content(item)

            if section.get('content') and isinstance(section['content'], dict):
                extract_nested_content(section['content'])
            
            content_text = " ".join(content_list).strip()
            
            embedding = generate_embeddings(content_text)
            
            if embedding:
                documents_to_upload.append({
                    "id": section_id,
                    "source_pdf_filename": source_filename,
                    "slide_number": section.get('page_number'),
                    "section_title": section.get('section_title'),
                    "section_type": section.get('section_type'),
                    "content": content_text,
                    "content_vector": embedding
                })
            else:
                logger.warning(f"Could not generate embedding for section with ID '{section_id}' from '{source_filename}'. Skipping.")
        except Exception as e:
            logger.error(f"Failed to prepare document for indexing: {e}", exc_info=True)

    if not documents_to_upload:
        logger.info("No documents to upload for this file. Indexing process finished.")
        return 0
    try:
        results = search_data_client.upload_documents(documents=documents_to_upload)
        success_count = sum(1 for result in results if result.succeeded)
        logger.info(f"Successfully updated/indexed {success_count} of {len(documents_to_upload)} documents.")
        return success_count
    except Exception as e:
        logger.error(f"Failed to upload documents to search index: {e}", exc_info=True)
        return 0

def validate_indexing():
    """Validates that the number of indexed documents matches the number of source sections."""
    logger.info("Starting indexing validation...")
    
    search_data_client = azure_clients.get_search_data_client(Config.SEARCH_INDEX_NAME)
    blob_service_client = azure_clients.blob_service_client

    if not search_data_client or not blob_service_client:
        logger.error("Cannot perform validation. Azure clients not initialized.")
        return

    try:
        # Get count from search index
        search_count = search_data_client.get_document_count()
        logger.info(f"Total documents found in search index '{Config.SEARCH_INDEX_NAME}': {search_count}")

        # Get count from source JSON files
        source_count = 0
        container_client = blob_service_client.get_container_client(Config.AZURE_STORAGE_CONTAINER_NAME)
        blob_list = container_client.list_blobs()
        
        for blob in blob_list:
            if blob.name.endswith("_restructured.json"):
                try:
                    blob_client = container_client.get_blob_client(blob.name)
                    blob_data = blob_client.download_blob().readall()
                    restructured_data = json.loads(blob_data.decode('utf-8'))
                    if restructured_data and "content_sections" in restructured_data:
                        source_count += len(restructured_data["content_sections"])
                except Exception as e:
                    logger.error(f"Error reading source file '{blob.name}' during validation: {e}")
        
        logger.info(f"Total content sections found in source files: {source_count}")

        # Compare counts
        if search_count == source_count:
            logger.info("✅ Validation successful: The number of indexed documents matches the number of source sections.")
        else:
            logger.warning(f"❌ Validation failed: Mismatch found. Indexed documents ({search_count}) do not match source sections ({source_count}).")
            logger.warning("This could be due to files that failed to index or sections that were skipped.")

    except Exception as e:
        logger.error(f"An error occurred during validation: {e}", exc_info=True)


def main():
    try:
        Config.validate_all()
    except EnvironmentError as e:
        logger.error(e)
        return
    
    search_index_client = azure_clients.search_index_client
    if search_index_client:
        try:
            search_index_client.get_index(Config.SEARCH_INDEX_NAME)
            logger.info(f"Index '{Config.SEARCH_INDEX_NAME}' already exists. Skipping recreation.")
        except ResourceNotFoundError:
            logger.info(f"Index '{Config.SEARCH_INDEX_NAME}' not found. Creating a new one...")
            create_search_index()
    else:
        logger.error("SearchIndexClient is not initialized, cannot check for index existence.")
        return

    blob_service_client = azure_clients.blob_service_client
    if not blob_service_client:
        return

    try:
        container_client = blob_service_client.get_container_client(Config.AZURE_STORAGE_CONTAINER_NAME)
        blob_list = container_client.list_blobs()
        
        restructured_data_files = [blob.name for blob in blob_list if blob.name.endswith("_restructured.json")]
        
        if not restructured_data_files:
            logger.warning("No restructured JSON files found in the blob container.")
            return

        for file_name in restructured_data_files:
            logger.info(f"Processing file: {file_name}")
            try:
                blob_client = container_client.get_blob_client(file_name)
                blob_data = blob_client.download_blob().readall()
                restructured_data = json.loads(blob_data.decode('utf-8'))

                if restructured_data:
                    success_count = index_restructured_data(restructured_data)
                    logger.info(f"Indexing of '{file_name}' finished. {success_count} documents were successfully indexed in index '{Config.SEARCH_INDEX_NAME}'.")
                else:
                    logger.warning(f"No restructured data in file '{file_name}'. Skipping.")
            except Exception as e:
                logger.error(f"An error occurred while processing blob '{file_name}': {e}", exc_info=True)

    except Exception as e:
        logger.error(f"An error occurred while accessing blob storage: {e}", exc_info=True)
        return
    
    # Call the validation function after all files have been processed
    validate_indexing()


if __name__ == "__main__":
    main()