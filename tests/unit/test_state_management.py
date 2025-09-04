import pytest
from unittest.mock import patch, MagicMock
import json

from app.state_management import (
    load_mapping,
    save_mapping,
    load_delta_link,
    save_delta_link
)

class TestStateManagement:
    """Test cases for the state management module"""

    def test_load_mapping_success(self, mock_env_vars):
        """Test successful mapping loading"""
        test_mapping = {"test-id": {"name": "test.pptx", "indexed_sections_count": 2}}
        
        with patch('app.state_management.download_text', return_value=json.dumps(test_mapping)):
            result = load_mapping()
            
            assert result == test_mapping

    def test_load_mapping_not_found(self, mock_env_vars):
        """Test mapping loading when file not found"""
        with patch('app.state_management.download_text', return_value=None):
            result = load_mapping()
            
            assert result is None

    def test_load_mapping_json_error(self, mock_env_vars):
        """Test mapping loading with JSON decode error"""
        with patch('app.state_management.download_text', return_value="invalid json"):
            result = load_mapping()
            
            assert result is None

    def test_load_mapping_exception(self, mock_env_vars):
        """Test mapping loading with exception"""
        with patch('app.state_management.download_text', side_effect=Exception("Download failed")):
            result = load_mapping()
            
            assert result is None

    def test_save_mapping_success(self, mock_env_vars):
        """Test successful mapping saving"""
        test_mapping = {"test-id": {"name": "test.pptx"}}
        
        with patch('app.state_management.upload_text', return_value=True) as mock_upload:
            save_mapping(test_mapping)
            
            mock_upload.assert_called_once()

    def test_save_mapping_exception(self, mock_env_vars):
        """Test mapping saving with exception"""
        test_mapping = {"test-id": {"name": "test.pptx"}}
        
        with patch('app.state_management.upload_text', side_effect=Exception("Upload failed")):
            # Should not raise exception but log error
            save_mapping(test_mapping)

    def test_load_delta_link_success(self, mock_env_vars):
        """Test successful delta link loading"""
        test_link = "test-delta-link-123"
        
        with patch('app.state_management.download_text', return_value=test_link):
            result = load_delta_link()
            
            assert result == test_link

    def test_load_delta_link_not_found(self, mock_env_vars):
        """Test delta link loading when file not found"""
        with patch('app.state_management.download_text', return_value=None):
            result = load_delta_link()
            
            assert result is None

    def test_load_delta_link_exception(self, mock_env_vars):
        """Test delta link loading with exception"""
        with patch('app.state_management.download_text', side_effect=Exception("Download failed")):
            result = load_delta_link()
            
            assert result is None

    def test_save_delta_link_success(self, mock_env_vars):
        """Test successful delta link saving"""
        test_link = "test-delta-link-123"
        
        with patch('app.state_management.upload_text', return_value=True) as mock_upload:
            save_delta_link(test_link)
            
            mock_upload.assert_called_once()

    def test_save_delta_link_exception(self, mock_env_vars):
        """Test delta link saving with exception"""
        test_link = "test-delta-link-123"
        
        with patch('app.state_management.upload_text', side_effect=Exception("Upload failed")):
            # Should not raise exception but log error
            save_delta_link(test_link)