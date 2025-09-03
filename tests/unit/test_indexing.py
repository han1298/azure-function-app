import pytest
from unittest.mock import patch, MagicMock

from app.indexing import create_or_update_search_index, upload_embedded_document_to_search

class TestIndexing:
    """Test cases for the indexing module"""

    def test_create_or_update_search_index_success(self, mock_env_vars, mock_search_client):
        """Test successful search index creation/update"""
        with patch('app.indexing.SearchIndexClient', return_value=mock_search_client):
            result = create_or_update_search_index()
        
        assert result is True
        mock_search_client.create_or_update_index.assert_called_once()

    def test_create_or_update_search_index_error(self, mock_env_vars):
        """Test search index creation/update with error"""
        mock_client = MagicMock()
        mock_client.create_or_update_index.side_effect = Exception("Index creation error")
        
        with patch('app.indexing.SearchIndexClient', return_value=mock_client):
            result = create_or_update_search_index()
        
        assert result is False
        mock_client.create_or_update_index.assert_called_once()

    def test_upload_embedded_document_to_search_success(self, mock_env_vars, mock_search_client):
        """Test successful document upload to search"""
        # Create test sections
        sections = [
            {
                "section_id": "section1",
                "content": "Test content",
                "embedding": [0.1, 0.2, 0.3],
                "metadata": {"title": "Test Document"}
            }
        ]
        
        # Call the function
        with patch('app.indexing.SearchClient', return_value=mock_search_client):
            result = upload_embedded_document_to_search(sections)
        
        assert result is True
        mock_search_client.upload_documents.assert_called_once()

    def test_upload_embedded_document_to_search_empty(self, mock_env_vars):
        """Test document upload with empty sections"""
        result = upload_embedded_document_to_search([])
        
        assert result is True

    def test_upload_embedded_document_to_search_error(self, mock_env_vars):
        """Test document upload with error"""
        mock_client = MagicMock()
        mock_client.upload_documents.side_effect = Exception("Upload error")
        
        sections = [{"section_id": "section1", "content": "Test content"}]
        
        with patch('app.indexing.SearchClient', return_value=mock_client):
            result = upload_embedded_document_to_search(sections)
        
        assert result is False
        mock_client.upload_documents.assert_called_once()