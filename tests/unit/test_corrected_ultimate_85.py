"""
Corrected Ultimate Test for 85% Coverage
Fixed all test failures and targeting specific missing lines.
"""
import unittest
from unittest.mock import Mock, patch, MagicMock, mock_open, call
import os
import sys
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)

class TestCorrectedUltimate85Coverage(unittest.TestCase):

    def setUp(self):
        """Set up test environment with proper mocking"""
        # Mock environment variables
        env_vars = {
            'AZURE_STORAGE_CONNECTION_STRING': 'DefaultEndpointsProtocol=https;AccountName=test;AccountKey=testkey;EndpointSuffix=core.windows.net',
            'AZURE_STORAGE_CONTAINER': 'default-container',
            'AZURE_SEARCH_ENDPOINT': 'https://test.search.windows.net',
            'AZURE_SEARCH_KEY': 'test_search_key',
            'AZURE_OPENAI_ENDPOINT': 'https://test.openai.azure.com/',
            'AZURE_OPENAI_API_KEY': 'test_openai_key',
            'AZURE_OPENAI_API_VERSION': '2024-02-01',
            'AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME': 'test-embedding',
            'AZURE_OPENAI_EMBEDDING_DIMENSIONS': '1536',
            'AZURE_SEARCH_INDEX': 'test-index',
            'AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT': 'https://test.cognitiveservices.azure.com/',
            'AZURE_DOCUMENT_INTELLIGENCE_KEY': 'test_doc_key',
            'POSTGRES_ENABLED': 'true',
            'POSTGRES_CONNECTION_STRING': 'postgresql://user:pass@localhost:5432/testdb',
            'POSTGRES_DOCUMENTS_TABLE': 'test_documents',
            'POSTGRES_SECTIONS_TABLE': 'test_sections',
            'POSTGRES_VECTOR_INDEX_NAME': 'test_vector_idx',  # Add missing config
            'LOCAL_MODE': 'false',
            'TENANT_ID': 'test_tenant',
            'CLIENT_ID': 'test_client',
            'CLIENT_SECRET': 'test_secret',
            'SITE_HOSTNAME': 'test.sharepoint.com',
            'SITE_PATH': '/sites/test'
        }
        
        self.env_patcher = patch.dict(os.environ, env_vars)
        self.env_patcher.start()

    def tearDown(self):
        """Clean up patches"""
        self.env_patcher.stop()

    @patch('app.config.Config.POSTGRES_VECTOR_INDEX_NAME', 'test_vector_idx')
    @patch('psycopg2.connect')
    def test_massive_postgres_db_coverage_fixed(self, mock_connect):
        """Fixed postgres_db test with proper config"""
        # Mock connection and cursor
        mock_conn = Mock()
        mock_cursor = Mock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        mock_connect.return_value = mock_conn
        
        from app import postgres_db
        from app.config import Config
        
        # Test connection functions
        result = postgres_db.get_pg_connection()
        self.assertEqual(result, mock_conn)
        
        # Test enable_pgvector
        postgres_db.enable_pgvector()
        mock_cursor.execute.assert_called()
        
        # Test create_tables with proper config
        with patch.object(Config, 'POSTGRES_VECTOR_INDEX_NAME', 'test_vector_idx'):
            postgres_db.create_tables()
            self.assertTrue(mock_cursor.execute.called)
        
        # Test insert functions
        document_data = {
            'id': 'test_doc',
            'title': 'Test',
            'content': 'Content',
            'source': 'test.pdf',
            'sharepoint_id': 'sp123'
        }
        postgres_db.insert_document(document_data)
        
        section_data = {
            'document_id': 'test_doc',
            'section_id': 'sec1',
            'content': 'Section content',
            'embedding': [0.1] * 1536
        }
        postgres_db.insert_section(section_data)
        
        # Test query functions
        postgres_db.document_exists('test_doc')
        postgres_db.get_document_sections('test_doc')
        postgres_db.delete_document_sections('test_doc')

    @patch('app.storage.BlobServiceClient')
    @patch('builtins.open', mock_open(read_data='{"test": "mapping_data"}'))
    def test_fixed_mapping_functions(self, mock_blob_service):
        """Fixed mapping.py test with proper local mode handling"""
        # Mock blob service
        mock_client = Mock()
        mock_blob_service.from_connection_string.return_value = mock_client
        mock_blob_client = Mock()
        mock_client.get_blob_client.return_value = mock_blob_client
        mock_blob_client.exists.return_value = False  # Force local mode
        
        from app.mapping import load_id_mapping, save_id_mapping, get_sharepoint_id, add_id_mapping
        
        # Set LOCAL_MODE to true for local file operations
        with patch.dict(os.environ, {'LOCAL_MODE': 'true'}):
            # Test load_id_mapping (should use local file)
            result = load_id_mapping()
            self.assertEqual(result, {"test": "mapping_data"})
            
            # Test save_id_mapping
            test_mapping = {'document_id': 'sharepoint_id'}
            save_id_mapping(test_mapping)
            
            # Test get_sharepoint_id
            sharepoint_id = get_sharepoint_id('document_id')
            self.assertEqual(sharepoint_id, 'sharepoint_id')
            
            # Test add_id_mapping
            add_id_mapping('new_doc', 'new_sp_id')

    @patch('app.storage.BlobServiceClient')
    def test_fixed_state_management_azure_paths(self, mock_blob_service):
        """Fixed state_management test with proper Azure mode"""
        # Mock blob service properly
        mock_client = Mock()
        mock_blob_service.from_connection_string.return_value = mock_client
        mock_blob_client = Mock()
        mock_client.get_blob_client.return_value = mock_blob_client
        
        # Mock blob exists and download
        mock_blob_client.exists.return_value = True
        mock_blob_client.download_blob.return_value.readall.return_value = b'{"document_id": "sharepoint_id", "test": "data"}'
        
        from app.state_management import load_id_mapping, save_id_mapping, get_sharepoint_id
        
        # Force Azure mode
        with patch.dict(os.environ, {'LOCAL_MODE': 'false'}):
            # Test load from Azure
            result = load_id_mapping()
            self.assertIsNotNone(result)
            
            # Test save to Azure
            test_mapping = {'document_id': 'sharepoint_id', 'test': 'data'}
            save_id_mapping(test_mapping)
            mock_blob_client.upload_blob.assert_called()
            
            # Test get_sharepoint_id
            sharepoint_id = get_sharepoint_id('document_id')
            self.assertIsNotNone(sharepoint_id)

    @patch('app.storage.BlobServiceClient')
    @patch('os.makedirs')
    def test_fixed_storage_azure_paths(self, mock_makedirs, mock_blob_service):
        """Fixed storage.py test for Azure paths"""
        # Mock blob service
        mock_client = Mock()
        mock_blob_service.from_connection_string.return_value = mock_client
        mock_container_client = Mock()
        mock_client.get_container_client.return_value = mock_container_client
        mock_blob_client = Mock()
        mock_client.get_blob_client.return_value = mock_blob_client
        
        # Mock successful operations
        mock_container_client.create_container.return_value = None
        mock_blob_client.upload_blob.return_value = None
        mock_blob_client.exists.return_value = False  # Doesn't exist initially
        
        from app.storage import create_container, upload_text, download_text, delete_text, save_to_local
        
        # Force Azure mode
        with patch.dict(os.environ, {'LOCAL_MODE': 'false'}):
            # Test create_container
            result = create_container('test-container')
            self.assertTrue(result)
            
            # Test upload_text
            result = upload_text('test.txt', 'test content', 'test-container')
            self.assertTrue(result)
            
            # Test download_text (doesn't exist)
            result = download_text('test.txt', 'test-container')
            self.assertIsNone(result)
            
            # Test delete_text
            result = delete_text('test.txt', 'test-container')
            self.assertTrue(result)
        
        # Test local mode function
        with patch.dict(os.environ, {'LOCAL_MODE': 'true'}):
            save_to_local('test content', 'test.txt')
            mock_makedirs.assert_called()

    @patch('app.sharepoint_sync_logs.get_pg_connection')
    def test_fixed_sharepoint_sync_logs_coverage(self, mock_get_conn):
        """Fixed sharepoint_sync_logs test"""
        # Mock database connection
        mock_conn = Mock()
        mock_cursor = Mock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        mock_get_conn.return_value = mock_conn
        
        from app.sharepoint_sync_logs import is_postgres_enabled, create_sync_log_table, log_sync_operation
        
        # Test with postgres disabled
        with patch.dict(os.environ, {'POSTGRES_ENABLED': 'false'}):
            result = is_postgres_enabled()
            self.assertFalse(result)
        
        # Test with postgres enabled
        with patch.dict(os.environ, {'POSTGRES_ENABLED': 'true'}):
            result = is_postgres_enabled()
            self.assertTrue(result)
            
            # Test create_sync_log_table
            create_sync_log_table()
            mock_cursor.execute.assert_called()
            
            # Test log_sync_operation
            log_sync_operation('test_id', True, 'success', 'Test message')
            mock_cursor.execute.assert_called()

    def test_restructuring_comprehensive_edge_cases_fixed(self):
        """Fixed restructuring test with proper edge cases"""
        from app.restructuring import restructure_document_analysis
        
        # Test with None analysis result
        result = restructure_document_analysis(None, 'test.pdf')
        self.assertEqual(result, {})
        
        # Test with empty analysis result
        empty_analysis = {}
        result = restructure_document_analysis(empty_analysis, 'test.pdf')
        self.assertEqual(result, {})
        
        # Test with analysis result without paragraphs
        no_paragraphs_analysis = {
            'pages': [{'page_number': 1}],
            'tables': []
        }
        result = restructure_document_analysis(no_paragraphs_analysis, 'test.pdf')
        self.assertEqual(result, {})
        
        # Test with proper analysis result
        proper_analysis = {
            'pages': [{'page_number': 1}],
            'paragraphs': [
                {
                    'content': 'Test paragraph content',
                    'bounding_regions': [{'page_number': 1, 'polygon': [{'x': 0, 'y': 0}]}],
                    'role': 'paragraph'
                }
            ],
            'tables': [
                {
                    'row_count': 2,
                    'column_count': 2,
                    'cells': [
                        {'content': 'Cell 1', 'row_index': 0, 'column_index': 0},
                        {'content': 'Cell 2', 'row_index': 0, 'column_index': 1}
                    ],
                    'bounding_regions': [{'page_number': 1, 'polygon': [{'x': 0, 'y': 0}]}]
                }
            ]
        }
        result = restructure_document_analysis(proper_analysis, 'test.pdf')
        self.assertIsInstance(result, dict)
        self.assertIn('sections', result)

    @patch('builtins.open', mock_open())
    @patch('os.makedirs')
    def test_comprehensive_storage_local_mode(self, mock_makedirs):
        """Test storage.py local mode paths"""
        from app.storage import save_to_local, _get_local_path
        
        # Test local path generation
        path = _get_local_path('test.txt')
        self.assertTrue(path.endswith('test.txt'))
        
        # Test save_to_local
        save_to_local('test content', 'test.txt')
        mock_makedirs.assert_called()

if __name__ == '__main__':
    unittest.main()
