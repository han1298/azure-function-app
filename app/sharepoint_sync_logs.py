import os
import psycopg2
from datetime import datetime
from typing import Optional

# PostgreSQL Database configuration
PG_HOST = os.getenv("PG_HOST")
PG_DB_NAME = os.getenv("PG_DB_NAME")
PG_USER = os.getenv("PG_USER")
PG_PASSWORD = os.getenv("PG_PASSWORD")

def get_db_connection():
    """Create and return a database connection"""
    return psycopg2.connect(
        host=PG_HOST,
        database=PG_DB_NAME,
        user=PG_USER,
        password=PG_PASSWORD
    )

def create_sync_log_table():
    """Create the SharePoint_sync_logs table if it doesn't exist"""
    connection = get_db_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS SharePoint_sync_logs (
                    id SERIAL PRIMARY KEY,
                    file_id VARCHAR(255) NOT NULL,
                    created_at TIMESTAMP NOT NULL,
                    success BOOLEAN NOT NULL,
                    status_code INTEGER,
                    log_message TEXT
                )
            """)
        connection.commit()
    finally:
        connection.close()

def log_sync_operation(
    file_id: str,
    success: bool,
    status_code: Optional[int] = None,
    log_message: Optional[str] = None
):
    """Log a sync operation to the database"""
    connection = get_db_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO SharePoint_sync_logs 
                (file_id, created_at, success, status_code, log_message)
                VALUES (%s, %s, %s, %s, %s)
            """, (
                file_id,
                datetime.now(datetime.timezone.utc),
                success,
                status_code,
                log_message
            ))
        connection.commit()
    finally:
        connection.close()

# Ensure table exists when module is imported
try:
    create_sync_log_table()
except Exception as e:
    print(f"Warning: Could not create sync logs table: {e}")
