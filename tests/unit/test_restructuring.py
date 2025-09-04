import pytest
from unittest.mock import patch, MagicMock

from app.restructuring import (
    sanitize_key,
    clean_text,
    extract_list_items,
    extract_key_value_pairs_from_text,
    extract_questions_from_text,
    extract_table_data,
    restructure_document_to_desired_format
)

class TestRestructuring:
    """Test cases for the restructuring module"""

    def test_sanitize_key(self):
        """Test key sanitization"""
        assert sanitize_key("test-file_123") == "test-file_123"
        assert sanitize_key("test file.pptx") == "test_file_pptx"
        assert sanitize_key("test@file#123") == "test_file_123"
        assert sanitize_key("___test___") == "test"

    def test_clean_text(self):
        """Test text cleaning"""
        assert clean_text("test-\nword") == "testword"
        assert clean_text("test  multiple   spaces") == "test multiple spaces"
        assert clean_text("  leading and trailing  ") == "leading and trailing"
        assert clean_text(None) == ""

    def test_extract_list_items(self):
        """Test list item extraction"""
        text = "1. First item\n2. Second item\n3. Third item"
        result = extract_list_items(text)
        assert len(result) == 3
        assert "First item" in result[0]
        assert "Second item" in result[1]

    def test_extract_list_items_with_hyphens(self):
        """Test list item extraction with hyphens"""
        text = "- First item\n- Second item\n- Third item"
        result = extract_list_items(text)
        assert len(result) == 3

    def test_extract_list_items_with_asterisks(self):
        """Test list item extraction with asterisks"""
        text = "* First item\n* Second item\n* Third item"
        result = extract_list_items(text)
        assert len(result) == 3

    def test_extract_list_items_empty(self):
        """Test list item extraction with empty text"""
        assert extract_list_items("") == []
        assert extract_list_items(None) == []

    def test_extract_key_value_pairs_from_text(self):
        """Test key-value pair extraction"""
        text = "Term: Definition\nAnother Term: Another Definition"
        result = extract_key_value_pairs_from_text(text)
        assert len(result) == 2
        assert result[0]["term"] == "Term"
        assert result[0]["definition"] == "Definition"

    def test_extract_key_value_pairs_with_hyphens(self):
        """Test key-value pair extraction with hyphens"""
        text = "Term - Definition\nAnother Term - Another Definition"
        result = extract_key_value_pairs_from_text(text)
        assert len(result) == 2

    def test_extract_key_value_pairs_empty(self):
        """Test key-value pair extraction with empty text"""
        assert extract_key_value_pairs_from_text("") == []
        assert extract_key_value_pairs_from_text(None) == []

    def test_extract_questions_from_text_q_format(self):
        """Test question extraction with Q format"""
        text = "Q1. What is this?\nQ2. How does it work?"
        result = extract_questions_from_text(text)
        assert len(result) == 2
        assert "What is this?" in result[0]
        assert "How does it work?" in result[1]

    def test_extract_questions_from_text_numbered(self):
        """Test question extraction with numbered format"""
        text = "1. What is this?\n2. How does it work?"
        result = extract_questions_from_text(text)
        assert len(result) == 2

    def test_extract_questions_from_text_empty(self):
        """Test question extraction with empty text"""
        assert extract_questions_from_text("") == []
        assert extract_questions_from_text(None) == []

    def test_extract_table_data(self):
        """Test table data extraction"""
        table = {
            "cells": [
                {"row_index": 0, "column_index": 0, "content": "Header 1"},
                {"row_index": 0, "column_index": 1, "content": "Header 2"},
                {"row_index": 1, "column_index": 0, "content": "Data 1"},
                {"row_index": 1, "column_index": 1, "content": "Data 2"}
            ]
        }
        result = extract_table_data(table)
        assert len(result) == 2
        assert result[0] == ["Header 1", "Header 2"]
        assert result[1] == ["Data 1", "Data 2"]

    def test_extract_table_data_no_cells(self):
        """Test table data extraction with no cells"""
        table = {"cells": []}
        result = extract_table_data(table)
        assert result == []

    def test_extract_table_data_invalid_indices(self):
        """Test table data extraction with invalid indices"""
        table = {
            "cells": [
                {"row_index": -1, "column_index": 0, "content": "Invalid"},
                {"row_index": 0, "column_index": 0, "content": "Valid"}
            ]
        }
        result = extract_table_data(table)
        assert len(result) == 1
        assert result[0] == ["Valid"]

    def test_restructure_document_basic(self):
        """Test basic document restructuring"""
        analyze_result = {
            "paragraphs": [
                {
                    "content": "Test content",
                    "role": "text",
                    "boundingRegions": [{"pageNumber": 1}]
                }
            ],
            "tables": []
        }
        
        result = restructure_document_to_desired_format(
            analyze_result, "test.pptx", "sp123"
        )
        
        assert result["document_id"] == "test"
        assert result["file_name"] == "test.pptx"
        assert result["sp_id"] == "sp123"
        assert len(result["content_sections"]) == 1
        assert result["content_sections"][0]["slide_number"] == 1

    def test_restructure_document_no_paragraphs(self):
        """Test document restructuring with no paragraphs"""
        analyze_result = {"paragraphs": []}
        
        result = restructure_document_to_desired_format(
            analyze_result, "test.pptx", "sp123"
        )
        
        assert result["content_sections"] == []

    def test_restructure_document_with_title(self):
        """Test document restructuring with title"""
        analyze_result = {
            "paragraphs": [
                {
                    "content": "Test Title",
                    "role": "title",
                    "boundingRegions": [{"pageNumber": 1}]
                },
                {
                    "content": "Test content",
                    "role": "text",
                    "boundingRegions": [{"pageNumber": 1}]
                }
            ],
            "tables": []
        }
        
        result = restructure_document_to_desired_format(
            analyze_result, "test.pptx", "sp123"
        )
        
        assert result["content_sections"][0]["section_title"] == "Test Title"

    def test_restructure_document_with_tables(self):
        """Test document restructuring with tables"""
        analyze_result = {
            "paragraphs": [
                {
                    "content": "Test content",
                    "role": "text",
                    "boundingRegions": [{"pageNumber": 1}]
                }
            ],
            "tables": [
                {
                    "boundingRegions": [{"pageNumber": 1}],
                    "cells": [
                        {"row_index": 0, "column_index": 0, "content": "Header"},
                        {"row_index": 1, "column_index": 0, "content": "Data"}
                    ]
                }
            ]
        }
        
        result = restructure_document_to_desired_format(
            analyze_result, "test.pptx", "sp123"
        )
        
        assert "tables" in result["content_sections"][0]
        assert len(result["content_sections"][0]["tables"]) == 1

    def test_restructure_document_hpl_skills(self):
        """Test document restructuring with HPL skills"""
        analyze_result = {
            "paragraphs": [
                {
                    "content": "HPL ACPS & VAAS",
                    "role": "title",
                    "boundingRegions": [{"pageNumber": 1}]
                },
                {
                    "content": "Meta-thinking: Students analyze their thinking process",
                    "role": "text",
                    "boundingRegions": [{"pageNumber": 1}]
                }
            ],
            "tables": []
        }
        
        result = restructure_document_to_desired_format(
            analyze_result, "test.pptx", "sp123"
        )
        
        section = result["content_sections"][0]
        assert "hpl_skills" in section

    def test_restructure_document_learning_objectives(self):
        """Test document restructuring with learning objectives"""
        analyze_result = {
            "paragraphs": [
                {
                    "content": "LEARNING OBJECTIVES",
                    "role": "title",
                    "boundingRegions": [{"pageNumber": 1}]
                },
                {
                    "content": "Date: 2024-01-01\nLearning Objective: Test objective\nLesson Outcomes:\nDiscover: Test discover\nDevelop: Test develop\nMaster: Test master",
                    "role": "text",
                    "boundingRegions": [{"pageNumber": 1}]
                }
            ],
            "tables": []
        }
        
        result = restructure_document_to_desired_format(
            analyze_result, "test.pptx", "sp123"
        )
        
        section = result["content_sections"][0]
        assert "date" in section
        assert "learning_objective" in section
        assert "outcomes" in section

    def test_restructure_document_success_criteria(self):
        """Test document restructuring with success criteria"""
        analyze_result = {
            "paragraphs": [
                {
                    "content": "SUCCESS CRITERIA",
                    "role": "title",
                    "boundingRegions": [{"pageNumber": 1}]
                },
                {
                    "content": "1. First criteria\n2. Second criteria",
                    "role": "text",
                    "boundingRegions": [{"pageNumber": 1}]
                }
            ],
            "tables": []
        }
        
        result = restructure_document_to_desired_format(
            analyze_result, "test.pptx", "sp123"
        )
        
        section = result["content_sections"][0]
        assert "criteria" in section
        assert len(section["criteria"]) == 2

    def test_restructure_document_key_vocabulary(self):
        """Test document restructuring with key vocabulary"""
        analyze_result = {
            "paragraphs": [
                {
                    "content": "KEY VOCABULARY",
                    "role": "title",
                    "boundingRegions": [{"pageNumber": 1}]
                },
                {
                    "content": "Term: Definition\nAnother: Another definition",
                    "role": "text",
                    "boundingRegions": [{"pageNumber": 1}]
                }
            ],
            "tables": []
        }
        
        result = restructure_document_to_desired_format(
            analyze_result, "test.pptx", "sp123"
        )
        
        section = result["content_sections"][0]
        assert "vocabulary" in section
        assert len(section["vocabulary"]) == 2

    def test_restructure_document_questions(self):
        """Test document restructuring with questions"""
        analyze_result = {
            "paragraphs": [
                {
                    "content": "GL PRACTICE",
                    "role": "title",
                    "boundingRegions": [{"pageNumber": 1}]
                },
                {
                    "content": "Q1. What is this?\nQ2. How does it work?",
                    "role": "text",
                    "boundingRegions": [{"pageNumber": 1}]
                }
            ],
            "tables": []
        }
        
        result = restructure_document_to_desired_format(
            analyze_result, "test.pptx", "sp123"
        )
        
        section = result["content_sections"][0]
        assert "questions" in section
        assert len(section["questions"]) == 2

    def test_restructure_document_challenge(self):
        """Test document restructuring with challenge"""
        analyze_result = {
            "paragraphs": [
                {
                    "content": "CHALLENGE",
                    "role": "title",
                    "boundingRegions": [{"pageNumber": 1}]
                },
                {
                    "content": "Challenge: Solve this problem\nAnswer: This is the solution",
                    "role": "text",
                    "boundingRegions": [{"pageNumber": 1}]
                }
            ],
            "tables": []
        }
        
        result = restructure_document_to_desired_format(
            analyze_result, "test.pptx", "sp123"
        )
        
        section = result["content_sections"][0]
        assert "challenge" in section
        assert section["challenge"]["prompt"] == "Solve this problem"

    def test_restructure_document_reflection(self):
        """Test document restructuring with reflection"""
        analyze_result = {
            "paragraphs": [
                {
                    "content": "REFLECTION",
                    "role": "title",
                    "boundingRegions": [{"pageNumber": 1}]
                },
                {
                    "content": "Outcomes:\nDiscover: Test discover\nDevelop: Test develop\nMaster: Test master\nReflection notes here",
                    "role": "text",
                    "boundingRegions": [{"pageNumber": 1}]
                }
            ],
            "tables": []
        }
        
        result = restructure_document_to_desired_format(
            analyze_result, "test.pptx", "sp123"
        )
        
        section = result["content_sections"][0]
        assert "outcomes" in section

    def test_restructure_document_error_handling(self):
        """Test document restructuring with malformed data"""
        analyze_result = {
            "paragraphs": [
                {
                    "content": "Test content",
                    "boundingRegions": []  # Missing pageNumber
                }
            ],
            "tables": []
        }
        
        result = restructure_document_to_desired_format(
            analyze_result, "test.pptx", "sp123"
        )
        
        # Should handle gracefully and return empty sections
        assert result["content_sections"] == []

    def test_restructure_document_multiple_pages(self):
        """Test document restructuring with multiple pages"""
        analyze_result = {
            "paragraphs": [
                {
                    "content": "Page 1 content",
                    "role": "text",
                    "boundingRegions": [{"pageNumber": 1}]
                },
                {
                    "content": "Page 2 content",
                    "role": "text",
                    "boundingRegions": [{"pageNumber": 2}]
                }
            ],
            "tables": []
        }
        
        result = restructure_document_to_desired_format(
            analyze_result, "test.pptx", "sp123"
        )
        
        assert len(result["content_sections"]) == 2
        assert result["content_sections"][0]["slide_number"] == 1
        assert result["content_sections"][1]["slide_number"] == 2