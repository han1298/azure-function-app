import pytest
from unittest.mock import patch, MagicMock

from app.postgres_db import (
    get_pg_connection,
    create_tables,
    insert_sections,
    delete_document_from_postgres,
    get_document_section_count_from_postgres
)

class TestPostgresDB:
    """Test cases for the postgres_db module"""

    def test_get_pg_connection_success(self, mock_env_vars):
        """Test successful database connection"""
        with patch('app.postgres_db.psycopg2.connect') as mock_connect, \
             patch('app.postgres_db.Config') as mock_config:
            
            mock_config.POSTGRES_ENABLED = True
            mock_config.POSTGRES_CONNECTION_STRING = "test-connection"
            mock_connection = MagicMock()
            mock_connect.return_value = mock_connection
            
            result = get_pg_connection()
            
            assert result == mock_connection

    def test_get_pg_connection_disabled(self, mock_env_vars):
        """Test database connection when PostgreSQL is disabled"""
        with patch('app.postgres_db.Config') as mock_config:
            mock_config.POSTGRES_ENABLED = False
            
            result = get_pg_connection()
            
            assert result is None

    def test_create_tables_success(self, mock_env_vars):
        """Test successful table creation"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn, \
             patch('app.postgres_db.enable_pgvector_extension'), \
             patch('app.postgres_db.Config') as mock_config:
            
            mock_config.POSTGRES_DOCUMENTS_TABLE = "test_documents"
            mock_config.POSTGRES_SECTIONS_TABLE = "test_sections"
            
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            create_tables()
            
            assert mock_cursor.execute.call_count >= 2  # CREATE TABLE statements

    def test_insert_sections_success(self, mock_env_vars):
        """Test successful sections insertion"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn:
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            sections = [
                {
                    "id": "section-id",
                    "sp_id": "doc-id",
                    "content": "Section content"
                }
            ]
            
            insert_sections(sections)
            
            mock_cursor.execute.assert_called()
            mock_connection.commit.assert_called_once()

    def test_delete_document_from_postgres_success(self, mock_env_vars):
        """Test successful document deletion"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn:
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            result = delete_document_from_postgres("test-id")
            
            assert result is True
            assert mock_cursor.execute.call_count == 2  # DELETE sections + DELETE document

    def test_get_document_section_count_success(self, mock_env_vars):
        """Test successful section count retrieval"""
        with patch('app.postgres_db.execute_sql', return_value=[{"count": 5}]):
            result = get_document_section_count_from_postgres("test-id")
            
            assert result == 5

    def test_get_document_section_count_not_found(self, mock_env_vars):
        """Test section count retrieval when document not found"""
        with patch('app.postgres_db.execute_sql', return_value=None):
            result = get_document_section_count_from_postgres("nonexistent-id")
            
            assert result == 0



    def test_insert_sections_large_batch(self, mock_env_vars):
        """Test inserting large batch of sections"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn:
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            sections = [{"id": f"section_{i}", "content": f"content {i}", "sp_id": "doc1"} for i in range(100)]
            
            insert_sections(sections)
            mock_cursor.execute.assert_called()

    def test_create_tables_with_indexes(self, mock_env_vars):
        """Test table creation with indexes"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn, \
             patch('app.postgres_db.enable_pgvector_extension'), \
             patch('app.postgres_db.Config') as mock_config:
            
            mock_config.POSTGRES_DOCUMENTS_TABLE = "test_documents"
            mock_config.POSTGRES_SECTIONS_TABLE = "test_sections"
            
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            create_tables()
            # Should execute multiple SQL statements
            assert mock_cursor.execute.call_count >= 2

    def test_connection_with_different_configs(self, mock_env_vars):
        """Test connection with different configurations"""
        configs = [
            {"POSTGRES_ENABLED": True, "POSTGRES_CONNECTION_STRING": "config1"},
            {"POSTGRES_ENABLED": True, "POSTGRES_CONNECTION_STRING": "config2"},
        ]
        
        for config in configs:
            with patch('app.postgres_db.Config') as mock_config, \
                 patch('app.postgres_db.psycopg2.connect') as mock_connect:
                
                mock_config.POSTGRES_ENABLED = config["POSTGRES_ENABLED"]
                mock_config.POSTGRES_CONNECTION_STRING = config["POSTGRES_CONNECTION_STRING"]
                mock_connection = MagicMock()
                mock_connect.return_value = mock_connection
                
                result = get_pg_connection()
                assert result == mock_connection

    def test_insert_sections_empty_list(self, mock_env_vars):
        """Test inserting empty sections list"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn:
            mock_connection = MagicMock()
            mock_get_conn.return_value = mock_connection
            
            insert_sections([])
            # Should handle empty list gracefully

    def test_delete_document_no_connection(self, mock_env_vars):
        """Test document deletion with no connection"""
        with patch('app.postgres_db.get_pg_connection', return_value=None):
            result = delete_document_from_postgres("doc1")
            assert result is False