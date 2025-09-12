"""
Test app.state_management module
"""
import unittest
import json
from unittest.mock import patch, Mock
import sys
import os

# Add the project root to Python path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

class TestStateManagement(unittest.TestCase):
    """Test cases for app.state_management module"""
    
    @patch('app.state_management.download_text')
    @patch('app.state_management.Config')
    def test_load_mapping_success(self, mock_config, mock_download):
        """Test successful loading of ID mapping"""
        from app.state_management import load_mapping
        
        mock_config.AZURE_STORAGE_CONTAINER_SILVER = 'silver'
        mock_config.ID_MAPPING_BLOB = 'id_mapping.json'
        
        test_mapping = {'sp_id_1': {'name': 'test.pptx'}}
        mock_download.return_value = json.dumps(test_mapping)
        
        result = load_mapping()
        self.assertEqual(result, test_mapping)
        mock_download.assert_called_once_with('silver', 'id_mapping.json')
        
    @patch('app.state_management.download_text')
    @patch('app.state_management.Config')
    def test_load_mapping_not_found(self, mock_config, mock_download):
        """Test loading ID mapping when file not found"""
        from app.state_management import load_mapping
        
        mock_config.AZURE_STORAGE_CONTAINER_SILVER = 'silver'
        mock_config.ID_MAPPING_BLOB = 'id_mapping.json'
        
        mock_download.return_value = None
        
        result = load_mapping()
        self.assertIsNone(result)
        
    @patch('app.state_management.download_text')
    @patch('app.state_management.Config')
    def test_load_mapping_json_error(self, mock_config, mock_download):
        """Test loading ID mapping with JSON parse error"""
        from app.state_management import load_mapping
        
        mock_config.AZURE_STORAGE_CONTAINER_SILVER = 'silver'
        mock_config.ID_MAPPING_BLOB = 'id_mapping.json'
        
        mock_download.return_value = 'invalid json'
        
        result = load_mapping()
        self.assertIsNone(result)
        
    @patch('app.state_management.download_text')
    @patch('app.state_management.Config')
    def test_load_mapping_exception(self, mock_config, mock_download):
        """Test loading ID mapping with exception"""
        from app.state_management import load_mapping
        
        mock_config.AZURE_STORAGE_CONTAINER_SILVER = 'silver'
        mock_config.ID_MAPPING_BLOB = 'id_mapping.json'
        
        mock_download.side_effect = Exception("Download error")
        
        result = load_mapping()
        self.assertIsNone(result)
        
    @patch('app.state_management.upload_text')
    @patch('app.state_management.Config')
    def test_save_mapping_success(self, mock_config, mock_upload):
        """Test successful saving of ID mapping"""
        from app.state_management import save_mapping
        
        mock_config.AZURE_STORAGE_CONTAINER_SILVER = 'silver'
        mock_config.ID_MAPPING_BLOB = 'id_mapping.json'
        
        test_mapping = {'sp_id_1': {'name': 'test.pptx'}}
        
        save_mapping(test_mapping)
        
        mock_upload.assert_called_once_with(
            'silver', 
            json.dumps(test_mapping, indent=2), 
            'id_mapping.json'
        )
        
    @patch('app.state_management.upload_text')
    @patch('app.state_management.Config')
    def test_save_mapping_exception(self, mock_config, mock_upload):
        """Test saving ID mapping with exception"""
        from app.state_management import save_mapping
        
        mock_config.AZURE_STORAGE_CONTAINER_SILVER = 'silver'
        mock_config.ID_MAPPING_BLOB = 'id_mapping.json'
        
        mock_upload.side_effect = Exception("Upload error")
        
        test_mapping = {'sp_id_1': {'name': 'test.pptx'}}
        
        # Should not raise exception
        save_mapping(test_mapping)
        
    @patch('app.state_management.download_text')
    @patch('app.state_management.Config')
    def test_load_delta_link_success(self, mock_config, mock_download):
        """Test successful loading of delta link"""
        from app.state_management import load_delta_link
        
        mock_config.AZURE_STORAGE_CONTAINER_SILVER = 'silver'
        mock_config.DELTA_TOKEN_BLOB = 'delta_token.json'
        
        test_delta_link = 'https://graph.microsoft.com/v1.0/sites/test/delta?token=abc123'
        mock_download.return_value = test_delta_link
        
        result = load_delta_link()
        self.assertEqual(result, test_delta_link)
        mock_download.assert_called_once_with('silver', 'delta_token.json')
        
    @patch('app.state_management.download_text')
    @patch('app.state_management.Config')
    def test_load_delta_link_not_found(self, mock_config, mock_download):
        """Test loading delta link when file not found"""
        from app.state_management import load_delta_link
        
        mock_config.AZURE_STORAGE_CONTAINER_SILVER = 'silver'
        mock_config.DELTA_TOKEN_BLOB = 'delta_token.json'
        
        mock_download.return_value = None
        
        result = load_delta_link()
        self.assertIsNone(result)
        
    @patch('app.state_management.download_text')
    @patch('app.state_management.Config')
    def test_load_delta_link_exception(self, mock_config, mock_download):
        """Test loading delta link with exception"""
        from app.state_management import load_delta_link
        
        mock_config.AZURE_STORAGE_CONTAINER_SILVER = 'silver'
        mock_config.DELTA_TOKEN_BLOB = 'delta_token.json'
        
        mock_download.side_effect = Exception("Download error")
        
        result = load_delta_link()
        self.assertIsNone(result)
        
    @patch('app.state_management.upload_text')
    @patch('app.state_management.Config')
    def test_save_delta_link_success(self, mock_config, mock_upload):
        """Test successful saving of delta link"""
        from app.state_management import save_delta_link
        
        mock_config.AZURE_STORAGE_CONTAINER_SILVER = 'silver'
        mock_config.DELTA_TOKEN_BLOB = 'delta_token.json'
        
        test_delta_link = 'https://graph.microsoft.com/v1.0/sites/test/delta?token=abc123'
        
        save_delta_link(test_delta_link)
        
        mock_upload.assert_called_once_with('silver', test_delta_link, 'delta_token.json')
        
    @patch('app.state_management.upload_text')
    @patch('app.state_management.Config')
    def test_save_delta_link_exception(self, mock_config, mock_upload):
        """Test saving delta link with exception"""
        from app.state_management import save_delta_link
        
        mock_config.AZURE_STORAGE_CONTAINER_SILVER = 'silver'
        mock_config.DELTA_TOKEN_BLOB = 'delta_token.json'
        
        mock_upload.side_effect = Exception("Upload error")
        
        test_delta_link = 'https://graph.microsoft.com/v1.0/sites/test/delta?token=abc123'
        
        # Should not raise exception
        save_delta_link(test_delta_link)

if __name__ == '__main__':
    unittest.main()
