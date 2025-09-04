import os
import pytest
import importlib
from unittest.mock import patch, MagicMock
from app.storage import (
    _get_blob_service_client,
    create_container,
    initialize_local_storage_dirs,
    upload_file_from_bytes,
    upload_text,
    delete_file
)
import app.config
from app.config import Config
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError


class TestStorage:
    """Test cases for the storage module"""

    def test_get_blob_service_client_success(self, mock_env_vars):
        """Test successful blob service client initialization"""
        importlib.reload(app.config)
        mock_client = MagicMock()
        with patch('app.storage.Config.AZURE_STORAGE_CONNECTION_STRING', "UseDevelopmentStorage=true"):
            with patch('app.storage.BlobServiceClient.from_connection_string', return_value=mock_client):
                client = _get_blob_service_client()
                assert client == mock_client

    def test_get_blob_service_client_no_connection_string(self):
        """Test blob service client initialization with no connection string"""
        with patch.dict(os.environ, {}, clear=True):
            with patch('app.storage.Config.AZURE_STORAGE_CONNECTION_STRING', None):
                client = _get_blob_service_client()
                assert client is None

    def test_get_blob_service_client_value_error(self, mock_env_vars):
        """Test blob service client initialization with invalid connection string"""
        importlib.reload(app.config)
        with patch('app.storage.Config.AZURE_STORAGE_CONNECTION_STRING', "invalid-connection-string"):
            with patch('app.storage.BlobServiceClient.from_connection_string', side_effect=ValueError("Invalid connection string")):
                client = _get_blob_service_client()
                assert client is None

    def test_get_blob_service_client_exception(self, mock_env_vars):
        """Test blob service client initialization with general exception"""
        importlib.reload(app.config)
        with patch('app.storage.Config.AZURE_STORAGE_CONNECTION_STRING', "UseDevelopmentStorage=true"):
            with patch('app.storage.BlobServiceClient.from_connection_string', side_effect=Exception("General error")):
                client = _get_blob_service_client()
                assert client is None

    def test_create_container_local_mode(self, mock_env_vars):
        """Test container creation in local mode"""
        importlib.reload(app.config)
        with patch('app.storage.Config.LOCAL_MODE', True):
            with patch('app.storage.logger.info') as mock_logger:
                result = create_container("test-container")
                assert result is True
                mock_logger.assert_called_once_with("Local mode is enabled. Skipping Azure container creation.")

    def test_create_container_success(self, mock_env_vars, mock_blob_service_client):
        """Test successful container creation"""
        importlib.reload(app.config)
        with patch('app.storage.Config.LOCAL_MODE', False):
            with patch('app.storage._get_blob_service_client', return_value=mock_blob_service_client):
                result = create_container("test-container")
                assert result is True
                mock_blob_service_client.create_container.assert_called_once_with("test-container")

    def test_create_container_already_exists(self, mock_env_vars):
        """Test container creation when container already exists"""
        mock_client = MagicMock()
        mock_client.create_container.side_effect = ResourceExistsError("Container already exists")
        with patch('app.storage.Config.LOCAL_MODE', False):
            with patch('app.storage._get_blob_service_client', return_value=mock_client):
                result = create_container("test-container")
                assert result is True
                mock_client.create_container.assert_called_once_with("test-container")

    def test_create_container_error(self, mock_env_vars):
        """Test container creation with error"""
        mock_client = MagicMock()
        mock_client.create_container.side_effect = Exception("Error creating container")
        with patch('app.storage.Config.LOCAL_MODE', False):
            with patch('app.storage._get_blob_service_client', return_value=mock_client):
                result = create_container("test-container")
                assert result is False
                mock_client.create_container.assert_called_once_with("test-container")

    def test_create_container_no_client(self, mock_env_vars):
        """Test container creation with no blob service client"""
        with patch('app.storage.Config.LOCAL_MODE', False):
            with patch('app.storage._get_blob_service_client', return_value=None):
                result = create_container("test-container")
                assert result is False
