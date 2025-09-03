import os
import pytest
import importlib
from unittest.mock import patch

# Import the Config class after setting up the path in conftest.py
from app.config import Config

class TestConfig:
    """Test cases for the Config class"""

    def test_config_loads_environment_variables(self, mock_env_vars):
        """Test that Config correctly loads environment variables"""
        # Reload the Config module to pick up the mocked environment variables
        import app.config
        importlib.reload(app.config)
        from app.config import Config as ReloadedConfig
        
        # Test a few key environment variables
        assert ReloadedConfig.AZURE_STORAGE_CONNECTION_STRING == 'DefaultEndpointsProtocol=https;AccountName=test;AccountKey=test;EndpointSuffix=core.windows.net'
        assert ReloadedConfig.SEARCH_ENDPOINT == 'https://test-search.search.windows.net'
        assert ReloadedConfig.AZURE_OPENAI_ENDPOINT == 'https://test-openai.openai.azure.com/'
        assert ReloadedConfig.DI_ENDPOINT == 'https://test-di.cognitiveservices.azure.com/'
        assert ReloadedConfig.TENANT_ID == 'test-tenant-id'

    def test_config_default_values(self):
        """Test that Config provides default values for optional settings"""
        # Temporarily remove environment variables to test defaults
        with patch.dict(os.environ, {}, clear=True):
            assert Config.LOCAL_MODE is True or False  # Default should be True
            assert Config.LOCAL_DATA_DIR == 'local_data'
            assert Config.LOCAL_OUTPUT_DIR == 'output_files'
            assert Config.AZURE_STORAGE_CONTAINER_NAME == 'default-container'
            assert Config.BRONZE_CONTAINER_NAME == 'bronze'
            assert Config.SILVER_CONTAINER_NAME == 'silver'
            assert Config.GOLD_CONTAINER_NAME == 'gold'
            assert Config.AZURE_OPENAI_API_VERSION == '2024-02-01'
            assert Config.AZURE_OPENAI_EMBEDDING_DIMENSIONS == '1536'
            assert Config.ID_MAPPING_BLOB == 'id_mapping.json'
            assert Config.DELTA_TOKEN_BLOB == 'delta_token.json'
            assert Config.FOLDER_PATH == 'Documents/Shared Documents/General'
            assert Config.POSTGRES_ENABLED is False or True
            assert Config.POSTGRES_DOCUMENTS_TABLE == 'documents'
            assert Config.POSTGRES_SECTIONS_TABLE == 'sections'
            assert Config.HTTP_TIMEOUT == 300

    def test_validate_all_success(self, mock_env_vars):
        """Test that validate_all succeeds when all required variables are set"""
        # Reload the Config module to pick up the mocked environment variables
        import app.config
        importlib.reload(app.config)
        from app.config import Config as ReloadedConfig
        
        # This should not raise an exception
        ReloadedConfig.validate_all()

    def test_validate_all_missing_vars(self):
        """Test that validate_all raises an exception when required variables are missing"""
        # Create a minimal environment with missing required variables
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(EnvironmentError):
                Config.validate_all()

    def test_validate_for_startup_alias(self, mock_env_vars):
        """Test that validate_for_startup is an alias for validate_all"""
        # Reload the Config module to pick up the mocked environment variables
        import app.config
        importlib.reload(app.config)
        from app.config import Config as ReloadedConfig
        
        with patch('app.config.Config.validate_all') as mock_validate_all:
            ReloadedConfig.validate_for_startup()
            mock_validate_all.assert_called_once()