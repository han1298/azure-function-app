import pytest
from unittest.mock import patch, MagicMock
from app.clients import AzureClients

class TestAzureClients:
    """Test cases for the AzureClients class"""

    def test_init(self):
        """Test AzureClients initialization"""
        client = AzureClients()
        assert client.config.connection_timeout == 30
        assert client.config.read_timeout == 60

    @patch('app.clients.Config')
    def test_search_index_client_success(self, mock_config, mock_env_vars):
        """Test successful search index client initialization"""
        mock_config.SEARCH_ENDPOINT = "https://test.search.windows.net"
        mock_config.SEARCH_KEY = "test-key"
        
        with patch('app.clients.SearchIndexClient') as mock_client:
            client = AzureClients()
            result = client.search_index_client
            
            mock_client.assert_called_once()
            assert result is not None

    @patch('app.clients.Config')
    def test_search_data_client_success(self, mock_config, mock_env_vars):
        """Test successful search data client initialization"""
        mock_config.SEARCH_ENDPOINT = "https://test.search.windows.net"
        mock_config.SEARCH_KEY = "test-key"
        mock_config.SEARCH_INDEX_NAME = "test-index"
        
        with patch('app.clients.SearchClient') as mock_client:
            client = AzureClients()
            result = client.search_data_client
            
            mock_client.assert_called_once()
            assert result is not None

    @patch('app.clients.Config')
    def test_blob_service_client_success(self, mock_config, mock_env_vars):
        """Test successful blob service client initialization"""
        mock_config.AZURE_STORAGE_CONNECTION_STRING = "test-connection-string"
        
        with patch('app.clients.BlobServiceClient') as mock_client:
            client = AzureClients()
            result = client.blob_service_client
            
            mock_client.from_connection_string.assert_called_once()
            assert result is not None

    @patch('app.clients.Config')
    def test_get_blob_container_client_success(self, mock_config, mock_env_vars):
        """Test successful blob container client retrieval"""
        mock_config.AZURE_STORAGE_CONNECTION_STRING = "test-connection-string"
        
        mock_service_client = MagicMock()
        mock_container_client = MagicMock()
        mock_container_client.exists.return_value = True
        mock_service_client.get_container_client.return_value = mock_container_client
        
        with patch('app.clients.BlobServiceClient') as mock_blob_client:
            mock_blob_client.from_connection_string.return_value = mock_service_client
            
            client = AzureClients()
            result = client.get_blob_container_client("test-container")
            
            assert result is not None
            mock_service_client.get_container_client.assert_called_with("test-container")



    @patch('app.clients.Config')
    def test_search_index_client_missing_config(self, mock_config, mock_env_vars):
        """Test search index client with missing configuration"""
        mock_config.SEARCH_ENDPOINT = None
        mock_config.SEARCH_KEY = None
        
        client = AzureClients()
        client._search_index_client = None  # Reset cache
        result = client.search_index_client
        
        assert result is None

    @patch('app.clients.Config')
    def test_search_data_client_missing_config(self, mock_config, mock_env_vars):
        """Test search data client with missing configuration"""
        mock_config.SEARCH_ENDPOINT = None
        mock_config.SEARCH_KEY = None
        mock_config.SEARCH_INDEX_NAME = None
        
        client = AzureClients()
        client._search_data_client = None  # Reset cache
        result = client.search_data_client
        
        assert result is None

    @patch('app.clients.Config')
    def test_blob_service_client_missing_config(self, mock_config, mock_env_vars):
        """Test blob service client with missing configuration"""
        mock_config.AZURE_STORAGE_CONNECTION_STRING = None
        
        client = AzureClients()
        client._blob_service_client = None  # Reset cache
        result = client.blob_service_client
        
        assert result is None

    @patch('app.clients.Config')
    def test_search_index_client_initialization_error(self, mock_config, mock_env_vars):
        """Test search index client initialization error"""
        mock_config.SEARCH_ENDPOINT = "https://test.search.windows.net"
        mock_config.SEARCH_KEY = "test-key"
        
        with patch('app.clients.SearchIndexClient', side_effect=Exception("Init error")):
            client = AzureClients()
            client._search_index_client = None  # Reset cache
            result = client.search_index_client
            
            assert result is None

    @patch('app.clients.Config')
    def test_blob_service_client_initialization_error(self, mock_config, mock_env_vars):
        """Test blob service client initialization error"""
        mock_config.AZURE_STORAGE_CONNECTION_STRING = "test-connection-string"
        
        with patch('app.clients.BlobServiceClient.from_connection_string', side_effect=Exception("Init error")):
            client = AzureClients()
            client._blob_service_client = None  # Reset cache
            result = client.blob_service_client
            
            assert result is None

