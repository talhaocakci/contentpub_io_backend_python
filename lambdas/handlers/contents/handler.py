"""
Contents API Lambda Handler

Endpoints:
- GET /contents - List contents
- GET /contents/{id} - Get content details
- POST /contents - Create content (admin only)
- PUT /contents/{id} - Update content (admin only)
"""

import json
import logging
from typing import Any, Dict
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.db import execute_query, execute_insert, execute_update, execute_delete
from shared.auth import get_user_from_event, is_admin
from shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response, forbidden_response,
    paginated_response, validation_error_response, server_error_response
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Main Lambda handler."""
    logger.info(f"Received event: {json.dumps(event)}")
    
    http_method = event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path_params = event.get("pathParameters") or {}
    
    try:
        if http_method == "GET":
            if path_params.get("id"):
                return get_content(event, path_params["id"])
            return list_contents(event)
        
        elif http_method == "POST":
            return create_content(event)
        
        elif http_method == "PUT":
            if not path_params.get("id"):
                return error_response("Content ID required", 400)
            return update_content(event, path_params["id"])
        
        elif http_method == "OPTIONS":
            return success_response()
        
        else:
            return error_response(f"Method {http_method} not allowed", 405)
    
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return server_error_response(str(e))


def list_contents(event: Dict[str, Any]) -> Dict[str, Any]:
    """List contents with pagination and filters."""
    query_params = event.get("queryStringParameters") or {}
    
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 20)), 100)
    offset = (page - 1) * page_size
    content_type = query_params.get("type")
    product_id = query_params.get("product_id")
    
    # Build filter
    where_clauses = []
    params = []
    
    if content_type:
        where_clauses.append("type = %s")
        params.append(content_type)
    if product_id:
        where_clauses.append("product_id = %s")
        params.append(product_id)
    
    where_sql = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""
    
    # Get total count
    count_query = f"SELECT COUNT(*) as total FROM contents {where_sql}"
    count_result = execute_query(count_query, tuple(params), fetch_one=True)
    total = count_result["total"] if count_result else 0
    
    # Get contents
    query = f"""
        SELECT id, type, title, description, thumbnail_url, 
               product_id, metadata, created_at, updated_at
        FROM contents
        {where_sql}
        ORDER BY created_at DESC
        LIMIT %s OFFSET %s
    """
    params.extend([page_size, offset])
    
    contents = execute_query(query, tuple(params))
    
    return paginated_response(contents, total, page, page_size)


def get_content(event: Dict[str, Any], content_id: str) -> Dict[str, Any]:
    """Get content details."""
    query = """
        SELECT id, type, title, description, thumbnail_url,
               product_id, metadata, created_at, updated_at
        FROM contents
        WHERE id = %s
    """
    
    content = execute_query(query, (content_id,), fetch_one=True)
    
    if not content:
        return not_found_response("Content")
    
    return success_response(content)


def create_content(event: Dict[str, Any]) -> Dict[str, Any]:
    """Create content (admin only)."""
    if not is_admin(event):
        user = get_user_from_event(event)
        if not user:
            return unauthorized_response()
        return forbidden_response("Admin privileges required")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    errors = []
    if not body.get("title"):
        errors.append("title is required")
    if not body.get("type"):
        errors.append("type is required")
    
    valid_types = ["file", "url", "text", "video", "audio"]
    if body.get("type") and body["type"] not in valid_types:
        errors.append(f"type must be one of: {', '.join(valid_types)}")
    
    if errors:
        return validation_error_response(errors)
    
    query = """
        INSERT INTO contents (type, title, description, thumbnail_url, product_id, metadata)
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING id, type, title, description, thumbnail_url, product_id, metadata, created_at
    """
    
    content = execute_insert(query, (
        body["type"],
        body["title"],
        body.get("description"),
        body.get("thumbnail_url"),
        body.get("product_id"),
        json.dumps(body.get("metadata", {}))
    ))
    
    return created_response(content)


def update_content(event: Dict[str, Any], content_id: str) -> Dict[str, Any]:
    """Update content (admin only)."""
    if not is_admin(event):
        user = get_user_from_event(event)
        if not user:
            return unauthorized_response()
        return forbidden_response("Admin privileges required")
    
    existing = execute_query(
        "SELECT id FROM contents WHERE id = %s",
        (content_id,),
        fetch_one=True
    )
    if not existing:
        return not_found_response("Content")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    updates = []
    params = []
    
    if "title" in body:
        updates.append("title = %s")
        params.append(body["title"])
    if "description" in body:
        updates.append("description = %s")
        params.append(body["description"])
    if "thumbnail_url" in body:
        updates.append("thumbnail_url = %s")
        params.append(body["thumbnail_url"])
    if "metadata" in body:
        updates.append("metadata = %s")
        params.append(json.dumps(body["metadata"]))
    if "product_id" in body:
        updates.append("product_id = %s")
        params.append(body["product_id"])
    
    if not updates:
        return error_response("No fields to update")
    
    params.append(content_id)
    
    query = f"""
        UPDATE contents SET {", ".join(updates)}
        WHERE id = %s
        RETURNING id, type, title, description, thumbnail_url, product_id, metadata, created_at, updated_at
    """
    
    content = execute_update(query, tuple(params))
    
    return success_response(content)

