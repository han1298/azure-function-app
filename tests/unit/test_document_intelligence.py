import pytest
from unittest.mock import patch, MagicMock
from azure.core.exceptions import HttpResponseError
from azure.core.credentials import AzureKeyCredential

from app.document_intelligence import (
    analyze_pdf_and_extract,
    _get_document_intelligence_client,
    analyze_document_with_retry
)

class TestDocumentIntelligence:
    """Test cases for the document_intelligence module"""

    def test_get_document_intelligence_client_success(self, mock_env_vars):
        """Test successful Document Intelligence client initialization"""
        # Reset global client
        import app.document_intelligence
        app.document_intelligence._document_intelligence_client = None
        
        with patch('app.document_intelligence.DocumentIntelligenceClient') as mock_client, \
             patch('app.document_intelligence.Config') as mock_config:
            
            mock_config.DI_ENDPOINT = "https://test.cognitiveservices.azure.com/"
            mock_config.DI_API_KEY = "test-key"
            
            mock_client_instance = MagicMock()
            mock_client.return_value = mock_client_instance
            
            result = _get_document_intelligence_client()
            
            assert result == mock_client_instance
            # Don't check the exact credential object - just verify it was called
            mock_client.assert_called_once()

    def test_get_document_intelligence_client_missing_endpoint(self, mock_env_vars):
        """Test Document Intelligence client with missing endpoint"""
        import app.document_intelligence
        app.document_intelligence._document_intelligence_client = None
        
        with patch('app.document_intelligence.Config') as mock_config:
            mock_config.DI_ENDPOINT = None
            mock_config.DI_API_KEY = "test-key"
            
            result = _get_document_intelligence_client()
            
            assert result is None

    def test_get_document_intelligence_client_missing_key(self, mock_env_vars):
        """Test Document Intelligence client with missing API key"""
        import app.document_intelligence
        app.document_intelligence._document_intelligence_client = None
        
        with patch('app.document_intelligence.Config') as mock_config:
            mock_config.DI_ENDPOINT = "https://test.cognitiveservices.azure.com/"
            mock_config.DI_API_KEY = None
            
            result = _get_document_intelligence_client()
            
            assert result is None

    def test_get_document_intelligence_client_initialization_error(self, mock_env_vars):
        """Test Document Intelligence client initialization error"""
        import app.document_intelligence
        app.document_intelligence._document_intelligence_client = None
        
        with patch('app.document_intelligence.DocumentIntelligenceClient') as mock_client, \
             patch('app.document_intelligence.Config') as mock_config:
            
            mock_config.DI_ENDPOINT = "https://test.cognitiveservices.azure.com/"
            mock_config.DI_API_KEY = "test-key"
            
            mock_client.side_effect = Exception("Client initialization failed")
            
            with pytest.raises(Exception, match="Client initialization failed"):
                _get_document_intelligence_client()

    def test_get_document_intelligence_client_reuse_existing(self, mock_env_vars):
        """Test reusing existing Document Intelligence client"""
        mock_client = MagicMock()
        
        import app.document_intelligence
        app.document_intelligence._document_intelligence_client = mock_client
        
        result = _get_document_intelligence_client()
        assert result == mock_client

    def test_analyze_document_with_retry_success(self, mock_env_vars):
        """Test successful document analysis with retry"""
        mock_client = MagicMock()
        mock_poller = MagicMock()
        mock_result = MagicMock()
        mock_poller.result.return_value = mock_result
        mock_client.begin_analyze_document.return_value = mock_poller
        
        result = analyze_document_with_retry(mock_client, b"test document bytes")
        
        assert result == mock_result
        mock_client.begin_analyze_document.assert_called_once_with("prebuilt-layout", b"test document bytes")

    def test_analyze_pdf_and_extract_success(self, mock_env_vars):
        """Test successful PDF analysis and extraction"""
        mock_paragraph = MagicMock()
        mock_paragraph.content = "Test paragraph"
        mock_paragraph.role = "title"
        mock_paragraph.bounding_regions = []
        
        mock_page = MagicMock()
        mock_page.page_number = 1
        mock_page.width = 612
        mock_page.height = 792
        mock_page.unit = "pixel"
        
        mock_result = MagicMock()
        mock_result.paragraphs = [mock_paragraph]
        mock_result.tables = []
        mock_result.pages = [mock_page]
        
        with patch('app.document_intelligence._get_document_intelligence_client') as mock_get_client, \
             patch('app.document_intelligence.analyze_document_with_retry', return_value=mock_result):
            
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            
            pdf_bytes = b"test pdf content"
            file_name = "test.pptx"
            sp_id = "test-sp-id"
            id_mapping = {}
            
            result = analyze_pdf_and_extract(pdf_bytes, file_name, sp_id, id_mapping)
            
            assert result is not None
            assert "paragraphs" in result
            assert "tables" in result
            assert "pages" in result
            assert len(result["paragraphs"]) == 1
            assert result["paragraphs"][0]["content"] == "Test paragraph"
            assert result["paragraphs"][0]["role"] == "title"

    def test_analyze_pdf_and_extract_client_none(self, mock_env_vars):
        """Test PDF analysis when client is None"""
        with patch('app.document_intelligence._get_document_intelligence_client', return_value=None):
            result = analyze_pdf_and_extract(b"test pdf content", "test.pptx", "test-sp-id", {})
        
        assert result is None

    def test_analyze_pdf_and_extract_no_content(self, mock_env_vars):
        """Test PDF analysis with no extracted content"""
        mock_result = MagicMock()
        mock_result.paragraphs = []
        mock_result.tables = []
        mock_result.pages = []
        
        with patch('app.document_intelligence._get_document_intelligence_client') as mock_get_client, \
             patch('app.document_intelligence.analyze_document_with_retry', return_value=mock_result):
            
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            
            result = analyze_pdf_and_extract(b"test pdf content", "test.pptx", "test-sp-id", {})
            
            assert result is None

    def test_analyze_pdf_and_extract_with_tables(self, mock_env_vars):
        """Test PDF analysis with tables"""
        mock_paragraph = MagicMock()
        mock_paragraph.content = "Test paragraph"
        mock_paragraph.role = "paragraph"
        mock_paragraph.bounding_regions = []
        
        mock_cell1 = MagicMock()
        mock_cell1.content = "Cell 1"
        mock_cell1.row_index = 0
        mock_cell1.column_index = 0
        
        mock_cell2 = MagicMock()
        mock_cell2.content = "Cell 2"
        mock_cell2.row_index = 0
        mock_cell2.column_index = 1
        
        mock_table = MagicMock()
        mock_table.cells = [mock_cell1, mock_cell2]
        mock_table.bounding_regions = []
        
        mock_page = MagicMock()
        mock_page.page_number = 1
        mock_page.width = 612
        mock_page.height = 792
        mock_page.unit = "pixel"
        
        mock_result = MagicMock()
        mock_result.paragraphs = [mock_paragraph]
        mock_result.tables = [mock_table]
        mock_result.pages = [mock_page]
        
        with patch('app.document_intelligence._get_document_intelligence_client') as mock_get_client, \
             patch('app.document_intelligence.analyze_document_with_retry', return_value=mock_result):
            
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            
            result = analyze_pdf_and_extract(b"test pdf content", "test.pdf", "test-sp-id", {})
            
            assert result is not None
            assert len(result["tables"]) == 1
            assert len(result["tables"][0]["cells"]) == 2
            assert result["tables"][0]["cells"][0]["content"] == "Cell 1"
            assert result["tables"][0]["cells"][1]["content"] == "Cell 2"

    def test_analyze_pdf_and_extract_with_bounding_regions_numeric(self, mock_env_vars):
        """Test PDF analysis with numeric bounding regions"""
        mock_bounding_region = MagicMock()
        mock_bounding_region.page_number = 1
        mock_bounding_region.polygon = [100, 200, 300, 400, 500, 600, 700, 800]  # x,y pairs
        
        mock_paragraph = MagicMock()
        mock_paragraph.content = "Test paragraph"
        mock_paragraph.role = "paragraph"
        mock_paragraph.bounding_regions = [mock_bounding_region]
        
        mock_result = MagicMock()
        mock_result.paragraphs = [mock_paragraph]
        mock_result.tables = []
        mock_result.pages = []
        
        with patch('app.document_intelligence._get_document_intelligence_client') as mock_get_client, \
             patch('app.document_intelligence.analyze_document_with_retry', return_value=mock_result):
            
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            
            result = analyze_pdf_and_extract(b"test pdf content", "test.pdf", "test-sp-id", {})
            
            assert result is not None
            assert len(result["paragraphs"]) == 1
            assert len(result["paragraphs"][0]["boundingRegions"]) == 1
            assert result["paragraphs"][0]["boundingRegions"][0]["pageNumber"] == 1
            assert len(result["paragraphs"][0]["boundingRegions"][0]["polygon"]) == 4

    def test_analyze_pdf_and_extract_with_bounding_regions_objects(self, mock_env_vars):
        """Test PDF analysis with object bounding regions"""
        mock_point1 = MagicMock()
        mock_point1.x = 100
        mock_point1.y = 200
        
        mock_point2 = MagicMock()
        mock_point2.x = 300
        mock_point2.y = 400
        
        mock_bounding_region = MagicMock()
        mock_bounding_region.page_number = 1
        mock_bounding_region.polygon = [mock_point1, mock_point2]
        
        mock_paragraph = MagicMock()
        mock_paragraph.content = "Test paragraph"
        mock_paragraph.role = "paragraph"
        mock_paragraph.bounding_regions = [mock_bounding_region]
        
        mock_result = MagicMock()
        mock_result.paragraphs = [mock_paragraph]
        mock_result.tables = []
        mock_result.pages = []
        
        with patch('app.document_intelligence._get_document_intelligence_client') as mock_get_client, \
             patch('app.document_intelligence.analyze_document_with_retry', return_value=mock_result):
            
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            
            result = analyze_pdf_and_extract(b"test pdf content", "test.pdf", "test-sp-id", {})
            
            assert result is not None
            assert len(result["paragraphs"][0]["boundingRegions"][0]["polygon"]) == 2
            assert result["paragraphs"][0]["boundingRegions"][0]["polygon"][0]["x"] == 100
            assert result["paragraphs"][0]["boundingRegions"][0]["polygon"][0]["y"] == 200

    def test_analyze_pdf_and_extract_with_odd_polygon_points(self, mock_env_vars):
        """Test PDF analysis with odd number of polygon points"""
        mock_bounding_region = MagicMock()
        mock_bounding_region.page_number = 1
        mock_bounding_region.polygon = [100, 200, 300]  # Odd number of points
        
        mock_paragraph = MagicMock()
        mock_paragraph.content = "Test paragraph"
        mock_paragraph.role = "paragraph"
        mock_paragraph.bounding_regions = [mock_bounding_region]
        
        mock_result = MagicMock()
        mock_result.paragraphs = [mock_paragraph]
        mock_result.tables = []
        mock_result.pages = []
        
        with patch('app.document_intelligence._get_document_intelligence_client') as mock_get_client, \
             patch('app.document_intelligence.analyze_document_with_retry', return_value=mock_result):
            
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            
            result = analyze_pdf_and_extract(b"test pdf content", "test.pdf", "test-sp-id", {})
            
            assert result is not None
            # Should only create one point from the first pair
            assert len(result["paragraphs"][0]["boundingRegions"][0]["polygon"]) == 1

    def test_analyze_pdf_and_extract_with_malformed_polygon_points(self, mock_env_vars):
        """Test PDF analysis with malformed polygon points"""
        mock_malformed_point = "not a point object"
        
        mock_bounding_region = MagicMock()
        mock_bounding_region.page_number = 1
        mock_bounding_region.polygon = [mock_malformed_point]
        
        mock_paragraph = MagicMock()
        mock_paragraph.content = "Test paragraph"
        mock_paragraph.role = "paragraph"
        mock_paragraph.bounding_regions = [mock_bounding_region]
        
        mock_result = MagicMock()
        mock_result.paragraphs = [mock_paragraph]
        mock_result.tables = []
        mock_result.pages = []
        
        with patch('app.document_intelligence._get_document_intelligence_client') as mock_get_client, \
             patch('app.document_intelligence.analyze_document_with_retry', return_value=mock_result):
            
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            
            result = analyze_pdf_and_extract(b"test pdf content", "test.pdf", "test-sp-id", {})
            
            assert result is not None
            # Should skip malformed points
            assert len(result["paragraphs"][0]["boundingRegions"][0]["polygon"]) == 0

    def test_analyze_pdf_and_extract_http_response_error(self, mock_env_vars):
        """Test PDF analysis with HTTP response error"""
        with patch('app.document_intelligence._get_document_intelligence_client') as mock_get_client, \
             patch('app.document_intelligence.analyze_document_with_retry') as mock_analyze:
            
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            mock_analyze.side_effect = HttpResponseError("API Error")
            
            result = analyze_pdf_and_extract(b"test pdf content", "test.pdf", "test-sp-id", {})
            
            assert result is None

    def test_analyze_pdf_and_extract_general_exception(self, mock_env_vars):
        """Test PDF analysis with general exception"""
        with patch('app.document_intelligence._get_document_intelligence_client') as mock_get_client, \
             patch('app.document_intelligence.analyze_document_with_retry') as mock_analyze:
            
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            mock_analyze.side_effect = Exception("General error")
            
            result = analyze_pdf_and_extract(b"test pdf content", "test.pdf", "test-sp-id", {})
            
            assert result is None

    def test_analyze_pdf_with_complex_structure(self, mock_env_vars):
        """Test PDF analysis with complex document structure"""
        mock_paragraph1 = MagicMock()
        mock_paragraph1.content = "First paragraph"
        mock_paragraph1.role = "title"
        mock_paragraph1.bounding_regions = []
        
        mock_paragraph2 = MagicMock()
        mock_paragraph2.content = "Second paragraph"
        mock_paragraph2.role = "paragraph"
        mock_paragraph2.bounding_regions = []
        
        mock_page1 = MagicMock()
        mock_page1.page_number = 1
        mock_page1.width = 612
        mock_page1.height = 792
        mock_page1.unit = "pixel"
        
        mock_page2 = MagicMock()
        mock_page2.page_number = 2
        mock_page2.width = 612
        mock_page2.height = 792
        mock_page2.unit = "pixel"
        
        mock_result = MagicMock()
        mock_result.paragraphs = [mock_paragraph1, mock_paragraph2]
        mock_result.tables = []
        mock_result.pages = [mock_page1, mock_page2]
        
        with patch('app.document_intelligence._get_document_intelligence_client') as mock_get_client, \
             patch('app.document_intelligence.analyze_document_with_retry', return_value=mock_result):
            
            mock_client = MagicMock()
            mock_get_client.return_value = mock_client
            
            result = analyze_pdf_and_extract(b"test pdf content", "test.pdf", "test-sp-id", {})
            
            assert result is not None
            assert len(result["paragraphs"]) == 2
            assert len(result["pages"]) == 2
            assert result["paragraphs"][0]["content"] == "First paragraph"
            assert result["paragraphs"][1]["content"] == "Second paragraph"

    def test_analyze_pdf_different_file_types(self, mock_env_vars):
        """Test PDF analysis with different file types"""
        mock_paragraph = MagicMock()
        mock_paragraph.content = "Test content"
        mock_paragraph.role = "paragraph"
        mock_paragraph.bounding_regions = []
        
        mock_page = MagicMock()
        mock_page.page_number = 1
        mock_page.width = 612
        mock_page.height = 792
        mock_page.unit = "pixel"
        
        mock_result = MagicMock()
        mock_result.paragraphs = [mock_paragraph]
        mock_result.tables = []
        mock_result.pages = [mock_page]
        
        file_types = ["test.docx", "test.xlsx", "test.ppt"]
        
        for file_type in file_types:
            with patch('app.document_intelligence._get_document_intelligence_client') as mock_get_client, \
                 patch('app.document_intelligence.analyze_document_with_retry', return_value=mock_result):
                
                mock_client = MagicMock()
                mock_get_client.return_value = mock_client
                
                result = analyze_pdf_and_extract(b"test content", file_type, "test-sp-id", {})
                assert result is not None