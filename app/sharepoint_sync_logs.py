import logging
import os
from datetime import datetime, timezone
from typing import Optional
from app.config import Config
from app.postgres_db import get_pg_connection

logger = logging.getLogger(__name__)

def get_db_connection():
    """Create and return a database connection using the centralized config"""
    try:
        if not Config.POSTGRES_ENABLED:
            logger.warning("PostgreSQL is disabled via configuration. Cannot create connection.")
            return None
            
        return get_pg_connection()
    except Exception as e:
        logger.error(f"Failed to create database connection: {e}")
        return None

def create_sync_log_table():
    """Create the SharePoint_sync_logs table if it doesn't exist"""
    connection = None
    try:
        connection = get_db_connection()
        if not connection:
            logger.error("Cannot create sync log table - no database connection")
            return False
            
        with connection.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sharepoint_sync_logs (
                    id SERIAL PRIMARY KEY,
                    file_id VARCHAR(255) NOT NULL,
                    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
                    success BOOLEAN NOT NULL,
                    status_code INTEGER,
                    log_message TEXT
                )
            """)
        connection.commit()
        logger.info("Successfully created sharepoint_sync_logs table")
        return True
    except Exception as e:
        logger.error(f"Could not create sync logs table: {e}")
        if connection:
            connection.rollback()
        return False
    finally:
        if connection and not connection.closed:
            connection.close()

def log_sync_operation(
    file_id: str,
    success: bool,
    status_code: Optional[int] = None,
    log_message: Optional[str] = None
):
    """Log a sync operation to the database"""
    connection = None
    try:
        connection = get_db_connection()
        if not connection:
            logger.error("Cannot log sync operation - no database connection")
            return
            
        with connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO sharepoint_sync_logs 
                (file_id, created_at, success, status_code, log_message)
                VALUES (%s, %s, %s, %s, %s)
            """, (
                file_id,
                datetime.now(timezone.utc),
                success,
                status_code,
                log_message
            ))
        connection.commit()
        logger.info(f"Successfully logged sync operation for file ID: {file_id}")
    except Exception as e:
        logger.error(f"Failed to log sync operation for file ID {file_id}: {e}")
        if connection:
            connection.rollback()
    finally:
        if connection and not connection.closed:
            connection.close()

# Ensure table exists when module is imported
try:
    if Config.POSTGRES_ENABLED:
        create_sync_log_table()
    else:
        logger.info("PostgreSQL is disabled. Skipping sync log table creation.")
except Exception as e:
    logger.error(f"Warning: Could not create sync logs table: {e}")