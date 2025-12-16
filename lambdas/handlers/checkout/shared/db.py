"""
Database utilities for Lambda functions.
Handles connection pooling and query execution.
"""

import json
import logging
import os
from contextlib import contextmanager
from typing import Any, Dict, List, Optional, Tuple

import boto3
import psycopg2
from psycopg2.extras import RealDictCursor

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Cache for database credentials
_db_credentials = None


def get_db_credentials() -> Dict[str, str]:
    """
    Get database credentials from Secrets Manager.
    Credentials are cached for the lifetime of the Lambda container.
    """
    global _db_credentials
    
    if _db_credentials is not None:
        return _db_credentials
    
    secret_arn = os.environ.get("DB_SECRET_ARN")
    if not secret_arn:
        raise ValueError("DB_SECRET_ARN environment variable not set")
    
    client = boto3.client("secretsmanager")
    response = client.get_secret_value(SecretId=secret_arn)
    _db_credentials = json.loads(response["SecretString"])
    
    return _db_credentials


def get_db_connection():
    """
    Get a database connection.
    Uses RDS Proxy endpoint if available, otherwise direct connection.
    """
    creds = get_db_credentials()
    
    # Use proxy endpoint if available, otherwise use direct host
    proxy_endpoint = os.environ.get("DB_PROXY_ENDPOINT")
    host = proxy_endpoint if proxy_endpoint else creds.get("host")
    
    # RDS Proxy doesn't support command-line options, so we connect without them
    conn = psycopg2.connect(
        host=host,
        port=creds.get("port", 5432),
        database=creds.get("dbname"),
        user=creds.get("username"),
        password=creds.get("password"),
        connect_timeout=10
    )
    conn.autocommit = False
    
    # Set statement timeout after connection (works with RDS Proxy)
    with conn.cursor() as cur:
        cur.execute("SET statement_timeout = '30s'")
    
    return conn


@contextmanager
def db_connection():
    """
    Context manager for database connections.
    Automatically commits on success, rolls back on error.
    """
    conn = None
    try:
        conn = get_db_connection()
        yield conn
        conn.commit()
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"Database error: {e}")
        raise
    finally:
        if conn:
            conn.close()


def execute_query(
    query: str,
    params: Optional[Tuple] = None,
    fetch_one: bool = False,
    fetch_all: bool = True
) -> Optional[List[Dict[str, Any]] | Dict[str, Any]]:
    """
    Execute a query and return results.
    
    Args:
        query: SQL query string
        params: Query parameters
        fetch_one: Return only first row
        fetch_all: Return all rows (default)
        
    Returns:
        Query results as list of dicts, single dict, or None
    """
    with db_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query, params)
            
            if fetch_one:
                result = cur.fetchone()
                return dict(result) if result else None
            elif fetch_all:
                results = cur.fetchall()
                return [dict(row) for row in results]
            else:
                return None


def execute_insert(
    query: str,
    params: Optional[Tuple] = None,
    returning: bool = True
) -> Optional[Dict[str, Any]]:
    """
    Execute an INSERT query and return the inserted row.
    
    Args:
        query: SQL INSERT query (should include RETURNING clause)
        params: Query parameters
        returning: Whether to fetch the returned row
        
    Returns:
        Inserted row as dict, or None
    """
    with db_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query, params)
            if returning:
                result = cur.fetchone()
                return dict(result) if result else None
            return None


def execute_update(
    query: str,
    params: Optional[Tuple] = None,
    returning: bool = True
) -> Optional[Dict[str, Any]]:
    """
    Execute an UPDATE query and return the updated row.
    """
    return execute_insert(query, params, returning)


def execute_delete(query: str, params: Optional[Tuple] = None) -> int:
    """
    Execute a DELETE query and return the number of rows affected.
    """
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            return cur.rowcount


def execute_many(query: str, params_list: List[Tuple]) -> int:
    """
    Execute a query multiple times with different parameters.
    
    Args:
        query: SQL query string
        params_list: List of parameter tuples
        
    Returns:
        Total number of rows affected
    """
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(query, params_list)
            return cur.rowcount

