import pytest
from unittest.mock import patch, MagicMock
import httpx
import json

from app.embedding import (
    generate_embeddings_for_restructured_document,
    generate_embeddings_with_retry,
    _get_azure_openai_client
)

class TestEmbedding:
    """Test cases for the embedding module"""

    def test_get_azure_openai_client_success(self, mock_env_vars):
        """Test successful Azure OpenAI client initialization"""
        # Reset global client
        import app.embedding
        app.embedding._azure_openai_client = None
        
        with patch('app.embedding.AzureOpenAI') as mock_azure_openai, \
             patch('app.embedding.httpx.Client') as mock_httpx_client, \
             patch('app.embedding.Config') as mock_config:
            
            mock_config.AZURE_OPENAI_ENDPOINT = "https://test.openai.azure.com/"
            mock_config.AZURE_OPENAI_API_KEY = "test-key-1234"
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            mock_config.AZURE_OPENAI_API_VERSION = "2024-02-01"
            mock_config.AZURE_OPENAI_EMBEDDING_DIMENSIONS = 1536
            
            mock_client = MagicMock()
            mock_azure_openai.return_value = mock_client
            
            # Test the function directly without mocking openai module
            result = _get_azure_openai_client()
            
            assert result == mock_client
            mock_httpx_client.assert_called_once_with(proxies={})

    def test_get_azure_openai_client_missing_endpoint(self, mock_env_vars):
        """Test Azure OpenAI client with missing endpoint"""
        import app.embedding
        app.embedding._azure_openai_client = None
        
        with patch('app.embedding.Config') as mock_config:
            mock_config.AZURE_OPENAI_ENDPOINT = None
            mock_config.AZURE_OPENAI_API_KEY = "test-key"
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            
            with pytest.raises(EnvironmentError, match="Azure OpenAI configuration for embeddings is incomplete"):
                _get_azure_openai_client()

    def test_get_azure_openai_client_missing_api_key(self, mock_env_vars):
        """Test Azure OpenAI client with missing API key"""
        import app.embedding
        app.embedding._azure_openai_client = None
        
        with patch('app.embedding.Config') as mock_config:
            mock_config.AZURE_OPENAI_ENDPOINT = "https://test.openai.azure.com/"
            mock_config.AZURE_OPENAI_API_KEY = None
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            
            with pytest.raises(EnvironmentError, match="Azure OpenAI configuration for embeddings is incomplete"):
                _get_azure_openai_client()

    def test_get_azure_openai_client_missing_deployment_name(self, mock_env_vars):
        """Test Azure OpenAI client with missing deployment name"""
        import app.embedding
        app.embedding._azure_openai_client = None
        
        with patch('app.embedding.Config') as mock_config:
            mock_config.AZURE_OPENAI_ENDPOINT = "https://test.openai.azure.com/"
            mock_config.AZURE_OPENAI_API_KEY = "test-key"
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = None
            
            with pytest.raises(EnvironmentError, match="Azure OpenAI configuration for embeddings is incomplete"):
                _get_azure_openai_client()

    def test_get_azure_openai_client_initialization_error(self, mock_env_vars):
        """Test Azure OpenAI client initialization error"""
        import app.embedding
        app.embedding._azure_openai_client = None
        
        with patch('app.embedding.AzureOpenAI') as mock_azure_openai, \
             patch('app.embedding.httpx.Client'), \
             patch('app.embedding.Config') as mock_config:
            
            mock_config.AZURE_OPENAI_ENDPOINT = "https://test.openai.azure.com/"
            mock_config.AZURE_OPENAI_API_KEY = "test-key-1234"
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            mock_config.AZURE_OPENAI_API_VERSION = "2024-02-01"
            mock_config.AZURE_OPENAI_EMBEDDING_DIMENSIONS = 1536
            
            mock_azure_openai.side_effect = Exception("Client initialization failed")
            
            # Test the function directly without mocking openai module
            with pytest.raises(Exception, match="Client initialization failed"):
                _get_azure_openai_client()

    def test_get_azure_openai_client_reuse_existing(self, mock_env_vars):
        """Test reusing existing Azure OpenAI client"""
        mock_client = MagicMock()
        
        import app.embedding
        app.embedding._azure_openai_client = mock_client
        
        result = _get_azure_openai_client()
        assert result == mock_client

    def test_generate_embeddings_with_retry_success(self, mock_env_vars):
        """Test successful embedding generation with retry"""
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.data = [MagicMock(embedding=[0.1, 0.2, 0.3])]
        mock_client.embeddings.create.return_value = mock_response
        
        result = generate_embeddings_with_retry(mock_client, "test text", "test-model")
        
        assert result == [0.1, 0.2, 0.3]
        mock_client.embeddings.create.assert_called_once_with(input="test text", model="test-model")

    def test_generate_embeddings_with_retry_empty_text(self, mock_env_vars):
        """Test embedding generation with empty text"""
        mock_client = MagicMock()
        
        result = generate_embeddings_with_retry(mock_client, "", "test-model")
        assert result == []
        mock_client.embeddings.create.assert_not_called()

    def test_generate_embeddings_with_retry_whitespace_text(self, mock_env_vars):
        """Test embedding generation with whitespace-only text"""
        mock_client = MagicMock()
        
        result = generate_embeddings_with_retry(mock_client, "   \n\t   ", "test-model")
        assert result == []
        mock_client.embeddings.create.assert_not_called()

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

    def test_generate_embeddings_missing_deployment_name(self, mock_env_vars):
        """Test embedding generation with missing deployment name"""
        with patch('app.embedding._get_azure_openai_client') as mock_get_client, \
             patch('app.embedding.Config') as mock_config:
            
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = None
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            
            restructured_data = {
                "content_sections": [{"content": "Test content"}]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert result is None

    def test_generate_embeddings_no_content_sections(self, mock_env_vars):
        """Test embedding generation with no content sections"""
        with patch('app.embedding._get_azure_openai_client') as mock_get_client, \
             patch('app.embedding.Config') as mock_config:
            
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            
            restructured_data = {}
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert result == restructured_data

    def test_generate_embeddings_empty_content_sections(self, mock_env_vars):
        """Test embedding generation with empty content sections"""
        with patch('app.embedding._get_azure_openai_client') as mock_get_client, \
             patch('app.embedding.Config') as mock_config:
            
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            
            restructured_data = {"content_sections": []}
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert result == restructured_data

    def test_generate_embeddings_fallback_to_section_title(self, mock_env_vars):
        """Test embedding generation fallback to section title"""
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
                        "content": "",
                        "section_title": "Test Title"
                    }
                ]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            
            assert result["content_sections"][0]["content_vector"] == [0.1, 0.2, 0.3]
            mock_generate.assert_called_with(mock_client, "Title: Test Title", "test-deployment")

    def test_generate_embeddings_with_tables_list(self, mock_env_vars):
        """Test embedding generation with table data as list"""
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
                        "content": "",
                        "tables": [
                            [["Row1Col1", "Row1Col2"], ["Row2Col1", "Row2Col2"]]
                        ]
                    }
                ]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert result["content_sections"][0]["content_vector"] == [0.1, 0.2, 0.3]

    def test_generate_embeddings_with_tables_html(self, mock_env_vars):
        """Test embedding generation with table HTML content"""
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
                        "content": "",
                        "tables": [
                            {"html_content": "<table><tr><td>Cell1</td></tr></table>"}
                        ]
                    }
                ]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert result["content_sections"][0]["content_vector"] == [0.1, 0.2, 0.3]

    def test_generate_embeddings_with_tables_json_string(self, mock_env_vars):
        """Test embedding generation with table data as JSON string"""
        with patch('app.embedding._get_azure_openai_client') as mock_get_client, \
             patch('app.embedding.generate_embeddings_with_retry') as mock_generate, \
             patch('app.embedding.Config') as mock_config:
            
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            mock_generate.return_value = [0.1, 0.2, 0.3]
            
            table_data = [
                [["A1", "A2"], ["B1", "B2"]]
            ]
            
            restructured_data = {
                "content_sections": [
                    {
                        "id": "section1",
                        "content": "",
                        "tables": json.dumps(table_data)
                    }
                ]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert result["content_sections"][0]["content_vector"] == [0.1, 0.2, 0.3]

    def test_generate_embeddings_with_tables_invalid_json(self, mock_env_vars):
        """Test embedding generation with invalid JSON table data"""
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
                        "content": "",
                        "tables": "invalid json string"
                    }
                ]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert result["content_sections"][0]["content_vector"] == [0.1, 0.2, 0.3]

    def test_generate_embeddings_with_criteria(self, mock_env_vars):
        """Test embedding generation with criteria data"""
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
                        "content": "",
                        "criteria": [
                            {"description": "Criteria 1 description"},
                            {"description": "Criteria 2 description"}
                        ]
                    }
                ]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert result["content_sections"][0]["content_vector"] == [0.1, 0.2, 0.3]

    def test_generate_embeddings_with_vocabulary(self, mock_env_vars):
        """Test embedding generation with vocabulary data"""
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
                        "content": "",
                        "vocabulary": [
                            {"term": "Term1", "definition": "Definition1"},
                            {"term": "Term2", "definition": "Definition2"}
                        ]
                    }
                ]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert result["content_sections"][0]["content_vector"] == [0.1, 0.2, 0.3]

    def test_generate_embeddings_with_questions(self, mock_env_vars):
        """Test embedding generation with questions data"""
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
                        "content": "",
                        "questions": ["Question 1?", "Question 2?"]
                    }
                ]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert result["content_sections"][0]["content_vector"] == [0.1, 0.2, 0.3]

    def test_generate_embeddings_with_challenge(self, mock_env_vars):
        """Test embedding generation with challenge data"""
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
                        "content": "",
                        "challenge": {
                            "prompt": "Challenge prompt",
                            "answer": "Challenge answer"
                        }
                    }
                ]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert result["content_sections"][0]["content_vector"] == [0.1, 0.2, 0.3]

    def test_generate_embeddings_no_meaningful_content(self, mock_env_vars):
        """Test embedding generation with no meaningful content"""
        with patch('app.embedding._get_azure_openai_client') as mock_get_client, \
             patch('app.embedding.Config') as mock_config:
            
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            
            restructured_data = {
                "content_sections": [
                    {
                        "id": "section1",
                        "content": "",
                        "section_title": ""
                    }
                ]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert result["content_sections"][0]["content_vector"] == []

    def test_generate_embeddings_exception_handling(self, mock_env_vars):
        """Test embedding generation with exception handling"""
        with patch('app.embedding._get_azure_openai_client') as mock_get_client, \
             patch('app.embedding.generate_embeddings_with_retry') as mock_generate, \
             patch('app.embedding.Config') as mock_config:
            
            mock_config.AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME = "test-deployment"
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            mock_generate.side_effect = Exception("API Error")
            
            restructured_data = {
                "content_sections": [
                    {
                        "id": "section1",
                        "content": "Test content"
                    }
                ]
            }
            
            result = generate_embeddings_for_restructured_document(restructured_data)
            assert result["content_sections"][0]["content_vector"] == []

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

