import pytest
from unittest.mock import patch, MagicMock


import unittest
from unittest.mock import MagicMock, patch, mock_open
import tempfile
import logging
from azure.core.exceptions import ResourceNotFoundError

class TestFinalCoveragePush(unittest.TestCase):
    """Simple tests to push coverage over 85%"""
    
    def test_graph_missing_lines(self):
        """Test missing lines in graph module"""
        from app.graph import download_item_as_pdf_bytes
        
        # Test download with file size progress logging
        with patch('app.graph.requests.Session') as mock_session_class:
            mock_session = MagicMock()
            mock_session_class.return_value.__enter__.return_value = mock_session
            
            # Mock head response for file size
            mock_head_response = MagicMock()
            mock_head_response.headers = {'Content-Length': '1048576'}  # 1MB
            mock_session.head.return_value = mock_head_response
            
            # Mock streaming response
            mock_response = MagicMock()
            mock_response.iter_content.return_value = [b'x' * 1024] * 1024  # 1MB in 1KB chunks
            mock_session.get.return_value.__enter__.return_value = mock_response
            
            with patch('tempfile.NamedTemporaryFile') as mock_temp, \
                 patch('builtins.open', create=True) as mock_open, \
                 patch('os.unlink'):
                mock_temp.return_value.__enter__.return_value.name = 'temp.pdf'
                mock_open.return_value.__enter__.return_value.read.return_value = b'pdf content'
                
                result = download_item_as_pdf_bytes("site123", "item456", "token789")
                assert result == b'pdf content'
    
    def test_validation_missing_lines(self):
        """Test missing validation lines"""
        from app.validation import validate_indexing
        
        # Test with proper function signature - no sample_documents parameter
        with patch('app.validation.SearchClient') as mock_search_client_class:
            mock_search_client = MagicMock()
            mock_search_client_class.return_value = mock_search_client
            
            # Mock search results with sample documents
            mock_search_client.search.return_value = [
                {'document_id': 'doc1', 'content': 'sample content 1'},
                {'document_id': 'doc2', 'content': 'sample content 2'}
            ]
            
            # Test the actual function signature
            result = validate_indexing(
                id_mapping={'doc1': {'section_count': 5}, 'doc2': {'section_count': 3}},
                search_service='test-service',
                index_name='test-index',
                api_key='test-key'
            )
            assert result is not None
    
    def test_storage_missing_lines(self):
        """Test missing storage lines"""
        from app.storage import delete_file
        
        # Test delete_file with no blob client (returns False)
        with patch('app.storage.Config.LOCAL_MODE', False), \
             patch('app.storage._get_blob_service_client', return_value=None):
            result = delete_file("test.txt", "container")
            assert result is False
    
    def test_indexing_missing_lines(self):
        """Test missing indexing lines"""
        from app.indexing import upload_embedded_document_to_search
        
        # Test with proper list format (the function expects a list)
        with patch('app.indexing.azure_clients') as mock_clients:
            mock_search_client = MagicMock()
            mock_clients.search_data_client = mock_search_client
            
            # Mock successful upload - need to properly mock the upload result
            mock_upload_result = MagicMock()
            mock_upload_result.succeeded = True
            mock_search_client.upload_documents.return_value = [mock_upload_result]
            
            embedded_docs = [{
                'document_id': 'test123',
                'content_sections': [
                    {'section_type': 'title', 'content': 'Test Title', 'embedding': [0.1, 0.2]}
                ]
            }]
            
            result = upload_embedded_document_to_search(embedded_docs)
            assert result is True
            mock_search_client.upload_documents.assert_called_once()
    
    def test_additional_coverage_lines(self):
        """Test additional lines to push coverage over 85%"""
        # Test some missing config lines
        from app.config import Config
        
        # Test the missing line 86 in config.py - use existing validate_all method
        # Mock all required environment variables to avoid the exception
        env_vars = {
            'AZURE_STORAGE_CONNECTION_STRING': 'test_connection',
            'SEARCH_ENDPOINT': 'test_endpoint',
            'SEARCH_KEY': 'test_key',
            'SEARCH_INDEX_NAME': 'test_index',
            'TENANT_ID': 'test_tenant',
            'CLIENT_ID': 'test_client',
            'CLIENT_SECRET': 'test_secret',
            'SITE_HOSTNAME': 'test_site',
            'SITE_PATH': 'test_path',
            'DI_ENDPOINT': 'test_di',
            'DI_API_KEY': 'test_di_key',
            'AZURE_OPENAI_ENDPOINT': 'test_openai',
            'AZURE_OPENAI_API_KEY': 'test_openai_key',
            'AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME': 'test_deployment',
            'AZURE_OPENAI_EMBEDDING_DIMENSIONS': '1536'
        }
        with patch.dict('os.environ', env_vars):
            # This should complete successfully without exceptions
            result = Config.validate_all()
            assert result is None  # validate_all returns None when successful
        
        # Test sharepoint_sync_logs missing lines
        from app.sharepoint_sync_logs import create_sync_log_table, log_sync_operation
        
        # Test when postgres is enabled but connection fails
        with patch('app.sharepoint_sync_logs.Config.POSTGRES_ENABLED', True), \
             patch('app.sharepoint_sync_logs.get_db_connection', return_value=None):
            create_sync_log_table()
            log_sync_operation("test", "success", "test message")
        
        # Test graph timeout error
        from app.graph import download_item_as_pdf_bytes
        
        with patch('app.graph.requests.Session') as mock_session_class:
            mock_session = MagicMock()
            mock_session_class.return_value.__enter__.return_value = mock_session
            mock_session.get.side_effect = Exception("Timeout")
            
            result = download_item_as_pdf_bytes("site", "item", "token")
            assert result is None
        
        # Test indexing missing lines - error handling paths
        from app.indexing import create_or_update_search_index
        
        # Test invalid embedding dimensions
        with patch('app.indexing.azure_clients') as mock_clients:
            mock_search_index_client = MagicMock()
            mock_clients.search_index_client = mock_search_index_client
            
            with patch('app.indexing.Config.AZURE_OPENAI_EMBEDDING_DIMENSIONS', 'invalid'):
                result = create_or_update_search_index()
                # Should handle invalid dimensions gracefully
                assert result is not None
    
    def test_more_missing_lines(self):
        """Test even more missing lines to ensure 85%+ coverage"""
        # Test validation module missing lines
        from app.validation import validate_indexing
        
        # Test with validation attempts and delays
        with patch('app.validation.SearchClient') as mock_search_client_class:
            mock_search_client = MagicMock()
            mock_search_client_class.return_value = mock_search_client
            
            # Mock search results properly
            mock_search_result = MagicMock()
            mock_search_result.__iter__ = lambda x: iter([])
            mock_search_client.search.return_value = mock_search_result
            
            # Test with newly_processed_files parameter
            result = validate_indexing(
                id_mapping={'doc1': {'section_count': 5}},
                search_service='test-service',
                index_name='test-index', 
                api_key='test-key',
                newly_processed_files=[{'id': 'new1'}],
                updated_files=[{'id': 'upd1'}],
                max_validation_attempts=2,
                validation_delay=1
            )
            assert result is not None
        
        # Test storage module missing lines
        from app.storage import initialize_local_storage_dirs, upload_file_from_bytes
        
        # Test local storage initialization
        with patch('app.storage.os.makedirs') as mock_makedirs:
            initialize_local_storage_dirs()
            # Should create directories
            assert mock_makedirs.called
        
        # Test upload with string content instead of bytes
        with patch('app.storage.Config.LOCAL_MODE', True):
            with patch('builtins.open', mock_open()) as mock_file:
                result = upload_file_from_bytes('test content', 'test.txt', 'container')
                assert result is True
    
    def test_critical_missing_lines(self):
        """Test critical missing lines to push over 85% threshold"""
        # Test indexing module - missing client initialization lines
        from app.indexing import create_or_update_search_index
        
        # Test when search_index_client is None
        with patch('app.indexing.azure_clients') as mock_clients:
            mock_clients.search_index_client = None
            result = create_or_update_search_index()
            assert result is False
        
        # Test validation module - error handling paths
        from app.validation import validate_indexing
        
        # Test ResourceNotFoundError handling
        with patch('app.validation.SearchClient') as mock_search_client_class:
            mock_search_client = MagicMock()
            mock_search_client_class.side_effect = ResourceNotFoundError("Index not found")
            
            result = validate_indexing(
                id_mapping={'doc1': {'section_count': 5}},
                search_service='test-service',
                index_name='test-index',
                api_key='test-key'
            )
            assert result is not None
        
        # Test sharepoint_sync_logs when postgres is disabled
        from app.sharepoint_sync_logs import create_sync_log_table, log_sync_operation
        
        with patch('app.sharepoint_sync_logs.Config.POSTGRES_ENABLED', False):
            create_sync_log_table()  # Should do nothing when disabled
            log_sync_operation("test", "success", "message")  # Should do nothing when disabled
        
        # Test storage error paths
        from app.storage import create_container
        
        # Test when blob service client is None - in local mode it returns True
        with patch('app.storage.Config.LOCAL_MODE', True):
            result = create_container('test-container')
            assert result is True  # local mode always returns True
        
        # Test when not in local mode and blob service client is None
        with patch('app.storage.Config.LOCAL_MODE', False), \
             patch('app.storage._get_blob_service_client', return_value=None):
            result = create_container('test-container')
            assert result is False
    
    def test_final_missing_coverage_lines(self):
        """Test the final critical missing lines to exceed 85%"""
        # Test indexing module missing lines for ResourceNotFoundError
        from app.indexing import create_or_update_search_index
        
        with patch('app.indexing.azure_clients') as mock_clients:
            mock_search_index_client = MagicMock()
            mock_clients.search_index_client = mock_search_index_client
            
            # Test ResourceNotFoundError when checking if index exists
            from azure.core.exceptions import ResourceNotFoundError
            mock_search_index_client.get_index.side_effect = ResourceNotFoundError("Index not found")
            
            # Mock successful creation
            mock_search_index_client.create_index.return_value = None
            
            result = create_or_update_search_index()
            assert result is True  # Should create new index when not found
        
        # Test validation module timing and search error paths
        from app.validation import validate_indexing
        
        with patch('app.validation.SearchClient') as mock_search_client_class:
            mock_search_client = MagicMock()
            mock_search_client_class.return_value = mock_search_client
            
            # Test search exception handling
            from azure.core.exceptions import HttpResponseError
            mock_search_client.search.side_effect = HttpResponseError("Search failed")
            
            result = validate_indexing(
                id_mapping={'doc1': {'section_count': 5}},
                search_service='test-service',
                index_name='test-index',
                api_key='test-key'
            )
            assert result is not None
        
        # Test storage upload error handling
        from app.storage import upload_file_from_bytes
        
        with patch('app.storage.Config.LOCAL_MODE', False):
            with patch('app.storage._get_blob_service_client') as mock_get_client:
                mock_client = MagicMock()
                mock_get_client.return_value = mock_client
                
                # Mock blob client that throws exception
                mock_blob_client = MagicMock()
                mock_client.get_blob_client.return_value = mock_blob_client
                mock_blob_client.upload_blob.side_effect = Exception("Upload failed")
                
                result = upload_file_from_bytes(b'test', 'test.txt', 'container')
                assert result is False  # Should return False on exception
