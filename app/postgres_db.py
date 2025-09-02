import psycopg2
from psycopg2 import extras
import logging
import json
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone
from tenacity import retry, wait_exponential, stop_after_attempt, retry_if_exception_type
from app.config import Config

logger = logging.getLogger(__name__)


_pg_conn = None

def get_pg_connection():
    """Establishes and returns a PostgreSQL connection."""
    global _pg_conn
    if not Config.POSTGRES_ENABLED:
        logger.info("PostgreSQL is disabled via configuration. Skipping connection.")
        return None

    if _pg_conn is None or _pg_conn.closed:
        if not Config.POSTGRES_CONNECTION_STRING:
            logger.error("POSTGRES_CONNECTION_STRING is not configured.")
            raise ValueError("PostgreSQL connection string is missing.")
        try:
            _pg_conn = psycopg2.connect(Config.POSTGRES_CONNECTION_STRING)
            _pg_conn.autocommit = True 
            logger.info("Successfully connected to PostgreSQL.")
        except Exception as e:
            logger.error(f"Failed to connect to PostgreSQL: {e}", exc_info=True)
            _pg_conn = None 
            raise
    return _pg_conn

@retry(stop=stop_after_attempt(5), wait=wait_exponential(multiplier=1, min=2, max=10),
       retry=retry_if_exception_type(psycopg2.OperationalError),
       before_sleep=lambda retry_state: logger.warning(f"Retrying PG operation: {retry_state.outcome.exception()}"))
def execute_sql(sql: str, params: Optional[tuple] = None, fetch_one: bool = False) -> List[Dict[str, Any]]:
    """Executes a SQL query and returns the results."""
    conn = None
    try:
        conn = get_pg_connection()
        if not conn:
            return []
        
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
            cur.execute(sql, params)
            if fetch_one:
                row = cur.fetchone()
                return [dict(row)] if row else []
            else:
                rows = cur.fetchall()
                return [dict(row) for row in rows]
    except Exception as e:
        logger.error(f"Failed to execute SQL query: {e}", exc_info=True)
        raise
    finally:
        if conn and not conn.closed:
            conn.close()

def create_tables():
    """Creates all necessary tables in PostgreSQL if they don't exist."""
    conn = None
    try:
        conn = get_pg_connection()
        if not conn:
            return False
        
        with conn.cursor() as cur:
            # Table to store document metadata
            create_documents_table_sql = f"""
                CREATE TABLE IF NOT EXISTS {Config.POSTGRES_DOCUMENTS_TABLE} (
                    sp_id VARCHAR(255) PRIMARY KEY,
                    file_name TEXT,
                    last_modified TIMESTAMP WITH TIME ZONE,
                    ingestion_date TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
                    document_vector JSONB,
                    vector_embedding_model TEXT
                );
            """
            cur.execute(create_documents_table_sql)

            # Table to store document sections (chunks) with vectors
            create_sections_table_sql = f"""
                CREATE TABLE IF NOT EXISTS {Config.POSTGRES_SECTIONS_TABLE} (
                    id TEXT PRIMARY KEY,
                    document_sp_id VARCHAR(255) REFERENCES {Config.POSTGRES_DOCUMENTS_TABLE} (sp_id) ON DELETE CASCADE,
                    title TEXT,
                    content TEXT,
                    page_number INT,
                    chunk_id INT,
                    vector_embedding_model TEXT,
                    vector_embedding_dimension INT,
                    content_vector vector
                );
            """
            cur.execute(create_sections_table_sql)

            # Table to log sync runs
            create_sync_logs_table_sql = """
                CREATE TABLE IF NOT EXISTS sync_logs (
                    id SERIAL PRIMARY KEY,
                    run_timestamp TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
                    summary JSONB
                );
            """
            cur.execute(create_sync_logs_table_sql)

            conn.commit()
            logger.info("Successfully created all necessary PostgreSQL tables.")
            return True
    except Exception as e:
        logger.error(f"Could not create PostgreSQL tables: {e}", exc_info=True)
        if conn:
            conn.rollback()
        return False
        
def log_sync_summary(summary: Dict[str, Any]):
    """Logs the delta sync summary to the sync_logs table."""
    conn = None
    try:
        conn = get_pg_connection()
        if not conn:
            return
            
        insert_sql = "INSERT INTO sync_logs (summary) VALUES (%s);"
        with conn.cursor() as cur:
            cur.execute(insert_sql, (json.dumps(summary),))
            conn.commit()
            logger.info("Successfully logged sync summary to PostgreSQL.")
    except Exception as e:
        logger.error(f"Failed to log sync summary to PostgreSQL: {e}", exc_info=True)
        if conn:
            conn.rollback()

def delete_document_from_postgres(sp_id: str) -> bool:
    """Deletes a document and its sections from PostgreSQL."""
    conn = None
    try:
        conn = get_pg_connection()
        if not conn:
            return False
        
        with conn.cursor() as cur:
            # Delete sections first to satisfy foreign key constraints
            delete_sections_sql = f"DELETE FROM {Config.POSTGRES_SECTIONS_TABLE} WHERE document_sp_id = %s;"
            cur.execute(delete_sections_sql, (sp_id,))
            
            # Now delete the document itself
            delete_doc_sql = f"DELETE FROM {Config.POSTGRES_DOCUMENTS_TABLE} WHERE sp_id = %s;"
            cur.execute(delete_doc_sql, (sp_id,))
            
            logger.info(f"Successfully deleted document {sp_id} and its sections from PostgreSQL.")
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"Failed to delete document {sp_id} from PostgreSQL: {e}", exc_info=True)
        if conn:
            conn.rollback()
        raise

def get_document_section_count_from_postgres(sp_id: str) -> int:
    """Retrieves the count of sections for a given document from PostgreSQL."""
    try:
        query = f"SELECT COUNT(*) FROM {Config.POSTGRES_SECTIONS_TABLE} WHERE document_sp_id = %s;"
        result = execute_sql(query, (sp_id,), fetch_one=True)
        return result[0]['count'] if result and result[0] and 'count' in result[0] else 0
    except Exception as e:
        logger.error(f"Failed to get section count for document {sp_id} from PostgreSQL: {e}", exc_info=True)
        return 0

def close_pg_connection():
    """Closes the global PostgreSQL connection."""
    global _pg_conn
    if _pg_conn and not _pg_conn.closed:
        _pg_conn.close()
        logger.info("PostgreSQL connection closed.")
    _pg_conn = None