import pytest
from unittest.mock import patch, MagicMock

from app.document_intelligence import analyze_pdf_and_extract

class TestDocumentIntelligence:
    """Test cases for the document_intelligence module"""

    def test_analyze_pdf_and_extract_success(self, mock_env_vars):
        """Test successful PDF analysis and extraction"""
        mock_paragraph = MagicMock()
        mock_paragraph.content = "Test paragraph"
        
        mock_page = MagicMock()
        mock_page.page_number = 1
        mock_page.lines = [{"content": "Test content"}]
        
        mock_result = MagicMock()
        mock_result.paragraphs = [mock_paragraph]
        mock_result.tables = []
        mock_result.pages = [mock_page]
        
        with patch('app.document_intelligence.analyze_document_with_retry', return_value=mock_result):
            pdf_bytes = b"test pdf content"
            file_name = "test.pptx"
            sp_id = "test-sp-id"
            id_mapping = {}
            
            result = analyze_pdf_and_extract(pdf_bytes, file_name, sp_id, id_mapping)
            
            assert result is not None

    def test_analyze_pdf_and_extract_client_error(self, mock_env_vars):
        """Test PDF analysis with client initialization error"""
        with patch('app.document_intelligence.DocumentIntelligenceClient', side_effect=Exception("Client error")):
            result = analyze_pdf_and_extract(b"test pdf content", "test.pptx", "test-sp-id", {})
        
        assert result is None

    def test_analyze_pdf_and_extract_analysis_error(self, mock_env_vars):
        """Test PDF analysis with analysis error"""
        with patch('app.document_intelligence.analyze_document_with_retry', side_effect=Exception("Analysis error")):
            result = analyze_pdf_and_extract(b"test pdf content", "test.pptx", "test-sp-id", {})
        
        assert result is None

    def test_analyze_pdf_with_tables(self, mock_env_vars):
        """Test PDF analysis with tables"""
        mock_paragraph = MagicMock()
        mock_paragraph.content = "Test paragraph"
        
        mock_table = MagicMock()
        mock_table.cells = [MagicMock(content="Cell 1"), MagicMock(content="Cell 2")]
        
        mock_page = MagicMock()
        mock_page.page_number = 1
        mock_page.lines = [{"content": "Test content"}]
        
        mock_result = MagicMock()
        mock_result.paragraphs = [mock_paragraph]
        mock_result.tables = [mock_table]
        mock_result.pages = [mock_page]
        
        with patch('app.document_intelligence.analyze_document_with_retry', return_value=mock_result):
            result = analyze_pdf_and_extract(b"test pdf content", "test.pdf", "test-sp-id", {})
            
            assert result is not None



    def test_analyze_pdf_with_complex_structure(self, mock_env_vars):
        """Test PDF analysis with complex document structure"""
        mock_paragraph1 = MagicMock()
        mock_paragraph1.content = "First paragraph"
        mock_paragraph2 = MagicMock()
        mock_paragraph2.content = "Second paragraph"
        
        mock_page1 = MagicMock()
        mock_page1.page_number = 1
        mock_page1.lines = [{"content": "Page 1 content"}]
        
        mock_page2 = MagicMock()
        mock_page2.page_number = 2
        mock_page2.lines = [{"content": "Page 2 content"}]
        
        mock_result = MagicMock()
        mock_result.paragraphs = [mock_paragraph1, mock_paragraph2]
        mock_result.tables = []
        mock_result.pages = [mock_page1, mock_page2]
        
        with patch('app.document_intelligence.analyze_document_with_retry', return_value=mock_result):
            result = analyze_pdf_and_extract(b"test pdf content", "test.pdf", "test-sp-id", {})
            
            assert result is not None

    def test_analyze_pdf_different_file_types(self, mock_env_vars):
        """Test PDF analysis with different file types"""
        mock_paragraph = MagicMock()
        mock_paragraph.content = "Test content"
        
        mock_page = MagicMock()
        mock_page.page_number = 1
        mock_page.lines = [{"content": "Test content"}]
        
        mock_result = MagicMock()
        mock_result.paragraphs = [mock_paragraph]
        mock_result.tables = []
        mock_result.pages = [mock_page]
        
        file_types = ["test.docx", "test.xlsx", "test.ppt"]
        
        for file_type in file_types:
            with patch('app.document_intelligence.analyze_document_with_retry', return_value=mock_result):
                result = analyze_pdf_and_extract(b"test content", file_type, "test-sp-id", {})
                assert result is not None