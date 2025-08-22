import psycopg2
from psycopg2 import extras
import logging
import json
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone
from tenacity import retry, wait_exponential, stop_after_attempt, retry_if_exception_type
from app.config import Config

logger = logging.getLogger(__name__)

# Global connection object (to be managed carefully in Azure Functions for pooling)
_pg_conn = None

def get_pg_connection():
    """Establishes and returns a PostgreSQL connection."""
    global _pg_conn
    if _pg_conn is None or _pg_conn.closed:
        if not Config.POSTGRES_CONNECTION_STRING:
            logger.error("POSTGRES_CONNECTION_STRING is not configured.")
            raise ValueError("PostgreSQL connection string is missing.")
        try:
            _pg_conn = psycopg2.connect(Config.POSTGRES_CONNECTION_STRING)
            _pg_conn.autocommit = True # Important for Azure Functions where connections might be short-lived
            logger.info("Successfully connected to PostgreSQL.")
        except Exception as e:
            logger.error(f"Failed to connect to PostgreSQL: {e}", exc_info=True)
            _pg_conn = None # Ensure it's None on failure
            raise
    return _pg_conn

@retry(stop=stop_after_attempt(5), wait=wait_exponential(multiplier=1, min=2, max=10),
       retry=retry_if_exception_type(psycopg2.OperationalError),
       before_sleep=lambda retry_state: logger.warning(f"Retrying PG operation: {retry_state.outcome.exception()}"))
def execute_sql(sql_query: str, params: Optional[tuple] = None, fetch_one: bool = False, fetch_all: bool = False) -> Optional[List[Dict[str, Any]]]:
    """
    Executes a SQL query with optional parameters and fetches results.
    Includes retry logic for operational errors.
    """
    conn = None
    try:
        conn = get_pg_connection() # Get connection from global pool/singleton
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
            cur.execute(sql_query, params)
            if fetch_one:
                row = cur.fetchone()
                return [dict(row)] if row else []
            elif fetch_all:
                rows = cur.fetchall()
                return [dict(row) for row in rows] if rows else []
            return None # For INSERT/UPDATE/DELETE
    except psycopg2.OperationalError as e:
        logger.error(f"PostgreSQL operational error, connection might be lost: {e}", exc_info=True)
        global _pg_conn # Invalidate global connection on operational error
        if _pg_conn:
            _pg_conn.close() # Close the problematic connection
        _pg_conn = None # Reset to force reconnection
        raise # Re-raise to trigger tenacity retry
    except Exception as e:
        logger.error(f"Error executing SQL query: {sql_query} with params {params}: {e}", exc_info=True)
        if conn and not conn.autocommit: # Only rollback if not in autocommit mode
            conn.rollback() 
        raise

def create_tables():
    """Creates documents and document_sections tables if they don't exist."""
    docs_table_sql = f"""
    CREATE TABLE IF NOT EXISTS {Config.POSTGRES_DOCUMENTS_TABLE} (
        sp_id TEXT PRIMARY KEY,
        file_name TEXT NOT NULL,
        last_modified TIMESTAMP WITH TIME ZONE
    );
    """
    sections_table_sql = f"""
    CREATE TABLE IF NOT EXISTS {Config.POSTGRES_SECTIONS_TABLE} (
        id TEXT PRIMARY KEY,
        document_sp_id TEXT NOT NULL REFERENCES {Config.POSTGRES_DOCUMENTS_TABLE}(sp_id) ON DELETE CASCADE,
        slide_number INTEGER,
        section_title TEXT,
        content TEXT,
        content_vector TEXT, -- Stored as text (JSON string of floats)
        tables JSONB,
        hpl_skills JSONB,
        cultural_link TEXT,
        sanaat_values TEXT, -- New field, assuming text or adjust type if needed
        meaningful_connections TEXT,
        date TEXT,
        learning_objective TEXT,
        outcomes JSONB,
        criteria JSONB,
        vocabulary JSONB,
        questions JSONB,
        challenge JSONB,
        answers JSONB,
        summary TEXT,
        reflection_notes TEXT,
        last_modified_section TIMESTAMP WITH TIME ZONE
    );
    """
    try:
        execute_sql(docs_table_sql)
        execute_sql(sections_table_sql)
        logger.info("PostgreSQL tables checked/created successfully.")
    except Exception as e:
        logger.error(f"Failed to create PostgreSQL tables: {e}", exc_info=True)
        raise

def save_restructured_document_to_postgres(doc_data: Dict[str, Any]) -> bool:
    """
    Saves a restructured document (and its sections) to PostgreSQL.
    Performs UPSERT (UPDATE or INSERT) for both documents and sections.
    """
    sp_id = doc_data.get("sp_id")
    file_name = doc_data.get("file_name")
    content_sections = doc_data.get("content_sections", [])

    if not sp_id or not file_name:
        logger.error(f"Document missing essential fields (sp_id or file_name) for PostgreSQL save. Data: {doc_data}")
        return False

    conn = None
    try:
        conn = get_pg_connection()
        with conn.cursor() as cur: 
            # 1. UPSERT into documents table
            doc_upsert_sql = f"""
            INSERT INTO {Config.POSTGRES_DOCUMENTS_TABLE} (sp_id, file_name, last_modified)
            VALUES (%s, %s, %s)
            ON CONFLICT (sp_id) DO UPDATE
            SET file_name = EXCLUDED.file_name,
                last_modified = EXCLUDED.last_modified;
            """
            cur.execute(doc_upsert_sql, (sp_id, file_name, datetime.now(timezone.utc)))
            logger.debug(f"Upserted document {sp_id} into {Config.POSTGRES_DOCUMENTS_TABLE}.")

            # 2. Delete existing sections for this document before inserting new ones
            delete_sections_sql = f"DELETE FROM {Config.POSTGRES_SECTIONS_TABLE} WHERE document_sp_id = %s;"
            cur.execute(delete_sections_sql, (sp_id,))
            logger.debug(f"Deleted existing sections for document {sp_id} from {Config.POSTGRES_SECTIONS_TABLE}.")

            # 3. Insert new sections
            for section in content_sections:
                section_id = section.get("id")
                if not section_id:
                    logger.warning(f"Skipping section without ID for document {sp_id}: {section}")
                    continue

                section_insert_sql = f"""
                INSERT INTO {Config.POSTGRES_SECTIONS_TABLE} (
                    id, document_sp_id, slide_number, section_title, content, content_vector,
                    tables, hpl_skills, cultural_link, sanaat_values, meaningful_connections, date,
                    learning_objective, outcomes, criteria, vocabulary, questions, challenge, answers,
                    summary, reflection_notes, last_modified_section
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                );
                """
                # Prepare JSONB fields by serializing to JSON string
                tables_json = json.dumps(section.get("tables")) if section.get("tables") is not None else None
                hpl_skills_json = json.dumps(section.get("hpl_skills")) if section.get("hpl_skills") is not None else None
                outcomes_json = json.dumps(section.get("outcomes")) if section.get("outcomes") is not None else None
                criteria_json = json.dumps(section.get("criteria")) if section.get("criteria") is not None else None
                vocabulary_json = json.dumps(section.get("vocabulary")) if section.get("vocabulary") is not None else None
                questions_json = json.dumps(section.get("questions")) if section.get("questions") is not None else None
                challenge_data = section.get("challenge")
                challenge_json = json.dumps(challenge_data) if challenge_data is not None and isinstance(challenge_data, (dict, list)) else None
                answers_json = json.dumps(section.get("answers")) if section.get("answers") is not None else None
                
                # Convert content_vector (list of floats) to JSON string for storage
                content_vector_json = json.dumps(section.get("content_vector")) if section.get("content_vector") is not None else None

                cur.execute(section_insert_sql, (
                    section_id,
                    sp_id,
                    section.get("slide_number"),
                    section.get("section_title"),
                    section.get("content"),
                    content_vector_json,
                    tables_json,
                    hpl_skills_json, 
                    section.get("cultural_link"),
                    section.get("sanaat_values"), 
                    section.get("meaningful_connections"),
                    section.get("date"),
                    section.get("learning_objective"),
                    outcomes_json,
                    criteria_json,
                    vocabulary_json,
                    questions_json,
                    challenge_json, 
                    answers_json,
                    section.get("summary"),
                    section.get("reflection_notes"),
                    datetime.now(timezone.utc)
                ))
            logger.info(f"Successfully saved {len(content_sections)} sections for document {sp_id} to PostgreSQL.")
        conn.commit() 
        return True
    except Exception as e:
        logger.error(f"Failed to save document {sp_id} and its sections to PostgreSQL: {e}", exc_info=True)
        if conn:
            conn.rollback()
        raise 

def delete_document_from_postgres(sp_id: str) -> bool:
    """Deletes a document and its associated sections from PostgreSQL."""
    conn = None
    try:
        conn = get_pg_connection()
        with conn.cursor() as cur:
            delete_sql = f"DELETE FROM {Config.POSTGRES_DOCUMENTS_TABLE} WHERE sp_id = %s;"
            cur.execute(delete_sql, (sp_id,))
            logger.info(f"Successfully deleted document {sp_id} from PostgreSQL.")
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
        try:
            _pg_conn.close()
            logger.info("PostgreSQL connection closed.")
        except Exception as e:
            logger.error(f"Error closing PostgreSQL connection: {e}", exc_info=True)
