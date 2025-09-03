import pytest
from unittest.mock import patch, MagicMock

from app.document_intelligence import analyze_pdf_and_extract

class TestDocumentIntelligence:
    """Test cases for the document_intelligence module"""

    def test_analyze_pdf_and_extract_success(self, mock_env_vars, mock_document_intelligence_client):
        """Test successful PDF analysis and extraction"""
        # Mock the analyze_document response
        mock_analyze_result = MagicMock()
        mock_analyze_result.content = {
            "pages": [
                {"pageNumber": 1, "lines": [{"content": "Test content"}]}
            ],
            "tables": [],
            "paragraphs": [{"content": "Test paragraph"}]
        }
        mock_document_intelligence_client.begin_analyze_document.return_value.result.return_value = mock_analyze_result
        
        # Test the function
        pdf_bytes = b"test pdf content"
        file_name = "test.pptx"
        sp_id = "test-sp-id"
        id_mapping = {}
        
        result = analyze_pdf_and_extract(pdf_bytes, file_name, sp_id, id_mapping)
        
        # Verify the result
        assert result is not None
        assert "pages" in result
        assert "tables" in result
        assert "paragraphs" in result
        
        # Verify the client was called correctly
        mock_document_intelligence_client.begin_analyze_document.assert_called_once()

    def test_analyze_pdf_and_extract_client_error(self, mock_env_vars):
        """Test PDF analysis with client initialization error"""
        with patch('app.document_intelligence.DocumentIntelligenceClient', side_effect=Exception("Client error")):
            result = analyze_pdf_and_extract(b"test pdf content", "test.pptx", "test-sp-id", {})
        
        assert result is None

    def test_analyze_pdf_and_extract_analysis_error(self, mock_env_vars, mock_document_intelligence_client):
        """Test PDF analysis with analysis error"""
        mock_document_intelligence_client.begin_analyze_document.side_effect = Exception("Analysis error")
        
        result = analyze_pdf_and_extract(b"test pdf content", "test.pptx", "test-sp-id", {})
        
        assert result is None