import os
import logging
from typing import Any, Dict, Optional
from azure.cosmos.exceptions import CosmosResourceNotFoundError
from app.clients import azure_clients
from app.config import Config

logger = logging.getLogger(__name__)

def get_cosmos_container() -> Optional[Any]:
    """
    Retrieves the Cosmos DB container client based on configuration.
    Returns None if the client or container is not available.
    """
    cosmos_db_client = azure_clients.cosmos_db_client
    if not cosmos_db_client:
        return None

    try:
        database = cosmos_db_client.get_database_client(Config.COSMOS_DB_DATABASE_NAME)
        container = database.get_container_client(Config.COSMOS_DB_CONTAINER_NAME)
        return container
    except CosmosResourceNotFoundError as e:
        logger.error(f"Cosmos DB resource not found. Check database and container names: {e}", exc_info=True)
        return None
    except Exception as e:
        logger.error(f"Failed to get Cosmos DB container client: {e}", exc_info=True)
        return None

def upsert_item(item: Dict[str, Any]) -> None:
    """
    Inserts or updates an item in the Cosmos DB container.
    """
    container = get_cosmos_container()
    if not container:
        logger.warning("Cosmos DB container not available. Skipping upsert operation.")
        return

    try:
        container.upsert_item(body=item)
        logger.info(f"Successfully upserted item with id '{item.get('id', 'N/A')}' to Cosmos DB.")
    except Exception as e:
        logger.error(f"Failed to upsert item to Cosmos DB: {e}", exc_info=True)