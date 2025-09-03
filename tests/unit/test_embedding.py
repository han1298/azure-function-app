import pytest
from unittest.mock import patch, MagicMock

from app.embedding import generate_embeddings_for_restructured_document

class TestEmbedding:
    """Test cases for the embedding module"""

    def test_generate_embeddings_success(self, mock_env_vars, mock_openai_client):
        """Test successful embedding generation"""
        # Mock the OpenAI client response
        mock_embedding_response = MagicMock()
        mock_embedding_response.data = [MagicMock(embedding=[0.1, 0.2, 0.3])]
        mock_openai_client.embeddings.create.return_value = mock_embedding_response
        
        # Create test input data
        restructured_data = {
            "metadata": {
                "title": "Test Document",
                "source_file": "test.pptx",
                "sharepoint_id": "test-id"
            },
            "content_sections": [
                {
                    "section_id": "section1",
                    "section_type": "text",
                    "content": "Test content",
                    "page_number": 1
                }
            ]
        }
        
        # Call the function
        result = generate_embeddings_for_restructured_document(restructured_data)
        
        # Verify the result
        assert result is not None
        assert "content_sections" in result
        assert len(result["content_sections"]) == 1
        assert "embedding" in result["content_sections"][0]
        assert result["content_sections"][0]["embedding"] == [0.1, 0.2, 0.3]
        
        # Verify the client was called correctly
        mock_openai_client.embeddings.create.assert_called_once()

    def test_generate_embeddings_client_error(self, mock_env_vars):
        """Test embedding generation with client initialization error"""
        with patch('app.embedding.AzureOpenAI', side_effect=Exception("Client error")):
            restructured_data = {
                "metadata": {"title": "Test Document"},
                "content_sections": [{"content": "Test content"}]
            }
            result = generate_embeddings_for_restructured_document(restructured_data)
        
        assert result is None

    def test_generate_embeddings_empty_sections(self, mock_env_vars, mock_openai_client):
        """Test embedding generation with empty content sections"""
        restructured_data = {
            "metadata": {"title": "Test Document"},
            "content_sections": []
        }
        
        result = generate_embeddings_for_restructured_document(restructured_data)
        
        assert result == restructured_data
        mock_openai_client.embeddings.create.assert_not_called()

    def test_generate_embeddings_api_error(self, mock_env_vars, mock_openai_client):
        """Test embedding generation with API error"""
        mock_openai_client.embeddings.create.side_effect = Exception("API error")
        
        restructured_data = {
            "metadata": {"title": "Test Document"},
            "content_sections": [{"content": "Test content"}]
        }
        
        result = generate_embeddings_for_restructured_document(restructured_data)
        
        assert result is None