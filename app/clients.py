import os
import logging
from typing import Optional
from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.cosmos import CosmosClient
from azure.storage.blob import BlobServiceClient, ContainerClient
from app.config import Config 

logger = logging.getLogger(__name__)

class AzureClients:
    _search_index_client = None
    _search_data_client = None
    _cosmos_db_client = None
    _blob_service_client = None
    # Dictionary to store container clients, keyed by container name
    _blob_container_clients = {} 

    def __init__(self):
        # Clients are now initialized via properties or explicit methods
        pass

    @property
    def search_index_client(self):
        if self._search_index_client is None:
            if Config.SEARCH_ENDPOINT and Config.SEARCH_KEY:
                try:
                    self._search_index_client = SearchIndexClient(Config.SEARCH_ENDPOINT, AzureKeyCredential(Config.SEARCH_KEY))
                    logger.info("Azure Search Index Client initialized.")
                except Exception as e:
                    logger.error(f"Failed to initialize Azure Search Index Client: {e}", exc_info=True)
            else:
                logger.warning("Azure Search Endpoint or Key is missing. Search Index Client not initialized.")
        return self._search_index_client

    @property
    def search_data_client(self):
        if self._search_data_client is None:
            if Config.SEARCH_ENDPOINT and Config.SEARCH_KEY and Config.SEARCH_INDEX_NAME:
                try:
                    self._search_data_client = SearchClient(Config.SEARCH_ENDPOINT, Config.SEARCH_INDEX_NAME, AzureKeyCredential(Config.SEARCH_KEY))
                    logger.info("Azure Search Data Client initialized.")
                except Exception as e:
                    logger.error(f"Failed to initialize Azure Search Data Client: {e}", exc_info=True)
            else:
                logger.warning("Azure Search Endpoint, Key, or Index Name is missing. Search Data Client not initialized.")
        return self._search_data_client

    @property
    def cosmos_db_client(self):
        if self._cosmos_db_client is None:
            # Initialize Cosmos DB client only if all required configs are present
            if Config.COSMOS_DB_ENDPOINT and Config.COSMOS_DB_KEY and \
               Config.COSMOS_DB_DATABASE_ID and Config.COSMOS_DB_CONTAINER_ID:
                try:
                    self._cosmos_db_client = CosmosClient(Config.COSMOS_DB_ENDPOINT, Config.COSMOS_DB_KEY)
                    logger.info("Azure Cosmos DB Client initialized.")
                except Exception as e:
                    logger.error(f"Failed to initialize Azure Cosmos DB Client: {e}", exc_info=True)
            else:
                logger.warning("Cosmos DB configuration is incomplete. Cosmos DB Client not initialized.")
        return self._cosmos_db_client

    @property
    def blob_service_client(self):
        if self._blob_service_client is None:
            if Config.AZURE_STORAGE_CONNECTION_STRING:
                try:
                    self._blob_service_client = BlobServiceClient.from_connection_string(Config.AZURE_STORAGE_CONNECTION_STRING)
                    logger.info("Azure Blob Service Client initialized.")
                except Exception as e:
                    logger.error(f"Failed to initialize Azure Blob Service Client: {e}", exc_info=True)
            else:
                logger.warning("Azure Storage Connection String is missing. Blob Service Client not initialized.")
        return self._blob_service_client
    
    def get_blob_container_client(self, container_name: str) -> Optional[ContainerClient]:
        """
        Retrieves a Blob Container Client. Initializes it if not already done.
        Caches initialized container clients.
        """
        if container_name not in self._blob_container_clients:
            service_client = self.blob_service_client
            if not service_client:
                logger.error(f"Blob Service Client not available. Cannot get container client for '{container_name}'.")
                return None
            try:
                container_client = service_client.get_container_client(container_name)
                # Check if container exists, create if not (optional, but good for robustness)
                if not container_client.exists():
                    container_client.create_container()
                    logger.info(f"Blob container '{container_name}' created.")
                self._blob_container_clients[container_name] = container_client
                logger.info(f"Blob Container Client for '{container_name}' initialized.")
            except Exception as e:
                logger.error(f"Failed to initialize Blob Container Client for '{container_name}': {e}", exc_info=True)
                return None
        return self._blob_container_clients.get(container_name)


azure_clients = AzureClients()

