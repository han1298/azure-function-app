import pytest
from unittest.mock import patch, MagicMock

from app.indexing import create_or_update_search_index, upload_embedded_document_to_search

class TestIndexing:
    """Test cases for the indexing module"""

    def test_create_or_update_search_index_success(self, mock_env_vars):
        """Test successful search index creation/update"""
        from azure.core.exceptions import ResourceNotFoundError
        
        with patch('app.indexing.azure_clients') as mock_clients, \
             patch('app.indexing.Config') as mock_config:
            
            mock_config.SEARCH_INDEX_NAME = "test-index"
            mock_index_client = MagicMock()
            mock_clients.search_index_client = mock_index_client
            mock_index_client.get_index.side_effect = ResourceNotFoundError("Index not found")
            mock_index_client.create_index.return_value = MagicMock()
            
            result = create_or_update_search_index()
            
            assert result is True

    def test_upload_embedded_document_to_search_success(self, mock_env_vars):
        """Test successful document upload to search"""
        sections = [
            {
                "id": "section1",
                "content": "Test content",
                "content_vector": [0.1, 0.2, 0.3],
                "document_id": "test-doc"
            }
        ]
        
        with patch('app.indexing.azure_clients') as mock_clients:
            mock_search_client = MagicMock()
            mock_upload_result = MagicMock()
            mock_upload_result.succeeded = True
            mock_upload_result.failed = False
            mock_search_client.upload_documents.return_value = [mock_upload_result]
            mock_clients.search_data_client = mock_search_client
            
            result = upload_embedded_document_to_search(sections)
            
            assert result is True

    def test_upload_embedded_document_to_search_empty(self, mock_env_vars):
        """Test document upload with empty sections"""
        with patch('app.indexing.azure_clients') as mock_clients:
            mock_search_client = MagicMock()
            mock_clients.search_data_client = mock_search_client
            
            result = upload_embedded_document_to_search([])
            
            assert result is True

    def test_upload_embedded_document_to_search_no_client(self, mock_env_vars):
        """Test document upload with no search client"""
        with patch('app.indexing.azure_clients') as mock_clients:
            mock_clients.search_data_client = None
            
            result = upload_embedded_document_to_search([{"id": "test"}])
            
            assert result is False