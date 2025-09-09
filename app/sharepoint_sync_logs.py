import os
import logging
import psycopg2
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

try:
    from app.config import Config
    from app.postgres_db import get_pg_connection as app_pg_connection
except ImportError:
    Config = None
    app_pg_connection = None

# PostgreSQL Database configuration (env var fallback)
PG_HOST = os.getenv("PG_HOST")
PG_DB_NAME = os.getenv("PG_DB_NAME")
PG_USER = os.getenv("PG_USER")
PG_PASSWORD = os.getenv("PG_PASSWORD")


def is_postgres_enabled():
    """Check if PostgreSQL is enabled"""
    try:
        if Config and hasattr(Config, "POSTGRES_ENABLED"):
            return Config.POSTGRES_ENABLED
        # Fallback to environment variable if Config is not available
        return os.getenv("POSTGRES_ENABLED", "false").lower() == "true"
    except:
        return False


def get_db_connection():
    """Create and return a database connection"""
    if not is_postgres_enabled():
        logger.debug("PostgreSQL is disabled, skipping database connection")
        return None
        
    try:
        if Config and app_pg_connection:
            return app_pg_connection()
        return psycopg2.connect(
            host=PG_HOST,
            database=PG_DB_NAME,
            user=PG_USER,
            password=PG_PASSWORD,
        )
    except Exception as e:
        logger.error(f"Failed to create database connection: {e}")
        return None


def create_sync_log_table():
    """Create the sharepoint_sync_logs table if it doesn't exist"""
    if not is_postgres_enabled():
        logger.debug("PostgreSQL is disabled, skipping table creation")
        return False

    connection = get_db_connection()
    if not connection:
        logger.error("Cannot create sync log table - no database connection")
        return False

    try:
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
        return True
    except Exception as e:
        logger.error(f"Could not create sync logs table: {e}")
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
    if not is_postgres_enabled():
        # Just log to console if PostgreSQL is disabled
        log_level = logging.INFO if success else logging.ERROR
        logger.log(log_level, f"Sync Operation - ID: {file_id}, Success: {success}, Status: {status_code}, Message: {log_message}")
        return

    if not create_sync_log_table():
        logger.error("Skipping sync log operation - failed to ensure table exists")
        return

    connection = get_db_connection()
    if not connection:
        logger.error("Cannot log sync operation - no database connection")
        return

    try:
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
    except Exception as e:
        logger.error(f"Failed to log sync operation for file ID {file_id}: {e}")
        connection.rollback()
    finally:
        if connection and not connection.closed:
            connection.close()

# Ensure table exists when module is imported only if PostgreSQL is enabled
try:
    if is_postgres_enabled():
        create_sync_log_table()
    else:
        logger.info("PostgreSQL is disabled. Skipping sync log table creation.")
except Exception as e:
    logger.error(f"Warning: Could not create sync logs table: {e}")