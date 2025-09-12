import pytest
from unittest.mock import patch, MagicMock

from app.mapping import (
    load_mapping,
    save_mapping,
    load_delta_link,
    save_delta_link
)

class TestMapping:
    """Test cases for the mapping module"""

    def test_load_mapping_success(self, mock_env_vars):
        """Test successful mapping loading"""
        test_mapping = {"test-id": {"name": "test.pptx"}}
        
        with patch('app.mapping.download_text', return_value='{"test-id": {"name": "test.pptx"}}'):
            result = load_mapping()
            
            assert result == test_mapping

    def test_load_mapping_not_found(self, mock_env_vars):
        """Test mapping loading when not found"""
        with patch('app.mapping.download_text', return_value=None):
            result = load_mapping()
            
            assert result == {}

    def test_load_mapping_json_error(self, mock_env_vars):
        """Test mapping loading with JSON error"""
        with patch('app.mapping.download_text', return_value='invalid json'):
            result = load_mapping()
            
            assert result == {}

    def test_save_mapping_success(self, mock_env_vars):
        """Test successful mapping saving"""
        test_mapping = {"test-id": {"name": "test.pptx"}}
        
        with patch('app.mapping.upload_text') as mock_upload:
            save_mapping(test_mapping)
            
            mock_upload.assert_called_once()

    def test_load_delta_link_success(self, mock_env_vars):
        """Test successful delta link loading"""
        with patch('app.mapping.download_text', return_value='{"deltaLink": "test-link"}'):
            result = load_delta_link()
            
            assert result == "test-link"

    def test_load_delta_link_plain_text(self, mock_env_vars):
        """Test delta link loading with plain text"""
        with patch('app.mapping.download_text', return_value='plain-link'):
            result = load_delta_link()
            
            assert result == "plain-link"

    def test_load_delta_link_not_found(self, mock_env_vars):
        """Test delta link loading when not found"""
        with patch('app.mapping.download_text', return_value=None):
            result = load_delta_link()
            
            assert result is None

    def test_save_delta_link_success(self, mock_env_vars):
        """Test successful delta link saving"""
        with patch('app.mapping.upload_text') as mock_upload:
            save_delta_link("test-link")
            
            mock_upload.assert_called_once()