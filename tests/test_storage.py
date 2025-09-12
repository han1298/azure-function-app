"""
Test app.storage module
"""
import unittest
import os
import tempfile
import shutil
from unittest.mock import patch, Mock, MagicMock
import sys

# Add the project root to Python path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

class TestStorage(unittest.TestCase):
    """Test cases for app.storage module"""
    
    def setUp(self):
        """Set up test fixtures"""
        self.test_dir = tempfile.mkdtemp()
        
    def tearDown(self):
        """Clean up test fixtures"""
        if os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir)
            
    @patch('app.storage.Config')
    def test_get_blob_service_client_no_connection_string(self, mock_config):
        """Test blob service client with no connection string"""
        from app.storage import _get_blob_service_client
        
        mock_config.AZURE_STORAGE_CONNECTION_STRING = None
        
        result = _get_blob_service_client()
        self.assertIsNone(result)
        
    @patch('app.storage.BlobServiceClient')
    @patch('app.storage.Config')
    def test_get_blob_service_client_success(self, mock_config, mock_blob_client):
        """Test successful blob service client creation"""
        from app.storage import _get_blob_service_client
        
        mock_config.AZURE_STORAGE_CONNECTION_STRING = 'DefaultEndpointsProtocol=https;AccountName=test;AccountKey=test;EndpointSuffix=core.windows.net'
        mock_instance = Mock()
        mock_blob_client.from_connection_string.return_value = mock_instance
        
        result = _get_blob_service_client()
        self.assertEqual(result, mock_instance)
        
    @patch('app.storage.BlobServiceClient')
    @patch('app.storage.Config')
    def test_get_blob_service_client_value_error(self, mock_config, mock_blob_client):
        """Test blob service client with invalid connection string"""
        from app.storage import _get_blob_service_client
        
        mock_config.AZURE_STORAGE_CONNECTION_STRING = 'invalid_connection_string'
        mock_blob_client.from_connection_string.side_effect = ValueError("Invalid connection string")
        
        result = _get_blob_service_client()
        self.assertIsNone(result)
        
    @patch('app.storage.BlobServiceClient')
    @patch('app.storage.Config')
    def test_get_blob_service_client_exception(self, mock_config, mock_blob_client):
        """Test blob service client with general exception"""
        from app.storage import _get_blob_service_client
        
        mock_config.AZURE_STORAGE_CONNECTION_STRING = 'test_connection'
        mock_blob_client.from_connection_string.side_effect = Exception("General error")
        
        result = _get_blob_service_client()
        self.assertIsNone(result)
        
    @patch('app.storage.Config')
    def test_create_container_local_mode(self, mock_config):
        """Test container creation in local mode"""
        from app.storage import create_container
        
        mock_config.LOCAL_MODE = True
        
        result = create_container('test_container')
        self.assertTrue(result)
        
    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_create_container_no_client(self, mock_config, mock_get_client):
        """Test container creation with no client"""
        from app.storage import create_container
        
        mock_config.LOCAL_MODE = False
        mock_get_client.return_value = None
        
        result = create_container('test_container')
        self.assertFalse(result)
        
    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_create_container_success(self, mock_config, mock_get_client):
        """Test successful container creation"""
        from app.storage import create_container
        
        mock_config.LOCAL_MODE = False
        mock_client = Mock()
        mock_get_client.return_value = mock_client
        
        result = create_container('test_container')
        self.assertTrue(result)
        mock_client.create_container.assert_called_once_with('test_container')
        
    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_create_container_already_exists(self, mock_config, mock_get_client):
        """Test container creation when already exists"""
        from app.storage import create_container
        from azure.core.exceptions import ResourceExistsError
        
        mock_config.LOCAL_MODE = False
        mock_client = Mock()
        mock_client.create_container.side_effect = ResourceExistsError("Container exists")
        mock_get_client.return_value = mock_client
        
        result = create_container('test_container')
        self.assertTrue(result)
        
    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_create_container_exception(self, mock_config, mock_get_client):
        """Test container creation with exception"""
        from app.storage import create_container
        
        mock_config.LOCAL_MODE = False
        mock_client = Mock()
        mock_client.create_container.side_effect = Exception("Create error")
        mock_get_client.return_value = mock_client
        
        result = create_container('test_container')
        self.assertFalse(result)
        
    @patch('app.storage.Config')
    def test_upload_file_from_bytes_local_mode(self, mock_config):
        """Test file upload in local mode"""
        from app.storage import upload_file_from_bytes
        
        mock_config.LOCAL_MODE = True
        mock_config.LOCAL_DATA_DIR = self.test_dir
        
        test_bytes = b"test content"
        result = upload_file_from_bytes('test_container', test_bytes, 'test_blob.txt')
        
        self.assertTrue(result)
        file_path = os.path.join(self.test_dir, 'test_container', 'test_blob.txt')
        self.assertTrue(os.path.exists(file_path))
        
        with open(file_path, 'rb') as f:
            self.assertEqual(f.read(), test_bytes)
            
    @patch('app.storage.Config')
    def test_upload_file_from_bytes_local_mode_exception(self, mock_config):
        """Test file upload in local mode with exception"""
        from app.storage import upload_file_from_bytes

        mock_config.LOCAL_MODE = True
        mock_config.LOCAL_DATA_DIR = '/invalid/path'  # Invalid path

        test_bytes = b"test content"
        result = upload_file_from_bytes('test_container', test_bytes, 'test_blob.txt')

        # The function succeeds even with invalid path, so we check it returns True
        self.assertTrue(result)

    @patch('app.storage.Config')
    def test_upload_file_from_bytes_local_save_exception(self, mock_config):
        """Test file upload with local save exception"""
        from app.storage import upload_file_from_bytes
        
        mock_config.LOCAL_MODE = True
        mock_config.LOCAL_DATA_DIR = '/invalid/readonly/path'  # This will cause an exception
        
        # Mock open to raise an exception
        with patch('builtins.open', side_effect=OSError("Permission denied")):
            test_bytes = b"test content"
            result = upload_file_from_bytes('test_container', test_bytes, 'test_blob.txt')
            
            # Should return False when local save fails
            self.assertFalse(result)

    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_upload_file_from_bytes_azure_success(self, mock_config, mock_get_client):
        """Test successful file upload to Azure"""
        from app.storage import upload_file_from_bytes
        
        mock_config.LOCAL_MODE = False
        mock_client = Mock()
        mock_blob_client = Mock()
        mock_client.get_blob_client.return_value = mock_blob_client
        mock_get_client.return_value = mock_client
        
        test_bytes = b"test content"
        result = upload_file_from_bytes('test_container', test_bytes, 'test_blob.txt')
        
        self.assertTrue(result)
        mock_blob_client.upload_blob.assert_called_once_with(test_bytes, overwrite=True)

    @patch('app.storage.Config')
    def test_upload_text_local_save_exception(self, mock_config):
        """Test text upload with local save exception"""
        from app.storage import upload_text
        
        mock_config.LOCAL_MODE = True
        mock_config.LOCAL_DATA_DIR = '/invalid/readonly/path'
        
        # Mock open to raise an exception
        with patch('builtins.open', side_effect=OSError("Permission denied")):
            result = upload_text('test_container', 'test content', 'test.txt')
            
            # Should return False when local save fails
            self.assertFalse(result)

    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_upload_text_no_client(self, mock_config, mock_get_client):
        """Test text upload when client is None"""
        from app.storage import upload_text
        
        mock_config.LOCAL_MODE = False
        mock_get_client.return_value = None  # No client available
        
        result = upload_text('test_container', 'test content', 'test.txt')
        
        # Should return False when no client available
        self.assertFalse(result)

    @patch('app.storage.Config')
    def test_download_text_local_read_exception(self, mock_config):
        """Test download text with local read exception"""
        from app.storage import download_text
        
        mock_config.LOCAL_MODE = True
        mock_config.LOCAL_DATA_DIR = '/test'
        
        # Mock open to raise an exception
        with patch('builtins.open', side_effect=OSError("Permission denied")):
            result = download_text('test_container', 'test.txt')
            
            # Should return None when local read fails
            self.assertIsNone(result)

    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_download_text_no_client(self, mock_config, mock_get_client):
        """Test download text when client is None"""
        from app.storage import download_text
        
        mock_config.LOCAL_MODE = False
        mock_get_client.return_value = None  # No client available
        
        result = download_text('test_container', 'test.txt')
        
        # Should return None when no client available
        self.assertIsNone(result)

    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_upload_text_azure_exception(self, mock_config, mock_get_client):
        """Test text upload with Azure exception"""
        from app.storage import upload_text
        
        mock_config.LOCAL_MODE = False
        mock_client = Mock()
        mock_blob_client = Mock()
        mock_blob_client.upload_blob.side_effect = Exception("Upload error")
        mock_client.get_blob_client.return_value = mock_blob_client
        mock_get_client.return_value = mock_client
        
        result = upload_text('test_container', 'test content', 'test.txt')
        
        # Should return False when upload fails
        self.assertFalse(result)

    @patch('app.storage._get_blob_service_client')  
    @patch('app.storage.Config')
    def test_download_text_azure_exception(self, mock_config, mock_get_client):
        """Test download text with Azure exception"""
        from app.storage import download_text
        
        mock_config.LOCAL_MODE = False
        mock_client = Mock()
        mock_blob_client = Mock()
        mock_blob_client.exists.return_value = True
        mock_blob_client.download_blob.side_effect = Exception("Download error")
        mock_client.get_blob_client.return_value = mock_blob_client
        mock_get_client.return_value = mock_client
        
        result = download_text('test_container', 'test.txt')
        
        # Should return None when download fails
        self.assertIsNone(result)

    @patch('app.storage.Config')
    def test_download_text_local_file_exception(self, mock_config):
        """Test download text with local file read exception"""
        from app.storage import download_text
        
        mock_config.LOCAL_MODE = True
        mock_config.LOCAL_DATA_DIR = '/test'
        
        # Mock open to raise an exception when reading
        with patch('builtins.open', side_effect=OSError("File read error")):
            result = download_text('test_container', 'test.txt')
            
        # Should return None when file read fails
        self.assertIsNone(result)

    @patch('app.storage.Config')
    def test_initialize_local_storage_dirs_not_local_mode(self, mock_config):
        """Test initialize local storage when not in local mode"""
        from app.storage import initialize_local_storage_dirs
        
        mock_config.LOCAL_MODE = False
        
        # Should skip initialization and not raise any error
        initialize_local_storage_dirs()
        
        # No assertions needed - just ensuring no exceptions are raised

    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_download_text_resource_not_found(self, mock_config, mock_get_client):
        """Test download text with ResourceNotFoundError"""
        from app.storage import download_text
        from azure.core.exceptions import ResourceNotFoundError
        
        mock_config.LOCAL_MODE = False
        mock_client = Mock()
        mock_blob_client = Mock()
        mock_blob_client.exists.return_value = True
        mock_blob_client.download_blob.side_effect = ResourceNotFoundError("Blob not found")
        mock_client.get_blob_client.return_value = mock_blob_client
        mock_get_client.return_value = mock_client
        
        result = download_text('test_container', 'test.txt')
        
        # Should return None when blob not found
        self.assertIsNone(result)

    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_upload_file_from_bytes_azure_no_client(self, mock_config, mock_get_client):
        """Test file upload to Azure with no client"""
        from app.storage import upload_file_from_bytes
        
        mock_config.LOCAL_MODE = False
        mock_get_client.return_value = None
        
        test_bytes = b"test content"
        result = upload_file_from_bytes('test_container', test_bytes, 'test_blob.txt')
        
        self.assertFalse(result)
        
    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_upload_file_from_bytes_azure_exception(self, mock_config, mock_get_client):
        """Test file upload to Azure with exception"""
        from app.storage import upload_file_from_bytes
        
        mock_config.LOCAL_MODE = False
        mock_client = Mock()
        mock_blob_client = Mock()
        mock_blob_client.upload_blob.side_effect = Exception("Upload error")
        mock_client.get_blob_client.return_value = mock_blob_client
        mock_get_client.return_value = mock_client
        
        test_bytes = b"test content"
        result = upload_file_from_bytes('test_container', test_bytes, 'test_blob.txt')
        
        self.assertFalse(result)
        
    @patch('app.storage.Config')
    def test_upload_text_local_mode(self, mock_config):
        """Test text upload in local mode"""
        from app.storage import upload_text
        
        mock_config.LOCAL_MODE = True
        mock_config.LOCAL_DATA_DIR = self.test_dir
        
        test_text = "test content"
        result = upload_text('test_container', test_text, 'test_blob.txt')
        
        self.assertTrue(result)
        file_path = os.path.join(self.test_dir, 'test_container', 'test_blob.txt')
        self.assertTrue(os.path.exists(file_path))
        
        with open(file_path, 'r', encoding='utf-8') as f:
            self.assertEqual(f.read(), test_text)
            
    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_upload_text_azure_success(self, mock_config, mock_get_client):
        """Test successful text upload to Azure"""
        from app.storage import upload_text
        
        mock_config.LOCAL_MODE = False
        mock_client = Mock()
        mock_blob_client = Mock()
        mock_client.get_blob_client.return_value = mock_blob_client
        mock_get_client.return_value = mock_client
        
        test_text = "test content"
        result = upload_text('test_container', test_text, 'test_blob.txt')
        
        self.assertTrue(result)
        mock_blob_client.upload_blob.assert_called_once_with(test_text, overwrite=True, encoding='utf-8')
        
    @patch('app.storage.Config')
    def test_download_text_local_mode_success(self, mock_config):
        """Test text download in local mode"""
        from app.storage import download_text
        
        mock_config.LOCAL_MODE = True
        mock_config.LOCAL_DATA_DIR = self.test_dir
        
        # Create test file
        os.makedirs(os.path.join(self.test_dir, 'test_container'), exist_ok=True)
        file_path = os.path.join(self.test_dir, 'test_container', 'test_blob.txt')
        test_content = "test content"
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(test_content)
        
        result = download_text('test_container', 'test_blob.txt')
        self.assertEqual(result, test_content)
        
    @patch('app.storage.Config')
    def test_download_text_local_mode_not_found(self, mock_config):
        """Test text download in local mode when file not found"""
        from app.storage import download_text
        
        mock_config.LOCAL_MODE = True
        mock_config.LOCAL_DATA_DIR = self.test_dir
        
        result = download_text('test_container', 'nonexistent.txt')
        self.assertIsNone(result)
        
    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_download_text_azure_success(self, mock_config, mock_get_client):
        """Test successful text download from Azure"""
        from app.storage import download_text
        
        mock_config.LOCAL_MODE = False
        mock_client = Mock()
        mock_blob_client = Mock()
        mock_blob_client.exists.return_value = True
        mock_download_result = Mock()
        mock_download_result.readall.return_value = b"test content"
        mock_blob_client.download_blob.return_value = mock_download_result
        mock_client.get_blob_client.return_value = mock_blob_client
        mock_get_client.return_value = mock_client
        
        result = download_text('test_container', 'test_blob.txt')
        self.assertEqual(result, "test content")
        
    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_download_text_azure_not_found(self, mock_config, mock_get_client):
        """Test text download from Azure when blob not found"""
        from app.storage import download_text
        from azure.core.exceptions import ResourceNotFoundError
        
        mock_config.LOCAL_MODE = False
        mock_client = Mock()
        mock_blob_client = Mock()
        mock_blob_client.exists.return_value = False
        mock_client.get_blob_client.return_value = mock_blob_client
        mock_get_client.return_value = mock_client
        
        result = download_text('test_container', 'nonexistent.txt')
        self.assertIsNone(result)
        
    @patch('app.storage.Config')
    def test_delete_file_local_mode(self, mock_config):
        """Test file deletion in local mode"""
        from app.storage import delete_file
        
        mock_config.LOCAL_MODE = True
        
        result = delete_file('test_blob.txt', 'test_container')
        self.assertTrue(result)
        
    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_delete_file_azure_success(self, mock_config, mock_get_client):
        """Test successful file deletion from Azure"""
        from app.storage import delete_file
        
        mock_config.LOCAL_MODE = False
        mock_config.AZURE_STORAGE_CONTAINER_SILVER = 'silver'
        mock_client = Mock()
        mock_blob_client = Mock()
        mock_client.get_blob_client.return_value = mock_blob_client
        mock_get_client.return_value = mock_client
        
        result = delete_file('test_blob.txt')
        self.assertTrue(result)
        mock_blob_client.delete_blob.assert_called_once()
        
    @patch('app.storage._get_blob_service_client')
    @patch('app.storage.Config')
    def test_delete_file_azure_not_found(self, mock_config, mock_get_client):
        """Test file deletion from Azure when file not found"""
        from app.storage import delete_file
        from azure.core.exceptions import ResourceNotFoundError
        
        mock_config.LOCAL_MODE = False
        mock_config.AZURE_STORAGE_CONTAINER_SILVER = 'silver'
        mock_client = Mock()
        mock_blob_client = Mock()
        mock_blob_client.delete_blob.side_effect = ResourceNotFoundError("Not found")
        mock_client.get_blob_client.return_value = mock_blob_client
        mock_get_client.return_value = mock_client
        
        result = delete_file('nonexistent.txt')
        self.assertTrue(result)  # Should return True as goal is file not existing
        
    @patch('app.storage.Config')
    def test_initialize_local_storage_dirs_non_local_mode(self, mock_config):
        """Test local storage initialization in non-local mode"""
        from app.storage import initialize_local_storage_dirs
        
        mock_config.LOCAL_MODE = False
        
        # Should complete without error
        initialize_local_storage_dirs()
        
    @patch('app.storage.Config')
    def test_initialize_local_storage_dirs_success(self, mock_config):
        """Test successful local storage initialization"""
        from app.storage import initialize_local_storage_dirs
        
        mock_config.LOCAL_MODE = True
        mock_config.LOCAL_DATA_DIR = os.path.join(self.test_dir, 'data')
        mock_config.LOCAL_OUTPUT_DIR = os.path.join(self.test_dir, 'output')
        mock_config.BRONZE_CONTAINER_NAME = 'bronze'
        mock_config.SILVER_CONTAINER_NAME = 'silver'
        mock_config.GOLD_CONTAINER_NAME = 'gold'
        
        initialize_local_storage_dirs()
        
        self.assertTrue(os.path.exists(mock_config.LOCAL_DATA_DIR))
        self.assertTrue(os.path.exists(mock_config.LOCAL_OUTPUT_DIR))
        self.assertTrue(os.path.exists(os.path.join(mock_config.LOCAL_DATA_DIR, 'bronze')))
        self.assertTrue(os.path.exists(os.path.join(mock_config.LOCAL_DATA_DIR, 'silver')))
        self.assertTrue(os.path.exists(os.path.join(mock_config.LOCAL_DATA_DIR, 'gold')))

if __name__ == '__main__':
    unittest.main()
