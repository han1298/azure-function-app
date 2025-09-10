# import psycopg2
# from psycopg2 import extras
# import logging
# import json
# from typing import Dict, Any, List, Optional
# from datetime import datetime, timezone
# from tenacity import retry, wait_exponential, stop_after_attempt, retry_if_exception_type
# from app.config import Config


# logger = logging.getLogger(__name__)


# _pg_conn = None

# def get_pg_connection():
#     """Establishes and returns a PostgreSQL connection."""
#     global _pg_conn
#     if not Config.POSTGRES_ENABLED:
#         logger.info("PostgreSQL is disabled via configuration. Skipping connection.")
#         return None

#     if _pg_conn is None or _pg_conn.closed:
#         if not Config.POSTGRES_CONNECTION_STRING:
#             logger.error("POSTGRES_CONNECTION_STRING is not configured.")
#             raise ValueError("PostgreSQL connection string is missing.")
#         try:
#             _pg_conn = psycopg2.connect(Config.POSTGRES_CONNECTION_STRING)
#             _pg_conn.autocommit = True 
#             logger.info("Successfully connected to PostgreSQL.")
#         except Exception as e:
#             logger.error(f"Failed to connect to PostgreSQL: {e}", exc_info=True)
#             _pg_conn = None 
#             raise
#     return _pg_conn


# @retry(stop=stop_after_attempt(5), wait=wait_exponential(multiplier=1, min=2, max=10),
#        retry=retry_if_exception_type(psycopg2.OperationalError))
# def execute_sql(sql_query: str, params: Optional[tuple] = None, fetch_one: bool = False, fetch_all: bool = False) -> Optional[List[Dict[str, Any]]]:
#     """
#     Executes a SQL query with optional parameters and fetches results if requested.
#     Returns a list of dictionaries for fetched data.
#     """
#     conn = None
#     try:
#         conn = get_pg_connection()
#         if not conn:
#             logger.error("Skipping SQL execution - no database connection available.")
#             return None
#         with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
#             cur.execute(sql_query, params)
#             if fetch_one:
#                 row = cur.fetchone()
#                 return [dict(row)] if row else None
#             if fetch_all:
#                 rows = cur.fetchall()
#                 return [dict(row) for row in rows]
#             return None
#     except Exception as e:
#         logger.error(f"Failed to execute SQL: {sql_query} with error: {e}", exc_info=True)
#         if conn:
#             conn.rollback()
#         raise
#     finally:
#         if conn and not conn.closed:
#             conn.close()


# def enable_pgvector_extension():
#     """Enables the pgvector extension in the database."""
#     conn = None
#     try:
#         conn = get_pg_connection()
#         if not conn:
#             logger.error("Cannot enable pgvector extension - no database connection.")
#             return
#         with conn.cursor() as cur:
#             cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
#         conn.commit()
#         logger.info("✅ Successfully ensured pgvector extension is enabled.")
#     except psycopg2.errors.InsufficientPrivilege as e:
#         logger.error(f"Failed to enable pgvector extension due to insufficient privileges: {e}. You may need to run 'CREATE EXTENSION vector;' with a superuser role manually.", exc_info=True)
#         if conn:
#             conn.rollback()
#     except Exception as e:
#         logger.error(f"Failed to enable pgvector extension: {e}", exc_info=True)
#         if conn:
#             conn.rollback()


# def create_tables():
#     """Create the necessary tables if they do not exist."""
#     conn = None
#     try:
#         enable_pgvector_extension()
        
#         conn = get_pg_connection()
#         if not conn:
#             logger.error("Cannot create PostgreSQL tables - no database connection.")
#             return
        
#         with conn.cursor() as cur:
#             # Table for documents
#             create_documents_table_sql = f"""
#             CREATE TABLE IF NOT EXISTS {Config.POSTGRES_DOCUMENTS_TABLE} (
#                 sp_id VARCHAR(255) PRIMARY KEY,
#                 name TEXT NOT NULL,
#                 last_modified TIMESTAMP WITH TIME ZONE NOT NULL,
#                 indexed_sections_count INTEGER
#             );
#             """
#             cur.execute(create_documents_table_sql)
            
#             # Table for document sections and embeddings
#             create_sections_table_sql = f"""
#             CREATE TABLE IF NOT EXISTS {Config.POSTGRES_SECTIONS_TABLE} (
#                 id VARCHAR(255) PRIMARY KEY,
#                 document_sp_id VARCHAR(255) REFERENCES {Config.POSTGRES_DOCUMENTS_TABLE}(sp_id) ON DELETE CASCADE,
#                 content TEXT NOT NULL,
#                 content_vector vector,
#                 document_id TEXT,
#                 slide_number INTEGER,
#                 section_title TEXT,
#                 tables TEXT,
#                 last_modified TIMESTAMP WITH TIME ZONE
#             );
#             """
#             cur.execute(create_sections_table_sql)
            
#             # Create HNSW index for vector search
#             create_index_sql = f"""
#             CREATE INDEX IF NOT EXISTS {Config.POSTGRES_VECTOR_INDEX_NAME} 
#             ON {Config.POSTGRES_SECTIONS_TABLE} 
#             USING hnsw(content_vector vector_l2_ops);
#             """
#             cur.execute(create_index_sql)
            
#         conn.commit()
#         logger.info(f"✅ Successfully created PostgreSQL tables: {Config.POSTGRES_DOCUMENTS_TABLE} and {Config.POSTGRES_SECTIONS_TABLE}.")
        
#     except Exception as e:
#         logger.error(f"Could not create PostgreSQL tables: {e}", exc_info=True)
#         if conn:
#             conn.rollback()
#         raise


# def insert_sections(sections: List[Dict[str, Any]]):
#     """Inserts a list of document sections into the PostgreSQL database."""
#     conn = None
#     try:
#         conn = get_pg_connection()
#         if not conn:
#             logger.error("Skipping section insertion - no database connection available.")
#             return
        
#         with conn.cursor() as cur:
#             for section in sections:
#                 insert_sql = f"""
#                 INSERT INTO {Config.POSTGRES_SECTIONS_TABLE} (
#                     id, document_sp_id, content, content_vector, document_id, slide_number, section_title, tables, last_modified
#                 ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
#                 ON CONFLICT (id) DO UPDATE SET
#                     content = EXCLUDED.content,
#                     content_vector = EXCLUDED.content_vector,
#                     document_id = EXCLUDED.document_id,
#                     slide_number = EXCLUDED.slide_number,
#                     section_title = EXCLUDED.section_title,
#                     tables = EXCLUDED.tables,
#                     last_modified = EXCLUDED.last_modified;
#                 """
#                 cur.execute(insert_sql, (
#                     section.get("id"),
#                     section.get("sp_id"),
#                     section.get("content"),
#                     section.get("content_vector"),
#                     section.get("document_id"),
#                     section.get("slide_number"),
#                     section.get("section_title"),
#                     section.get("tables"),
#                     section.get("last_modified")
#                 ))
#             conn.commit()
#             logger.info(f"Successfully inserted/updated {len(sections)} sections in PostgreSQL.")
#     except Exception as e:
#         logger.error(f"Failed to insert sections into PostgreSQL: {e}", exc_info=True)
#         if conn:
#             conn.rollback()
#         raise


# def delete_document_from_postgres(sp_id: str) -> bool:
#     """Deletes a document and its sections from PostgreSQL by SharePoint ID."""
#     conn = None
#     try:
#         conn = get_pg_connection()
#         if not conn:
#             logger.error("Skipping deletion - no database connection available.")
#             return False
        
#         with conn.cursor() as cur:
#             delete_sections_sql = f"DELETE FROM {Config.POSTGRES_SECTIONS_TABLE} WHERE document_sp_id = %s;"
#             cur.execute(delete_sections_sql, (sp_id,))
            
#             delete_doc_sql = f"DELETE FROM {Config.POSTGRES_DOCUMENTS_TABLE} WHERE sp_id = %s;"
#             cur.execute(delete_doc_sql, (sp_id,))
            
#             logger.info(f"Successfully deleted document {sp_id} and its sections from PostgreSQL.")
#         conn.commit()
#         return True
#     except Exception as e:
#         logger.error(f"Failed to delete document {sp_id} from PostgreSQL: {e}", exc_info=True)
#         if conn:
#             conn.rollback()
#         raise


# def get_document_section_count_from_postgres(sp_id: str) -> int:
#     """Retrieves the count of sections for a given document from PostgreSQL."""
#     try:
#         query = f"SELECT COUNT(*) FROM {Config.POSTGRES_SECTIONS_TABLE} WHERE document_sp_id = %s;"
#         result = execute_sql(query, (sp_id,), fetch_one=True)
#         return result[0]['count'] if result and result[0] and 'count' in result[0] else 0
#     except Exception as e:
#         logger.error(f"Failed to get section count for document {sp_id} from PostgreSQL: {e}", exc_info=True)
#         return 0
    
# def close_pg_connection():
#     """Closes the global PostgreSQL connection if it's open."""
#     global _pg_conn
#     if _pg_conn and not _pg_conn.closed:
#         try:
#             _pg_conn.close()
#             logger.info("PostgreSQL connection closed.")
#         except Exception as e:
#             logger.error(f"Failed to close PostgreSQL connection: {e}", exc_info=True)