import pytest
import json
from unittest.mock import patch, MagicMock

from function_app import delta_sync

class TestFunctionApp:
    """Integration tests for the main function_app"""

    @patch('function_app.get_graph_token')
    @patch('function_app.get_sharepoint_site_id')
    @patch('function_app.get_delta_changes_for_folder')
    @patch('function_app.create_container')
    @patch('function_app.analyze_pdf_and_extract')
    @patch('function_app.generate_embeddings_for_restructured_document')
    @patch('function_app.upload_embedded_document_to_search')
    @patch('function_app.create_or_update_search_index')
    def test_delta_sync_success(self, mock_create_index, mock_upload, mock_embeddings, 
                              mock_analyze, mock_create_container, mock_delta_changes, 
                              mock_site_id, mock_graph_token, mock_env_vars):
        """Test successful delta sync operation"""
        # Mock the graph token
        mock_graph_token.return_value = "mock-token"
        
        # Mock the SharePoint site ID
        mock_site_id.return_value = "mock-site-id"
        
        # Mock delta changes
        mock_delta_changes.return_value = {
            "changes": [
                {
                    "id": "item1",
                    "name": "test.pptx",
                    "webUrl": "https://example.com/test.pptx",
                    "file": {"mimeType": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}
                }
            ],
            "deleted": [],
            "delta_link": "mock-delta-link"
        }
        
        # Mock container creation
        mock_create_container.return_value = True
        
        # Mock document analysis
        mock_analyze.return_value = {
            "raw_output": {"content": "Test content"},
            "restructured": {
                "metadata": {"title": "Test Document"},
                "content_sections": [{"content": "Test content"}]
            }
        }
        
        # Mock embedding generation
        mock_embeddings.return_value = {
            "metadata": {"title": "Test Document"},
            "content_sections": [
                {
                    "content": "Test content",
                    "embedding": [0.1, 0.2, 0.3]
                }
            ]
        }
        
        # Mock search upload
        mock_upload.return_value = True
        
        # Mock index creation
        mock_create_index.return_value = True
        
        # Create a mock request
        mock_req = MagicMock()
        mock_req.get_json.return_value = {}
        
        # Call the function
        response = delta_sync(mock_req)
        
        # Parse the response body
        response_body = json.loads(response.get_body())
        
        # Verify the response
        assert response.status_code == 200
        assert "summary" in response_body
        assert response_body["summary"]["processed_count"] == 1
        assert response_body["summary"]["error_count"] == 0
        
        # Verify the function calls
        mock_graph_token.assert_called_once()
        mock_site_id.assert_called_once()
        mock_delta_changes.assert_called_once()
        assert mock_create_container.call_count >= 3  # Bronze, Silver, Gold containers
        mock_analyze.assert_called_once()
        mock_embeddings.assert_called_once()
        mock_upload.assert_called_once()
        mock_create_index.assert_called_once()

    @patch('function_app.get_graph_token')
    @patch('function_app.Config.validate_all')
    def test_delta_sync_config_validation_error(self, mock_validate, mock_graph_token, mock_env_vars):
        """Test delta sync with configuration validation error"""
        # Mock validation failure
        mock_validate.return_value = (False, ["Missing required environment variable"])
        
        # Create a mock request
        mock_req = MagicMock()
        mock_req.get_json.return_value = {}
        
        # Call the function
        response = delta_sync(mock_req)
        
        # Parse the response body
        response_body = json.loads(response.get_body())
        
        # Verify the response
        assert response.status_code == 400
        assert "error" in response_body
        assert "Missing required environment variable" in response_body["error"]
        
        # Verify the function calls
        mock_validate.assert_called_once()
        mock_graph_token.assert_not_called()

    @patch('function_app.get_graph_token')
    def test_delta_sync_graph_token_error(self, mock_graph_token, mock_env_vars):
        """Test delta sync with graph token error"""
        # Mock graph token failure
        mock_graph_token.return_value = None
        
        # Create a mock request
        mock_req = MagicMock()
        mock_req.get_json.return_value = {}
        
        # Call the function
        response = delta_sync(mock_req)
        
        # Parse the response body
        response_body = json.loads(response.get_body())
        
        # Verify the response
        assert response.status_code == 500
        assert "error" in response_body
        assert "Failed to get Graph API token" in response_body["error"]
        
        # Verify the function calls
        mock_graph_token.assert_called_once()