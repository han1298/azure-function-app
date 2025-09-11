import pytest
from unittest.mock import patch, MagicMock

from app.sharepoint_sync_logs import (
    log_sync_operation,
    create_sync_log_table,
    get_db_connection
)

class TestSharePointSyncLogs:
    """Test cases for the SharePoint sync logs module"""

    def test_get_db_connection_success(self, mock_env_vars):
        """Test successful database connection"""
        with patch('app.sharepoint_sync_logs.is_postgres_enabled', return_value=True), \
             patch('app.sharepoint_sync_logs.Config', None), \
             patch('app.sharepoint_sync_logs.app_pg_connection', None), \
             patch('app.sharepoint_sync_logs.psycopg2.connect') as mock_connect:
            mock_connection = MagicMock()
            mock_connect.return_value = mock_connection
            
            result = get_db_connection()
            
            assert result == mock_connection
            mock_connect.assert_called_once()

    def test_create_sync_log_table_postgres_disabled(self, mock_env_vars):
        """Test table creation when PostgreSQL is disabled"""
        with patch('os.getenv', return_value=None):
            # Should return early without doing anything
            create_sync_log_table()

    def test_create_sync_log_table_success(self, mock_env_vars):
        """Test successful table creation"""
        with patch('app.sharepoint_sync_logs.is_postgres_enabled', return_value=True), \
             patch('app.sharepoint_sync_logs.get_db_connection') as mock_get_conn:
            
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_connection.closed = False
            mock_get_conn.return_value = mock_connection
            
            create_sync_log_table()
            
            mock_cursor.execute.assert_called_once()
            mock_connection.commit.assert_called_once()
            mock_connection.close.assert_called_once()

    def test_log_sync_operation_postgres_disabled(self, mock_env_vars):
        """Test sync operation logging when PostgreSQL is disabled"""
        with patch('os.getenv', return_value=None):
            # Should return early without doing anything
            log_sync_operation("test-id", True)

    def test_log_sync_operation_success(self, mock_env_vars):
        """Test successful sync operation logging"""
        with patch('app.sharepoint_sync_logs.is_postgres_enabled', return_value=True), \
             patch('app.sharepoint_sync_logs.create_sync_log_table', return_value=True), \
             patch('app.sharepoint_sync_logs.get_db_connection') as mock_get_conn:
            
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_connection.closed = False
            mock_get_conn.return_value = mock_connection
            
            log_sync_operation("test-id", True, 200, "Success")
            
            mock_cursor.execute.assert_called_once()
            mock_connection.commit.assert_called_once()
            mock_connection.close.assert_called_once()

    def test_log_sync_operation_with_minimal_params(self, mock_env_vars):
        """Test sync operation logging with minimal parameters"""
        with patch('app.sharepoint_sync_logs.is_postgres_enabled', return_value=True), \
             patch('app.sharepoint_sync_logs.create_sync_log_table', return_value=True), \
             patch('app.sharepoint_sync_logs.get_db_connection') as mock_get_conn:
            
            mock_connection = MagicMock()
            mock_cursor = MagicMock()
            mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
            mock_connection.closed = False
            mock_get_conn.return_value = mock_connection
            
            log_sync_operation("test-id", False)
            
            mock_cursor.execute.assert_called_once()
            mock_connection.commit.assert_called_once()
            mock_connection.close.assert_called_once()