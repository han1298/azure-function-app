import pytest
from unittest.mock import patch, MagicMock
import psycopg2
from psycopg2 import extras

from app.postgres_db import (
    get_pg_connection,
    create_tables,
    insert_sections,
    delete_document_from_postgres,
    get_document_section_count_from_postgres,
    execute_sql,
    enable_pgvector_extension,
    close_pg_connection
)

class TestPostgresDB:
    """Test cases for the postgres_db module"""

    def test_get_pg_connection_success(self, mock_env_vars):
        """Test successful database connection"""
        with patch('app.postgres_db.psycopg2.connect') as mock_connect, \
             patch('app.postgres_db.Config') as mock_config, \
             patch('app.postgres_db._pg_conn', None):
            
            mock_config.POSTGRES_ENABLED = True
            mock_config.POSTGRES_CONNECTION_STRING = "test-connection"
            mock_connection = MagicMock()
            mock_connection.closed = 0  # 0 means open connection
            mock_connect.return_value = mock_connection
            
            result = get_pg_connection()
            
            assert result == mock_connection
            mock_connection.__setattr__("autocommit", True)

    def test_get_pg_connection_disabled(self, mock_env_vars):
        """Test database connection when PostgreSQL is disabled"""
        with patch('app.postgres_db.Config') as mock_config:
            mock_config.POSTGRES_ENABLED = False
            
            result = get_pg_connection()
            
            assert result is None

    def test_get_pg_connection_missing_connection_string(self, mock_env_vars):
        """Test database connection with missing connection string"""
        with patch('app.postgres_db.Config') as mock_config, \
             patch('app.postgres_db._pg_conn', None):
            
            mock_config.POSTGRES_ENABLED = True
            mock_config.POSTGRES_CONNECTION_STRING = None
            
            with pytest.raises(ValueError, match="PostgreSQL connection string is missing"):
                get_pg_connection()

    def test_get_pg_connection_connection_error(self, mock_env_vars):
        """Test database connection error"""
        with patch('app.postgres_db.psycopg2.connect') as mock_connect, \
             patch('app.postgres_db.Config') as mock_config, \
             patch('app.postgres_db._pg_conn', None):
            
            mock_config.POSTGRES_ENABLED = True
            mock_config.POSTGRES_CONNECTION_STRING = "test-connection"
            mock_connect.side_effect = psycopg2.OperationalError("Connection failed")
            
            with pytest.raises(psycopg2.OperationalError):
                get_pg_connection()

    def test_get_pg_connection_reuse_existing(self, mock_env_vars):
        """Test reusing existing connection"""
        mock_connection = MagicMock()
        mock_connection.closed = 0  # 0 means open connection
        
        with patch('app.postgres_db._pg_conn', mock_connection), \
             patch('app.postgres_db.Config') as mock_config:
            
            mock_config.POSTGRES_ENABLED = True
            
            result = get_pg_connection()
            
            assert result == mock_connection

    def test_execute_sql_fetch_all(self, mock_env_vars):
        """Test execute_sql with fetch_all"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn:
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_row1 = {'id': 1, 'name': 'test1'}
            mock_row2 = {'id': 2, 'name': 'test2'}
            mock_cursor.fetchall.return_value = [mock_row1, mock_row2]
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            result = execute_sql("SELECT * FROM test", fetch_all=True)
            
            assert len(result) == 2
            assert result[0] == mock_row1
            assert result[1] == mock_row2

    def test_execute_sql_fetch_one(self, mock_env_vars):
        """Test execute_sql with fetch_one"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn:
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_row = {'id': 1, 'name': 'test'}
            mock_cursor.fetchone.return_value = mock_row
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            result = execute_sql("SELECT * FROM test WHERE id=1", fetch_one=True)
            
            assert len(result) == 1
            assert result[0] == mock_row

    def test_execute_sql_fetch_one_no_result(self, mock_env_vars):
        """Test execute_sql with fetch_one returning no result"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn:
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_cursor.fetchone.return_value = None
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            result = execute_sql("SELECT * FROM test WHERE id=999", fetch_one=True)
            
            assert result is None

    def test_execute_sql_no_connection(self, mock_env_vars):
        """Test execute_sql with no database connection"""
        with patch('app.postgres_db.get_pg_connection', return_value=None):
            result = execute_sql("SELECT * FROM test", fetch_all=True)
            assert result is None

    def test_execute_sql_with_params(self, mock_env_vars):
        """Test execute_sql with parameters"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn:
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            execute_sql("SELECT * FROM test WHERE id = %s", params=("123",))
            
            mock_cursor.execute.assert_called_once_with("SELECT * FROM test WHERE id = %s", ("123",))

    def test_execute_sql_exception_handling(self, mock_env_vars):
        """Test execute_sql exception handling"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn:
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_cursor.execute.side_effect = psycopg2.Error("SQL Error")
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            with pytest.raises(psycopg2.Error):
                execute_sql("INVALID SQL")
            
            mock_connection.rollback.assert_called_once()

    def test_enable_pgvector_extension_success(self, mock_env_vars):
        """Test successful pgvector extension enabling"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn:
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            enable_pgvector_extension()
            
            mock_cursor.execute.assert_called_once_with("CREATE EXTENSION IF NOT EXISTS vector;")
            mock_connection.commit.assert_called_once()

    def test_enable_pgvector_extension_no_connection(self, mock_env_vars):
        """Test pgvector extension enabling with no connection"""
        with patch('app.postgres_db.get_pg_connection', return_value=None):
            enable_pgvector_extension()
            # Should handle gracefully without raising exception

    def test_enable_pgvector_extension_insufficient_privilege(self, mock_env_vars):
        """Test pgvector extension enabling with insufficient privileges"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn:
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_cursor.execute.side_effect = psycopg2.errors.InsufficientPrivilege("Access denied")
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            enable_pgvector_extension()
            
            mock_connection.rollback.assert_called_once()

    def test_enable_pgvector_extension_general_error(self, mock_env_vars):
        """Test pgvector extension enabling with general error"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn:
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_cursor.execute.side_effect = Exception("General error")
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            enable_pgvector_extension()
            
            mock_connection.rollback.assert_called_once()

    def test_create_tables_success(self, mock_env_vars):
        """Test successful table creation"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn, \
             patch('app.postgres_db.enable_pgvector_extension'), \
             patch('app.postgres_db.Config') as mock_config:
            
            mock_config.POSTGRES_DOCUMENTS_TABLE = "test_documents"
            mock_config.POSTGRES_SECTIONS_TABLE = "test_sections"
            mock_config.POSTGRES_VECTOR_INDEX_NAME = "test_vector_idx"
            
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            create_tables()
            
            assert mock_cursor.execute.call_count == 3  # documents, sections, index
            mock_connection.commit.assert_called_once()

    def test_create_tables_no_connection(self, mock_env_vars):
        """Test table creation with no connection"""
        with patch('app.postgres_db.get_pg_connection', return_value=None), \
             patch('app.postgres_db.enable_pgvector_extension'):
            
            create_tables()
            # Should handle gracefully without raising exception

    def test_create_tables_exception(self, mock_env_vars):
        """Test table creation with exception"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn, \
             patch('app.postgres_db.enable_pgvector_extension'):
            
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_cursor.execute.side_effect = Exception("Table creation failed")
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            with pytest.raises(Exception):
                create_tables()
            
            mock_connection.rollback.assert_called()

    def test_insert_sections_success(self, mock_env_vars):
        """Test successful sections insertion"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn, \
             patch('app.postgres_db.Config') as mock_config:
            
            mock_config.POSTGRES_SECTIONS_TABLE = "test_sections"
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            sections = [
                {
                    "id": "section-id",
                    "sp_id": "doc-id",
                    "content": "Section content",
                    "content_vector": "[1, 2, 3]",
                    "document_id": "doc1",
                    "slide_number": 1,
                    "section_title": "Title",
                    "tables": "table data",
                    "last_modified": "2023-01-01"
                }
            ]
            
            insert_sections(sections)
            
            mock_cursor.execute.assert_called()
            mock_connection.commit.assert_called_once()

    def test_insert_sections_no_connection(self, mock_env_vars):
        """Test sections insertion with no connection"""
        with patch('app.postgres_db.get_pg_connection', return_value=None):
            sections = [{"id": "test", "content": "test"}]
            insert_sections(sections)
            # Should handle gracefully without raising exception

    def test_insert_sections_exception(self, mock_env_vars):
        """Test sections insertion with exception"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn:
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_cursor.execute.side_effect = Exception("Insert failed")
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            sections = [{"id": "test", "content": "test"}]
            
            with pytest.raises(Exception):
                insert_sections(sections)
            
            mock_connection.rollback.assert_called()

    def test_delete_document_from_postgres_success(self, mock_env_vars):
        """Test successful document deletion"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn, \
             patch('app.postgres_db.Config') as mock_config:
            
            mock_config.POSTGRES_SECTIONS_TABLE = "test_sections"
            mock_config.POSTGRES_DOCUMENTS_TABLE = "test_documents"
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            result = delete_document_from_postgres("test-id")
            
            assert result is True
            assert mock_cursor.execute.call_count == 2  # DELETE sections + DELETE document
            mock_connection.commit.assert_called_once()

    def test_delete_document_from_postgres_no_connection(self, mock_env_vars):
        """Test document deletion with no connection"""
        with patch('app.postgres_db.get_pg_connection', return_value=None):
            result = delete_document_from_postgres("test-id")
            assert result is False

    def test_delete_document_from_postgres_exception(self, mock_env_vars):
        """Test document deletion with exception"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn:
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_cursor.execute.side_effect = Exception("Delete failed")
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            with pytest.raises(Exception):
                delete_document_from_postgres("test-id")
            
            mock_connection.rollback.assert_called()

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

    def test_get_document_section_count_empty_result(self, mock_env_vars):
        """Test section count retrieval with empty result"""
        with patch('app.postgres_db.execute_sql', return_value=[]):
            result = get_document_section_count_from_postgres("test-id")
            
            assert result == 0

    def test_get_document_section_count_exception(self, mock_env_vars):
        """Test section count retrieval with exception"""
        with patch('app.postgres_db.execute_sql', side_effect=Exception("Query failed")):
            result = get_document_section_count_from_postgres("test-id")
            
            assert result == 0

    def test_close_pg_connection_success(self, mock_env_vars):
        """Test successful connection closing"""
        mock_connection = MagicMock()
        mock_connection.closed = 0  # 0 means open connection
        
        with patch('app.postgres_db._pg_conn', mock_connection):
            close_pg_connection()
            
            mock_connection.close.assert_called_once()

    def test_close_pg_connection_already_closed(self, mock_env_vars):
        """Test closing already closed connection"""
        mock_connection = MagicMock()
        mock_connection.closed = 1  # 1 means closed connection
        
        with patch('app.postgres_db._pg_conn', mock_connection):
            close_pg_connection()
            
            mock_connection.close.assert_not_called()

    def test_close_pg_connection_no_connection(self, mock_env_vars):
        """Test closing when no connection exists"""
        with patch('app.postgres_db._pg_conn', None):
            close_pg_connection()
            # Should handle gracefully without raising exception

    def test_close_pg_connection_exception(self, mock_env_vars):
        """Test connection closing with exception"""
        mock_connection = MagicMock()
        mock_connection.closed = 0
        mock_connection.close.side_effect = Exception("Close failed")
        
        with patch('app.postgres_db._pg_conn', mock_connection):
            close_pg_connection()
            # Should handle exception gracefully

    def test_insert_sections_large_batch(self, mock_env_vars):
        """Test inserting large batch of sections"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn, \
             patch('app.postgres_db.Config') as mock_config:
            
            mock_config.POSTGRES_SECTIONS_TABLE = "test_sections"
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            sections = [{"id": f"section_{i}", "content": f"content {i}", "sp_id": "doc1"} for i in range(100)]
            
            insert_sections(sections)
            assert mock_cursor.execute.call_count == 100  # One call per section

    def test_create_tables_with_indexes(self, mock_env_vars):
        """Test table creation with indexes"""
        with patch('app.postgres_db.get_pg_connection') as mock_get_conn, \
             patch('app.postgres_db.enable_pgvector_extension'), \
             patch('app.postgres_db.Config') as mock_config:
            
            mock_config.POSTGRES_DOCUMENTS_TABLE = "test_documents"
            mock_config.POSTGRES_SECTIONS_TABLE = "test_sections"
            mock_config.POSTGRES_VECTOR_INDEX_NAME = "test_vector_idx"
            
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_get_conn.return_value = mock_connection
            
            create_tables()
            # Should execute multiple SQL statements (documents, sections, index)
            assert mock_cursor.execute.call_count == 3

    def test_connection_with_different_configs(self, mock_env_vars):
        """Test connection with different configurations"""
        configs = [
            {"POSTGRES_ENABLED": True, "POSTGRES_CONNECTION_STRING": "config1"},
            {"POSTGRES_ENABLED": True, "POSTGRES_CONNECTION_STRING": "config2"},
        ]
        
        for config in configs:
            with patch('app.postgres_db.Config') as mock_config, \
                 patch('app.postgres_db.psycopg2.connect') as mock_connect, \
                 patch('app.postgres_db._pg_conn', None):
                
                mock_config.POSTGRES_ENABLED = config["POSTGRES_ENABLED"]
                mock_config.POSTGRES_CONNECTION_STRING = config["POSTGRES_CONNECTION_STRING"]
                mock_connection = MagicMock()
                mock_connection.closed = 0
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
            mock_connection.commit.assert_called_once()