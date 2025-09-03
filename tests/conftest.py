import os
import sys
import pytest
from unittest.mock import MagicMock, patch

# Add the project root directory to the Python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

@pytest.fixture
def mock_env_vars():
    """Fixture to mock environment variables for testing"""
    with patch.dict(os.environ, {
        # Azure Storage
        'AZURE_STORAGE_CONNECTION_STRING': 'DefaultEndpointsProtocol=https;AccountName=test;AccountKey=test;EndpointSuffix=core.windows.net',
        'AZURE_STORAGE_CONTAINER_NAME': 'test-container',
        'BRONZE_CONTAINER_NAME': 'test-bronze',
        'SILVER_CONTAINER_NAME': 'test-silver',
        'GOLD_CONTAINER_NAME': 'test-gold',
        
        # Azure Search
        'SEARCH_ENDPOINT': 'https://test-search.search.windows.net',
        'SEARCH_KEY': 'test-search-key',
        'SEARCH_INDEX_NAME': 'test-index',
        
        # Azure OpenAI
        'AZURE_OPENAI_ENDPOINT': 'https://test-openai.openai.azure.com/',
        'AZURE_OPENAI_API_KEY': 'test-openai-key',
        'AZURE_OPENAI_API_VERSION': '2024-02-01',
        'AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME': 'test-embedding',
        'AZURE_OPENAI_EMBEDDING_DIMENSIONS': '1536',
        
        # Document Intelligence
        'DI_ENDPOINT': 'https://test-di.cognitiveservices.azure.com/',
        'DI_API_KEY': 'test-di-key',
        
        # SharePoint (Microsoft Graph API)
        'TENANT_ID': 'test-tenant-id',
        'CLIENT_ID': 'test-client-id',
        'CLIENT_SECRET': 'test-client-secret',
        'SITE_HOSTNAME': 'test.sharepoint.com',
        'SITE_PATH': '/sites/test',
        'SHAREPOINT_SITE_ID': 'test-site-id',
        'SHAREPOINT_LIST_ID': 'test-list-id',
        
        # Delta sync
        'ID_MAPPING_BLOB': 'test-id-mapping.json',
        'DELTA_TOKEN_BLOB': 'test-delta-token.json',
        'FOLDER_PATH': 'Documents/Test',
        
        # PostgreSQL
        'POSTGRES_ENABLED': 'false',
        'POSTGRES_CONNECTION_STRING': 'postgresql://test:test@localhost:5432/test',
        'POSTGRES_DOCUMENTS_TABLE': 'test_documents',
        'POSTGRES_SECTIONS_TABLE': 'test_sections',
        
        # HTTP timeout
        'HTTP_TIMEOUT': '30',
    }) as patched_env:
        yield patched_env

@pytest.fixture
def mock_blob_service_client():
    """Fixture to mock Azure Blob Service Client"""
    mock_client = MagicMock()
    with patch('azure.storage.blob.BlobServiceClient.from_connection_string', return_value=mock_client):
        yield mock_client

@pytest.fixture
def mock_search_client():
    """Fixture to mock Azure Search Client"""
    mock_client = MagicMock()
    with patch('azure.search.documents.SearchClient', return_value=mock_client):
        yield mock_client

@pytest.fixture
def mock_openai_client():
    """Fixture to mock Azure OpenAI Client"""
    mock_client = MagicMock()
    with patch('openai.AzureOpenAI', return_value=mock_client):
        yield mock_client

@pytest.fixture
def mock_document_intelligence_client():
    """Fixture to mock Document Intelligence Client"""
    mock_client = MagicMock()
    with patch('azure.ai.documentintelligence.DocumentIntelligenceClient', return_value=mock_client):
        yield mock_client

@pytest.fixture
def mock_http_response():
    """Fixture to create a mock HTTP response"""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {}
    return mock_response