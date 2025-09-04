import pytest
from unittest.mock import patch, MagicMock
import httpx

from app.embedding import (
    generate_embeddings_for_restructured_document,
    generate_embeddings_with_retry,
    _get_azure_openai_client
)

class TestEmbedding:
    """Test cases for the embedding module"""

    def test_get_azure_openai_client_success(self, mock_env_vars):
        """Test successful Azure OpenAI client initialization"""
        with patch('app.embedding.AzureOpenAI') as mock_azure_openai, \
             patch('app.embedding.httpx.Client') as mock_httpx_client, \
             patch('app.embedding.Config') as mock_config:
            
            mock_config.AZURE_OPENAI_ENDPOINT = "https://test.openai.azure.com/"
            mock_config.AZURE_OPENAI_API_KEY = "test-key"
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            mock_config.AZURE_OPENAI_API_VERSION = "2024-02-01"
            
            mock_client = MagicMock()
            mock_azure_openai.return_value = mock_client
            
            result = _get_azure_openai_client()
            
            assert result == mock_client

    def test_get_azure_openai_client_missing_config(self, mock_env_vars):
        """Test Azure OpenAI client with missing configuration"""
        # Reset the global client to None first
        import app.embedding
        app.embedding._azure_openai_client = None
        
        with patch('app.embedding.Config') as mock_config:
            mock_config.AZURE_OPENAI_ENDPOINT = None
            mock_config.AZURE_OPENAI_API_KEY = "test-key"
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            
            with pytest.raises(EnvironmentError):
                _get_azure_openai_client()

    def test_generate_embeddings_with_retry_success(self, mock_env_vars):
        """Test successful embedding generation with retry"""
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.data = [MagicMock(embedding=[0.1, 0.2, 0.3])]
        mock_client.embeddings.create.return_value = mock_response
        
        result = generate_embeddings_with_retry(mock_client, "test text", "test-model")
        
        assert result == [0.1, 0.2, 0.3]

    def test_generate_embeddings_with_retry_empty_text(self, mock_env_vars):
        """Test embedding generation with empty text"""
        mock_client = MagicMock()
        
        result = generate_embeddings_with_retry(mock_client, "", "test-model")
        
        assert result == []

    def test_generate_embeddings_success(self, mock_env_vars):
        """Test successful embedding generation"""
        with patch('app.embedding._get_azure_openai_client') as mock_get_client, \
             patch('app.embedding.generate_embeddings_with_retry') as mock_generate, \
             patch('app.embedding.Config') as mock_config:
            
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            mock_generate.return_value = [0.1, 0.2, 0.3]
            
            restructured_data = {
                "content_sections": [
                    {
                        "id": "section1",
                        "content": "Test content"
                    }
                ]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            
            assert result is not None
            assert "content_sections" in result
            assert result["content_sections"][0]["content_vector"] == [0.1, 0.2, 0.3]

    def test_generate_embeddings_client_error(self, mock_env_vars):
        """Test embedding generation with client initialization error"""
        with patch('app.embedding._get_azure_openai_client', return_value=None):
            restructured_data = {
                "content_sections": [{"content": "Test content"}]
            }
            result = generate_embeddings_for_restructured_document(restructured_data)
        
        assert result is None

    def test_generate_embeddings_large_batch(self, mock_env_vars):
        """Test embedding generation with large batch"""
        with patch('app.embedding._get_azure_openai_client') as mock_get_client, \
             patch('app.embedding.generate_embeddings_with_retry') as mock_generate, \
             patch('app.embedding.Config') as mock_config:
            
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            mock_generate.return_value = [0.1, 0.2, 0.3]
            
            restructured_data = {
                "content_sections": [{"content": f"Test content {i}"} for i in range(50)]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert len(result["content_sections"]) == 50

    def test_generate_embeddings_special_characters(self, mock_env_vars):
        """Test embedding generation with special characters"""
        with patch('app.embedding._get_azure_openai_client') as mock_get_client, \
             patch('app.embedding.generate_embeddings_with_retry') as mock_generate, \
             patch('app.embedding.Config') as mock_config:
            
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            mock_generate.return_value = [0.1, 0.2, 0.3]
            
            restructured_data = {
                "content_sections": [{"content": "Special chars: @#$%^&*()!"}]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert result["content_sections"][0]["content_vector"] == [0.1, 0.2, 0.3]

    def test_generate_embeddings_unicode(self, mock_env_vars):
        """Test embedding generation with unicode text"""
        with patch('app.embedding._get_azure_openai_client') as mock_get_client, \
             patch('app.embedding.generate_embeddings_with_retry') as mock_generate, \
             patch('app.embedding.Config') as mock_config:
            
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            mock_generate.return_value = [0.1, 0.2, 0.3]
            
            restructured_data = {
                "content_sections": [{"content": "Unicode: 你好世界 🌍"}]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert result["content_sections"][0]["content_vector"] == [0.1, 0.2, 0.3]

    def test_generate_embeddings_mixed_content(self, mock_env_vars):
        """Test embedding generation with mixed content types"""
        with patch('app.embedding._get_azure_openai_client') as mock_get_client, \
             patch('app.embedding.generate_embeddings_with_retry') as mock_generate, \
             patch('app.embedding.Config') as mock_config:
            
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            mock_generate.return_value = [0.1, 0.2, 0.3]
            
            restructured_data = {
                "content_sections": [
                    {"content": "short"},
                    {"content": "medium length text"},
                    {"content": "very long text with multiple sentences"}
                ]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert len(result["content_sections"]) == 3

    def test_generate_embeddings_error_recovery(self, mock_env_vars):
        """Test embedding generation with error recovery"""
        with patch('app.embedding._get_azure_openai_client') as mock_get_client, \
             patch('app.embedding.generate_embeddings_with_retry') as mock_generate, \
             patch('app.embedding.Config') as mock_config:
            
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            # First call fails, returns empty list
            mock_generate.side_effect = [[], [0.1, 0.2, 0.3]]
            
            restructured_data = {
                "content_sections": [{"content": "test text"}]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert "content_sections" in result

