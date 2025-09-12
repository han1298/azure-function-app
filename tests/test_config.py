"""
Test app configuration module
"""
import unittest
import os
from unittest.mock import patch, Mock
import sys

# Add the project root to Python path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

class TestConfig(unittest.TestCase):
    """Test cases for app.config module"""
    
    def setUp(self):
        """Set up test fixtures"""
        self.original_env = os.environ.copy()
        
    def tearDown(self):
        """Clean up after tests"""
        os.environ.clear()
        os.environ.update(self.original_env)
        
    def test_config_defaults(self):
        """Test default configuration values"""
        from app.config import Config
        
        # Test default values
        self.assertEqual(Config.LOCAL_DATA_DIR, "local_data")
        self.assertEqual(Config.LOCAL_OUTPUT_DIR, "output_files")
        self.assertEqual(Config.AZURE_OPENAI_API_VERSION, "2024-02-01")
        self.assertEqual(Config.AZURE_OPENAI_EMBEDDING_DIMENSIONS, "1536")
        self.assertEqual(Config.ID_MAPPING_BLOB, "id_mapping.json")
        self.assertEqual(Config.DELTA_TOKEN_BLOB, "delta_token.json")
        self.assertEqual(Config.FOLDER_PATH, "Documents/Shared Documents/General")
        self.assertEqual(Config.POSTGRES_DOCUMENTS_TABLE, "documents")
        self.assertEqual(Config.POSTGRES_SECTIONS_TABLE, "sections")
        # HTTP_TIMEOUT may vary based on environment settings
        self.assertIsInstance(Config.HTTP_TIMEOUT, int)
        self.assertGreater(Config.HTTP_TIMEOUT, 0)
        
    @patch.dict(os.environ, {
        'LOCAL_MODE': 'false',
        'AZURE_STORAGE_CONNECTION_STRING': 'test_connection',
        'SEARCH_ENDPOINT': 'https://test.search.windows.net',
        'SEARCH_KEY': 'test_key',
        'SEARCH_INDEX_NAME': 'test_index',
        'TENANT_ID': 'test_tenant',
        'CLIENT_ID': 'test_client',
        'CLIENT_SECRET': 'test_secret',
        'SITE_HOSTNAME': 'test.sharepoint.com',
        'SITE_PATH': '/sites/test',
        'DI_ENDPOINT': 'https://test.cognitiveservices.azure.com/',
        'DI_API_KEY': 'test_di_key',
        'AZURE_OPENAI_ENDPOINT': 'https://test.openai.azure.com/',
        'AZURE_OPENAI_API_KEY': 'test_openai_key',
        'AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME': 'test_embedding',
        'AZURE_OPENAI_EMBEDDING_DIMENSIONS': '1536'
    })
    def test_config_environment_variables(self):
        """Test configuration from environment variables"""
        # Need to reimport to get updated environment
        import importlib
        import app.config
        importlib.reload(app.config)
        from app.config import Config
        
        self.assertFalse(Config.LOCAL_MODE)
        self.assertEqual(Config.AZURE_STORAGE_CONNECTION_STRING, 'test_connection')
        self.assertEqual(Config.SEARCH_ENDPOINT, 'https://test.search.windows.net')
        self.assertEqual(Config.SEARCH_KEY, 'test_key')
        self.assertEqual(Config.TENANT_ID, 'test_tenant')
        
    @patch.dict(os.environ, {
        'LOCAL_MODE': 'true',
        'AZURE_STORAGE_CONNECTION_STRING': 'test_connection',
        'SEARCH_ENDPOINT': 'https://test.search.windows.net',
        'SEARCH_KEY': 'test_key',
        'SEARCH_INDEX_NAME': 'test_index',
        'TENANT_ID': 'test_tenant',
        'CLIENT_ID': 'test_client',
        'CLIENT_SECRET': 'test_secret',
        'SITE_HOSTNAME': 'test.sharepoint.com',
        'SITE_PATH': '/sites/test',
        'DI_ENDPOINT': 'https://test.cognitiveservices.azure.com/',
        'DI_API_KEY': 'test_di_key',
        'AZURE_OPENAI_ENDPOINT': 'https://test.openai.azure.com/',
        'AZURE_OPENAI_API_KEY': 'test_openai_key',
        'AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME': 'test_embedding'
    })
    def test_validate_all_success_local_mode(self):
        """Test successful validation in local mode"""
        # Need to reimport to get updated environment
        import importlib
        import app.config
        importlib.reload(app.config)
        from app.config import Config
        
        # Should not raise any exception
        Config.validate_all()
        
    @patch.dict(os.environ, {
        'LOCAL_MODE': 'false',
        'AZURE_STORAGE_CONNECTION_STRING': 'test_connection',
        'SEARCH_ENDPOINT': 'https://test.search.windows.net',
        'SEARCH_KEY': 'test_key',
        'SEARCH_INDEX_NAME': 'test_index',
        'TENANT_ID': 'test_tenant',
        'CLIENT_ID': 'test_client',
        'CLIENT_SECRET': 'test_secret',
        'SITE_HOSTNAME': 'test.sharepoint.com',
        'SITE_PATH': '/sites/test',
        'DI_ENDPOINT': 'https://test.cognitiveservices.azure.com/',
        'DI_API_KEY': 'test_di_key',
        'AZURE_OPENAI_ENDPOINT': 'https://test.openai.azure.com/',
        'AZURE_OPENAI_API_KEY': 'test_openai_key',
        'AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME': 'test_embedding',
        'AZURE_OPENAI_EMBEDDING_DIMENSIONS': '1536'
    })
    def test_validate_all_success_non_local_mode(self):
        """Test successful validation in non-local mode"""
        # Need to reimport to get updated environment
        import importlib
        import app.config
        importlib.reload(app.config)
        from app.config import Config
        
        # Should not raise any exception
        Config.validate_all()
        
    @patch.dict(os.environ, {}, clear=True)
    def test_validate_all_missing_variables(self):
        """Test validation with missing environment variables"""
        # Need to reimport to get updated environment
        import importlib
        import app.config
        importlib.reload(app.config)
        from app.config import Config
        
        with self.assertRaises(EnvironmentError) as context:
            Config.validate_all()
        
        self.assertIn("Missing required environment variables", str(context.exception))
        
    @patch.dict(os.environ, {
        'LOCAL_MODE': 'true',
        'AZURE_STORAGE_CONNECTION_STRING': '',  # Empty string should fail
        'SEARCH_ENDPOINT': 'https://test.search.windows.net',
        'SEARCH_KEY': 'test_key',
        'SEARCH_INDEX_NAME': 'test_index'
    })
    def test_validate_all_empty_string_variables(self):
        """Test validation with empty string environment variables"""
        # Need to reimport to get updated environment
        import importlib
        import app.config
        importlib.reload(app.config)
        from app.config import Config
        
        with self.assertRaises(EnvironmentError) as context:
            Config.validate_all()
        
        self.assertIn("Missing required environment variables", str(context.exception))
        
    def test_validate_for_startup_alias(self):
        """Test validate_for_startup alias method"""
        from app.config import Config
        
        # Mock validate_all to avoid environment issues
        with patch.object(Config, 'validate_all') as mock_validate:
            Config.validate_for_startup()
            mock_validate.assert_called_once()
            
    @patch.dict(os.environ, {
        'POSTGRES_ENABLED': 'true',
        'HTTP_TIMEOUT': '600'
    })
    def test_boolean_and_integer_parsing(self):
        """Test boolean and integer environment variable parsing"""
        # Need to reimport to get updated environment
        import importlib
        import app.config
        importlib.reload(app.config)
        from app.config import Config
        
        self.assertTrue(Config.POSTGRES_ENABLED)
        self.assertEqual(Config.HTTP_TIMEOUT, 600)

if __name__ == '__main__':
    unittest.main()
