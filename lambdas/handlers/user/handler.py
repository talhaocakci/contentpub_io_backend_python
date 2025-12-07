"""
User API Lambda Handler

Endpoints:
- GET /user/purchases - Get user's purchase history
- GET /user/memberships - Get user's active memberships
- GET /user/access/{content_id} - Check if user has access to content
- GET /user/progress - Get user's content progress
- PUT /user/progress/{content_id} - Update progress on content
"""

import json
import logging
from typing import Any, Dict
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.db import execute_query, execute_insert, execute_update
from shared.auth import get_user_from_event, get_user_id
from shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response,
    paginated_response, server_error_response
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Main Lambda handler."""
    logger.info(f"Received event: {json.dumps(event)}")
    
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    http_method = event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("path") or event.get("rawPath", "")
    path_params = event.get("pathParameters") or {}
    
    try:
        # Route based on path
        if "/user/purchases" in path:
            return get_user_purchases(event)
        
        elif "/user/memberships" in path:
            return get_user_memberships(event)
        
        elif "/user/access" in path:
            content_id = path_params.get("content_id") or path_params.get("id")
            if content_id:
                return check_user_access(event, content_id)
            return error_response("Content ID required", 400)
        
        elif "/user/progress" in path:
            content_id = path_params.get("content_id") or path_params.get("id")
            if http_method == "GET":
                if content_id:
                    return get_content_progress(event, content_id)
                return get_all_progress(event)
            elif http_method == "PUT" and content_id:
                return update_progress(event, content_id)
        
        elif http_method == "OPTIONS":
            return success_response()
        
        return error_response("Endpoint not found", 404)
    
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return server_error_response(str(e))


def get_user_purchases(event: Dict[str, Any]) -> Dict[str, Any]:
    """Get user's purchase history."""
    user_id = get_user_id(event)
    query_params = event.get("queryStringParameters") or {}
    
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 20)), 100)
    offset = (page - 1) * page_size
    
    # Get total count
    count_result = execute_query(
        "SELECT COUNT(*) as total FROM purchases WHERE user_id = %s",
        (user_id,),
        fetch_one=True
    )
    total = count_result["total"] if count_result else 0
    
    query = """
        SELECT 
            p.id, p.product_id, p.membership_id,
            p.amount, p.discount_amount, p.final_amount,
            p.status, p.created_at,
            prod.name as product_name,
            prod.thumbnail_url as product_thumbnail,
            m.name as membership_name,
            c.code as coupon_code
        FROM purchases p
        LEFT JOIN products prod ON prod.id = p.product_id
        LEFT JOIN memberships m ON m.id = p.membership_id
        LEFT JOIN coupons c ON c.id = p.coupon_id
        WHERE p.user_id = %s
        ORDER BY p.created_at DESC
        LIMIT %s OFFSET %s
    """
    
    purchases = execute_query(query, (user_id, page_size, offset))
    
    return paginated_response(purchases, total, page, page_size)


def get_user_memberships(event: Dict[str, Any]) -> Dict[str, Any]:
    """Get user's active memberships."""
    user_id = get_user_id(event)
    
    query = """
        SELECT 
            um.id,
            um.membership_id,
            um.status,
            um.starts_at,
            um.expires_at,
            m.name,
            m.slug,
            m.description,
            (
                SELECT json_agg(json_build_object(
                    'id', p.id,
                    'name', p.name,
                    'slug', p.slug,
                    'thumbnail_url', p.thumbnail_url
                ))
                FROM membership_products mp
                JOIN products p ON p.id = mp.product_id
                WHERE mp.membership_id = m.id
            ) as included_products
        FROM user_memberships um
        JOIN memberships m ON m.id = um.membership_id
        WHERE um.user_id = %s
          AND um.status = 'active'
          AND (um.expires_at IS NULL OR um.expires_at > NOW())
        ORDER BY um.expires_at DESC NULLS LAST
    """
    
    memberships = execute_query(query, (user_id,))
    
    return success_response({"items": memberships})


def check_user_access(event: Dict[str, Any], content_id: str) -> Dict[str, Any]:
    """Check if user has access to specific content."""
    user_id = get_user_id(event)
    
    # Get content info
    content = execute_query(
        "SELECT id, type, title, product_id FROM contents WHERE id = %s",
        (content_id,),
        fetch_one=True
    )
    
    if not content:
        return not_found_response("Content")
    
    # Check 1: Direct product purchase
    if content["product_id"]:
        purchase = execute_query("""
            SELECT id FROM purchases
            WHERE user_id = %s AND product_id = %s AND status = 'completed'
        """, (user_id, content["product_id"]), fetch_one=True)
        
        if purchase:
            return success_response({
                "has_access": True,
                "access_type": "purchase",
                "content_id": content_id,
                "content_title": content["title"]
            })
    
    # Check 2: Active membership that includes the product
    if content["product_id"]:
        membership_access = execute_query("""
            SELECT um.id, m.name as membership_name
            FROM user_memberships um
            JOIN memberships m ON m.id = um.membership_id
            JOIN membership_products mp ON mp.membership_id = m.id
            WHERE um.user_id = %s
              AND mp.product_id = %s
              AND um.status = 'active'
              AND (um.expires_at IS NULL OR um.expires_at > NOW())
        """, (user_id, content["product_id"]), fetch_one=True)
        
        if membership_access:
            return success_response({
                "has_access": True,
                "access_type": "membership",
                "membership_name": membership_access["membership_name"],
                "content_id": content_id,
                "content_title": content["title"]
            })
    
    # No access
    return success_response({
        "has_access": False,
        "content_id": content_id,
        "content_title": content["title"],
        "product_id": content["product_id"]
    })


def get_all_progress(event: Dict[str, Any]) -> Dict[str, Any]:
    """Get all content progress for user."""
    user_id = get_user_id(event)
    query_params = event.get("queryStringParameters") or {}
    
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 50)), 100)
    offset = (page - 1) * page_size
    
    count_result = execute_query(
        "SELECT COUNT(*) as total FROM user_content_progress WHERE user_id = %s",
        (user_id,),
        fetch_one=True
    )
    total = count_result["total"] if count_result else 0
    
    query = """
        SELECT 
            ucp.content_id,
            ucp.progress_percent,
            ucp.completed,
            ucp.last_position,
            ucp.updated_at,
            c.type,
            c.title,
            c.thumbnail_url
        FROM user_content_progress ucp
        JOIN contents c ON c.id = ucp.content_id
        WHERE ucp.user_id = %s
        ORDER BY ucp.updated_at DESC
        LIMIT %s OFFSET %s
    """
    
    progress = execute_query(query, (user_id, page_size, offset))
    
    return paginated_response(progress, total, page, page_size)


def get_content_progress(event: Dict[str, Any], content_id: str) -> Dict[str, Any]:
    """Get progress for specific content."""
    user_id = get_user_id(event)
    
    query = """
        SELECT 
            ucp.content_id,
            ucp.progress_percent,
            ucp.completed,
            ucp.last_position,
            ucp.updated_at,
            c.type,
            c.title
        FROM user_content_progress ucp
        JOIN contents c ON c.id = ucp.content_id
        WHERE ucp.user_id = %s AND ucp.content_id = %s
    """
    
    progress = execute_query(query, (user_id, content_id), fetch_one=True)
    
    if not progress:
        # Return default progress
        content = execute_query(
            "SELECT id, type, title FROM contents WHERE id = %s",
            (content_id,),
            fetch_one=True
        )
        if not content:
            return not_found_response("Content")
        
        return success_response({
            "content_id": content_id,
            "type": content["type"],
            "title": content["title"],
            "progress_percent": 0,
            "completed": False,
            "last_position": None
        })
    
    return success_response(progress)


def update_progress(event: Dict[str, Any], content_id: str) -> Dict[str, Any]:
    """Update progress on content."""
    user_id = get_user_id(event)
    
    # Verify content exists
    content = execute_query(
        "SELECT id FROM contents WHERE id = %s",
        (content_id,),
        fetch_one=True
    )
    if not content:
        return not_found_response("Content")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    progress_percent = body.get("progress_percent", 0)
    completed = body.get("completed", False)
    last_position = body.get("last_position")
    
    # Validate
    if progress_percent < 0 or progress_percent > 100:
        return error_response("progress_percent must be between 0 and 100")
    
    # Upsert progress
    query = """
        INSERT INTO user_content_progress (user_id, content_id, progress_percent, completed, last_position)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (user_id, content_id) DO UPDATE SET
            progress_percent = EXCLUDED.progress_percent,
            completed = EXCLUDED.completed,
            last_position = EXCLUDED.last_position,
            updated_at = NOW()
        RETURNING content_id, progress_percent, completed, last_position, updated_at
    """
    
    progress = execute_insert(query, (
        user_id,
        content_id,
        progress_percent,
        completed,
        last_position
    ))
    
    return success_response(progress)

