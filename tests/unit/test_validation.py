import pytest
from unittest.mock import patch, MagicMock
from azure.core.exceptions import ResourceNotFoundError, HttpResponseError

from app.validation import validate_indexing

class TestValidation:
    """Test cases for the validation module"""

    def test_validate_indexing_success(self, mock_env_vars):
        """Test successful validation"""
        id_mapping = {
            "test-id-1": {
                "name": "test-file.pptx",
                "indexed_sections_count": 2
            }
        }
        
        mock_search_client = MagicMock()
        mock_search_client.get_document_count.return_value = 2
        mock_search_client.search.return_value = [
            {"id": "doc1", "content": "test", "sp_id": "test-id-1"},
            {"id": "doc2", "content": "test2", "sp_id": "test-id-1"}
        ]
        
        with patch('app.validation.SearchClient', return_value=mock_search_client):
            result = validate_indexing(
                id_mapping, 
                "https://test.search.windows.net",
                "test-index",
                "test-key"
            )
        
        assert result["overall_status"] == "Success"
        assert result["total_indexed_search_documents"] == 2
        assert result["total_expected_source_sections"] == 2
        assert len(result["document_validations"]) == 1

    def test_validate_indexing_missing_config(self, mock_env_vars):
        """Test validation with missing configuration"""
        id_mapping = {"test-id": {"name": "test.pptx", "indexed_sections_count": 1}}
        
        result = validate_indexing(id_mapping, "", "test-index", "test-key")
        
        assert result["overall_status"] == "Skipped"
        assert len(result["errors"]) == 1

    def test_validate_indexing_resource_not_found(self, mock_env_vars):
        """Test validation with index not found"""
        id_mapping = {"test-id": {"name": "test.pptx", "indexed_sections_count": 1}}
        
        with patch('app.validation.SearchClient', side_effect=ResourceNotFoundError("Index not found")):
            result = validate_indexing(
                id_mapping,
                "https://test.search.windows.net",
                "test-index", 
                "test-key"
            )
        
        assert result["overall_status"] == "Failed"
        assert "not found" in result["errors"][0]

    def test_validate_indexing_http_error(self, mock_env_vars):
        """Test validation with HTTP error"""
        id_mapping = {"test-id": {"name": "test.pptx", "indexed_sections_count": 1}}
        
        http_error = HttpResponseError("HTTP error")
        http_error.status_code = 401
        http_error.reason = "Unauthorized"
        
        with patch('app.validation.SearchClient', side_effect=http_error):
            result = validate_indexing(
                id_mapping,
                "https://test.search.windows.net", 
                "test-index",
                "test-key"
            )
        
        assert result["overall_status"] == "Failed"
        assert "HTTP error:" in result["errors"][0]

    def test_validate_indexing_no_expected_sections(self, mock_env_vars):
        """Test validation with no expected sections"""
        id_mapping = {
            "test-id": {
                "name": "test.pptx",
                "indexed_sections_count": 0
            }
        }
        
        mock_search_client = MagicMock()
        mock_search_client.get_document_count.return_value = 0
        
        with patch('app.validation.SearchClient', return_value=mock_search_client):
            result = validate_indexing(
                id_mapping,
                "https://test.search.windows.net",
                "test-index",
                "test-key"
            )
        
        assert result["overall_status"] == "Success"
        assert result["document_validations"][0]["status"] == "Match (No expected sections)"

    def test_validate_indexing_mismatch_fewer_docs(self, mock_env_vars):
        """Test validation with fewer indexed documents than expected"""
        id_mapping = {
            "test-id": {
                "name": "test.pptx", 
                "indexed_sections_count": 3
            }
        }
        
        mock_search_client = MagicMock()
        mock_search_client.get_document_count.return_value = 1
        mock_search_client.search.return_value = [
            {"id": "doc1", "content": "test", "sp_id": "test-id"}
        ]
        
        with patch('app.validation.SearchClient', return_value=mock_search_client):
            result = validate_indexing(
                id_mapping,
                "https://test.search.windows.net",
                "test-index", 
                "test-key"
            )
        
        assert result["overall_status"] == "Partial Success (Missing Indexed Docs)"
        assert result["document_validations"][0]["status"] == "Mismatch (Fewer Indexed Docs)"

    def test_validate_indexing_mismatch_excess_docs(self, mock_env_vars):
        """Test validation with more indexed documents than expected"""
        id_mapping = {
            "test-id": {
                "name": "test.pptx",
                "indexed_sections_count": 1
            }
        }
        
        mock_search_client = MagicMock()
        mock_search_client.get_document_count.return_value = 3
        mock_search_client.search.return_value = [
            {"id": "doc1", "content": "test", "sp_id": "test-id"},
            {"id": "doc2", "content": "test2", "sp_id": "test-id"},
            {"id": "doc3", "content": "test3", "sp_id": "test-id"}
        ]
        
        with patch('app.validation.SearchClient', return_value=mock_search_client):
            result = validate_indexing(
                id_mapping,
                "https://test.search.windows.net",
                "test-index",
                "test-key"
            )
        
        assert result["overall_status"] == "Partial Success (Excess Indexed Docs)"
        assert result["document_validations"][0]["status"] == "Mismatch (Excess Indexed Docs)"

    def test_validate_indexing_search_strategies(self, mock_env_vars):
        """Test validation with different search strategies"""
        id_mapping = {
            "test-id": {
                "name": "test.pptx",
                "indexed_sections_count": 1
            }
        }
        
        mock_search_client = MagicMock()
        mock_search_client.get_document_count.return_value = 1
        
        # First search strategy fails, second succeeds
        mock_search_client.search.side_effect = [
            [],  # sp_id_filter fails
            [{"id": "doc1", "content": "test", "document_id": "test"}]  # document_id_search succeeds
        ]
        
        with patch('app.validation.SearchClient', return_value=mock_search_client):
            result = validate_indexing(
                id_mapping,
                "https://test.search.windows.net",
                "test-index",
                "test-key"
            )
        
        assert result["overall_status"] == "Success"
        assert result["document_validations"][0]["status"] == "Match"

    def test_validate_indexing_with_tables(self, mock_env_vars):
        """Test validation with table data"""
        id_mapping = {
            "test-id": {
                "name": "test.pptx",
                "indexed_sections_count": 1
            }
        }
        
        mock_search_client = MagicMock()
        mock_search_client.get_document_count.return_value = 1
        mock_search_client.search.return_value = [
            {
                "id": "doc1",
                "content": "test",
                "tables": '[["header1", "header2"], ["data1", "data2"]]',
                "sp_id": "test-id"
            }
        ]
        
        with patch('app.validation.SearchClient', return_value=mock_search_client):
            result = validate_indexing(
                id_mapping,
                "https://test.search.windows.net",
                "test-index",
                "test-key"
            )
        
        assert result["overall_status"] == "Success"
        assert result["document_validations"][0]["indexed_tables"] == 1

    def test_validate_indexing_sample_docs_debug(self, mock_env_vars):
        """Test validation with sample documents for debugging"""
        id_mapping = {
            "test-id": {
                "name": "test.pptx",
                "indexed_sections_count": 1
            }
        }
        
        mock_search_client = MagicMock()
        mock_search_client.get_document_count.return_value = 1
        
        # Mock search calls - first for sample docs, then for actual validation
        mock_search_client.search.side_effect = [
            [{"id": "sample1", "document_id": "sample", "sp_id": "sample-id"}],  # Sample docs
            [{"id": "doc1", "content": "test", "sp_id": "test-id"}]  # Actual validation
        ]
        
        with patch('app.validation.SearchClient', return_value=mock_search_client):
            result = validate_indexing(
                id_mapping,
                "https://test.search.windows.net",
                "test-index",
                "test-key"
            )
        
        assert result["overall_status"] == "Success"

    def test_validate_indexing_search_exception(self, mock_env_vars):
        """Test validation with search exception during strategy execution"""
        id_mapping = {
            "test-id": {
                "name": "test.pptx",
                "indexed_sections_count": 1
            }
        }

        mock_search_client = MagicMock()
        mock_search_client.get_document_count.return_value = 1
        # First call for sample docs, then search calls that encounter exception
        mock_search_client.search.side_effect = [
            [],  # Sample docs
            Exception("Search error"),  # Strategy execution fails
        ]

        with patch('app.validation.SearchClient', return_value=mock_search_client):
            result = validate_indexing(
                id_mapping,
                "https://test.search.windows.net",
                "test-index",
                "test-key"
            )

        # When search strategies fail with exception, validation should fail
        assert result["overall_status"] == "Failed"
        assert any("Unexpected error" in error for error in result["errors"])

    def test_validate_indexing_unexpected_error(self, mock_env_vars):
        """Test validation with unexpected error"""
        id_mapping = {"test-id": {"name": "test.pptx", "indexed_sections_count": 1}}
        
        with patch('app.validation.SearchClient', side_effect=Exception("Unexpected error")):
            result = validate_indexing(
                id_mapping,
                "https://test.search.windows.net",
                "test-index",
                "test-key"
            )
        
        assert result["overall_status"] == "Failed"
        assert "unexpected error" in result["errors"][0].lower()

    def test_validate_indexing_timing_info(self, mock_env_vars):
        """Test validation includes timing information"""
        id_mapping = {"test-id": {"name": "test.pptx", "indexed_sections_count": 1}}
        
        mock_search_client = MagicMock()
        mock_search_client.get_document_count.return_value = 1
        mock_search_client.search.return_value = [
            {"id": "doc1", "content": "test", "sp_id": "test-id"}
        ]
        
        with patch('app.validation.SearchClient', return_value=mock_search_client):
            result = validate_indexing(
                id_mapping,
                "https://test.search.windows.net",
                "test-index",
                "test-key"
            )
        
        assert "validation_start_time" in result
        assert "validation_end_time" in result
        assert "validation_duration_ms" in result
        assert result["validation_duration_ms"] >= 0