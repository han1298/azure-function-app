import pytest
import importlib
from unittest.mock import patch, MagicMock

from app.graph import get_graph_token, get_sharepoint_site_id, get_delta_changes_for_folder
import app.config
from app.config import Config

class TestGraph:
    """Test cases for the graph module"""

    def test_get_graph_token_success(self, mock_env_vars):
        """Test successful token acquisition"""
        # Reload config to pick up mocked environment variables
        importlib.reload(app.config)
        from app.config import Config as ReloadedConfig
        
        mock_app = MagicMock()
        mock_app.acquire_token_for_client.return_value = {"access_token": "test-token"}
        
        with patch('app.graph.ConfidentialClientApplication', return_value=mock_app):
            token = get_graph_token()
            
        assert token == "test-token"
        mock_app.acquire_token_for_client.assert_called_once_with(
            scopes=["https://graph.microsoft.com/.default"]
        )

    def test_get_graph_token_failure(self, mock_env_vars):
        """Test token acquisition failure"""
        # Reload config to pick up mocked environment variables
        importlib.reload(app.config)
        
        mock_app = MagicMock()
        mock_app.acquire_token_for_client.return_value = {"error": "test-error", "error_description": "test-error-description"}
        
        with patch('app.graph.ConfidentialClientApplication', return_value=mock_app):
            token = get_graph_token()
            
        assert token is None

    def test_get_graph_token_exception(self, mock_env_vars):
        """Test exception handling during token acquisition"""
        # Reload config to pick up mocked environment variables
        importlib.reload(app.config)
        
        with patch('app.graph.ConfidentialClientApplication', side_effect=Exception("test-exception")):
            token = get_graph_token()
            
        assert token is None

    def test_get_sharepoint_site_id_success(self, mock_env_vars):
        """Test successful site ID retrieval"""
        # Reload config to pick up mocked environment variables
        importlib.reload(app.config)
        
        mock_response = MagicMock()
        mock_response.json.return_value = {"id": "test-site-id"}
        
        with patch('app.graph.requests.get', return_value=mock_response):
            site_id = get_sharepoint_site_id("test-token")
            
        assert site_id == "test-site-id"
        mock_response.raise_for_status.assert_called_once()

    def test_get_sharepoint_site_id_missing_id(self, mock_env_vars):
        """Test site ID retrieval with missing ID in response"""
        mock_response = MagicMock()
        mock_response.json.return_value = {}
        
        with patch('app.graph.requests.get', return_value=mock_response):
            site_id = get_sharepoint_site_id("test-token")
            
        assert site_id is None

    def test_get_sharepoint_site_id_http_error(self, mock_env_vars):
        """Test HTTP error handling during site ID retrieval"""
        mock_response = MagicMock()
        mock_response.raise_for_status.side_effect = Exception("HTTP error")
        
        with patch('app.graph.requests.get', return_value=mock_response):
            site_id = get_sharepoint_site_id("test-token")
            
        assert site_id is None

    def test_get_delta_changes_for_folder_success(self, mock_env_vars):
        """Test successful delta changes retrieval"""
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "value": [
                {"id": "item1", "name": "item1.pptx"},
                {"id": "item2", "name": "item2.pptx", "deleted": {}},
                {"id": "item3", "name": "item3.pptx", "@removed": {}}
            ],
            "@odata.nextLink": "https://next-link",
            "@odata.deltaLink": "https://delta-link"
        }
        
        with patch('app.graph.requests.get', return_value=mock_response):
            changes, deletions, next_link, delta_link = get_delta_changes_for_folder("https://test-url", "test-token")
            
        assert len(changes) == 1
        assert len(deletions) == 2
        assert next_link == "https://next-link"
        assert delta_link == "https://delta-link"
        mock_response.raise_for_status.assert_called_once()