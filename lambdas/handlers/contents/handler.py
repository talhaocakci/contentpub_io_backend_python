"""
Contents API Lambda Handler

Endpoints:
- GET /contents - List contents (filtered by application_id)
- GET /contents/{id} - Get content details
- GET /contents/{id}/offerings - Get memberships offering this content (with products and prices)
- POST /admin/contents - Create content (application admin only)
- PUT /admin/contents/{id} - Update content (application admin only)

Requires x-application-id header for all requests.
"""

import json
import logging
from typing import Any, Dict
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.db import execute_query, execute_insert, execute_update, execute_delete, get_db_connection
from shared.auth import get_user_from_event, is_admin
from shared.application import get_application_id, is_application_admin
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
    
    # Check for sub-resource paths (e.g., /contents/{id}/offerings)
    path = event.get("path", "") or event.get("rawPath", "")
    
    try:
        if http_method == "GET":
            if path_params.get("id"):
                # Check if this is /contents/{id}/offerings
                if "/offerings" in path:
                    return get_content_offerings(event, path_params["id"])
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
    """List contents with pagination and filters, filtered by application_id and status based on user role."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    query_params = event.get("queryStringParameters") or {}
    
    # Debug: Log authorizer info
    from shared.auth import get_user_id
    user_id = get_user_id(event)
    logger.info(f"list_contents: user_id={user_id}, application_id={application_id}")
    
    # Check if user is an admin for THIS application (not global admin)
    admin_user = is_application_admin(event, application_id)
    logger.info(f"list_contents: is_application_admin={admin_user}")
    
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 20)), 100)
    offset = (page - 1) * page_size
    content_type = query_params.get("type")
    product_id = query_params.get("product_id")
    
    # Build filter - always filter by application_id
    where_clauses = ["application_id = %s"]
    params = [application_id]
    
    # Status filtering based on user type
    if admin_user:
        # Application admin: use status filter if provided, otherwise show all
        status = query_params.get("status")
        if status:
            where_clauses.append("status = %s")
            params.append(status)
    else:
        # Regular user: always filter by published
        where_clauses.append("status = %s")
        params.append("published")
    
    if content_type:
        where_clauses.append("type = %s")
        params.append(content_type)
    if product_id:
        where_clauses.append("product_id = %s")
        params.append(product_id)
    
    where_sql = "WHERE " + " AND ".join(where_clauses)
    
    # Get total count
    count_query = f"SELECT COUNT(*) as total FROM contents {where_sql}"
    count_result = execute_query(count_query, tuple(params), fetch_one=True)
    total = count_result["total"] if count_result else 0
    
    # Get contents
    query = f"""
        SELECT id, type, title, description, thumbnail_url, 
               product_id, application_id, status, metadata, created_at, updated_at
        FROM contents
        {where_sql}
        ORDER BY created_at DESC
        LIMIT %s OFFSET %s
    """
    params.extend([page_size, offset])
    
    contents = execute_query(query, tuple(params))
    
    return paginated_response(contents, total, page, page_size)


def get_content(event: Dict[str, Any], content_id: str) -> Dict[str, Any]:
    """Get content details including product_ids.
    
    x-application-id header is optional:
    - If provided: scope query by application_id (current behavior)
    - If not provided: fetch by content ID only, use content's application_id for other checks
    """
    application_id = get_application_id(event)  # May be None
    
    if application_id:
        # Header provided - scope by application_id
        query = """
            SELECT id, type, title, description, thumbnail_url,
                   product_id, application_id, status, metadata, created_at, updated_at
            FROM contents
            WHERE id = %s AND application_id = %s
        """
        content = execute_query(query, (content_id, application_id), fetch_one=True)
    else:
        # No header - fetch by content ID only
        query = """
            SELECT id, type, title, description, thumbnail_url,
                   product_id, application_id, status, metadata, created_at, updated_at
            FROM contents
            WHERE id = %s
        """
        content = execute_query(query, (content_id,), fetch_one=True)
        
        if content:
            # Placeholder for filtering sensitive fields when no app header provided
            # Currently returning all fields; uncomment below to filter
            # content = _filter_sensitive_fields(content)
            pass
    
    if not content:
        return not_found_response("Content")
    
    # Use content's application_id for any other checks if needed
    content_app_id = content["application_id"]
    
    # Get associated product_ids from product_contents table
    product_ids_query = """
        SELECT product_id FROM product_contents 
        WHERE content_id = %s 
        ORDER BY order_index
    """
    product_ids_result = execute_query(product_ids_query, (content_id,))
    content["product_ids"] = [str(row["product_id"]) for row in product_ids_result]
    
    return success_response(content)


def _filter_sensitive_fields(content: Dict[str, Any]) -> Dict[str, Any]:
    """
    Filter out sensitive fields from content when accessed without application header.
    Currently a placeholder - returns all fields.
    
    Potential sensitive fields to filter:
    - metadata (may contain file URLs, etc.)
    - product_ids
    - application_id
    """
    # Placeholder: currently not filtering any fields
    # To enable filtering, uncomment and modify:
    # sensitive_fields = ["metadata"]
    # return {k: v for k, v in content.items() if k not in sensitive_fields}
    return content


def get_content_offerings(event: Dict[str, Any], content_id: str) -> Dict[str, Any]:
    """Get all memberships that offer this content, with their products and prices.
    
    Returns memberships with:
    - stripe_product_id: Stripe product ID for the membership
    - prices: list of prices with stripe_price_id
    - products: list of products (content bundles) that include this content
    
    x-application-id header is optional:
    - If provided: scope by application_id
    - If not provided: use content's application_id from database
    """
    application_id = get_application_id(event)  # May be None
    
    if application_id:
        # Header provided - verify content belongs to this application
        content_check = execute_query(
            "SELECT id, application_id FROM contents WHERE id = %s AND application_id = %s",
            (content_id, application_id),
            fetch_one=True
        )
    else:
        # No header - fetch content and use its application_id
        content_check = execute_query(
            "SELECT id, application_id FROM contents WHERE id = %s",
            (content_id,),
            fetch_one=True
        )
        if content_check:
            application_id = content_check["application_id"]
    
    if not content_check:
        return not_found_response("Content")
    
    # Get memberships that offer this content (via product_contents -> membership_products)
    # Include products and prices as nested lists within each membership
    memberships_query = """
        SELECT 
            m.id, 
            m.name, 
            m.slug, 
            m.description,
            m.status,
            m.stripe_product_id,
            (
                SELECT json_agg(json_build_object(
                    'id', mp.id,
                    'name', mp.name,
                    'amount', mp.amount,
                    'currency', mp.currency,
                    'billing_period', mp.billing_period,
                    'is_default', mp.is_default,
                    'stripe_price_id', mp.stripe_price_id
                ) ORDER BY mp.is_default DESC, mp.amount)
                FROM membership_prices mp
                WHERE mp.membership_id = m.id AND mp.status = 'active'
            ) as prices,
            (
                SELECT json_agg(json_build_object(
                    'id', dp.id,
                    'name', dp.name,
                    'slug', dp.slug,
                    'description', dp.description,
                    'thumbnail_url', dp.thumbnail_url,
                    'status', dp.status
                ))
                FROM (
                    SELECT DISTINCT p.id, p.name, p.slug, p.description, p.thumbnail_url, p.status
                    FROM membership_products mprod
                    INNER JOIN products p ON mprod.product_id = p.id
                    INNER JOIN product_contents pc ON p.id = pc.product_id
                    WHERE mprod.membership_id = m.id AND pc.content_id = %s
                ) dp
            ) as products
        FROM memberships m
        WHERE m.id IN (
            SELECT DISTINCT mprod.membership_id
            FROM membership_products mprod
            INNER JOIN product_contents pc ON mprod.product_id = pc.product_id
            WHERE pc.content_id = %s
        )
        AND m.application_id = %s
        AND m.status = 'published'
        ORDER BY m.name
    """
    memberships = execute_query(memberships_query, (content_id, content_id, application_id))
    
    return success_response({
        "memberships": memberships
    })


def create_content(event: Dict[str, Any]) -> Dict[str, Any]:
    """Create content (application admin only)."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    # Check application admin
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    if not is_application_admin(event, application_id):
        return forbidden_response(f"Admin privileges required for application: {application_id}")
    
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
    
    # Get product_ids from request body
    product_ids = body.get("product_ids", [])
    
    query = """
        INSERT INTO contents (application_id, type, title, description, thumbnail_url, product_id, metadata, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id, type, title, description, thumbnail_url, product_id, application_id, metadata, status, created_at
    """
    
    content = execute_insert(query, (
        application_id,
        body["type"],
        body["title"],
        body.get("description"),
        body.get("thumbnail_url"),
        body.get("product_id"),
        json.dumps(body.get("metadata", {})),
        body.get("status", "draft")
    ))
    
    # Handle product_ids - insert product_contents relations
    if product_ids and content:
        content_id = content["id"]
        _sync_product_contents(content_id, product_ids)
        content["product_ids"] = product_ids
    else:
        content["product_ids"] = []
    
    return created_response(content)


def update_content(event: Dict[str, Any], content_id: str) -> Dict[str, Any]:
    """Update content (application admin only)."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    # Check application admin
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    if not is_application_admin(event, application_id):
        return forbidden_response(f"Admin privileges required for application: {application_id}")
    
    existing = execute_query(
        "SELECT id FROM contents WHERE id = %s AND application_id = %s",
        (content_id, application_id),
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
    if "status" in body:
        updates.append("status = %s")
        params.append(body["status"])
    
    # Handle product_ids separately
    product_ids = body.get("product_ids")
    
    if not updates and product_ids is None:
        return error_response("No fields to update")
    
    content = None
    
    # Update content fields if any
    if updates:
        params.append(content_id)
        query = f"""
            UPDATE contents SET {", ".join(updates)}
            WHERE id = %s
            RETURNING id, type, title, description, thumbnail_url, product_id, application_id, status, metadata, created_at, updated_at
        """
        content = execute_update(query, tuple(params))
    else:
        # No field updates, just fetch current content
        content = execute_query(
            """SELECT id, type, title, description, thumbnail_url, product_id, 
                      application_id, status, metadata, created_at, updated_at 
               FROM contents WHERE id = %s""",
            (content_id,),
            fetch_one=True
        )
    
    # Handle product_ids - delete existing and re-insert
    if product_ids is not None:
        _sync_product_contents(content_id, product_ids)
        content["product_ids"] = product_ids
    else:
        # Fetch current product_ids
        product_ids_result = execute_query(
            "SELECT product_id FROM product_contents WHERE content_id = %s ORDER BY order_index",
            (content_id,)
        )
        content["product_ids"] = [str(row["product_id"]) for row in product_ids_result]
    
    return success_response(content)


def _sync_product_contents(content_id: str, product_ids: list) -> None:
    """
    Sync product_contents table for a given content.
    Deletes all existing relations and re-inserts the new ones.
    """
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            # Delete all existing product_contents for this content
            cur.execute(
                "DELETE FROM product_contents WHERE content_id = %s",
                (content_id,)
            )
            logger.info(f"Deleted existing product_contents for content {content_id}")
            
            # Insert new product_contents with order_index
            if product_ids:
                for idx, product_id in enumerate(product_ids):
                    cur.execute(
                        """
                        INSERT INTO product_contents (product_id, content_id, order_index)
                        VALUES (%s, %s, %s)
                        ON CONFLICT (product_id, content_id) DO UPDATE SET order_index = EXCLUDED.order_index
                        """,
                        (product_id, content_id, idx)
                    )
                logger.info(f"Inserted {len(product_ids)} product_contents for content {content_id}")
            
            conn.commit()
    except Exception as e:
        conn.rollback()
        logger.error(f"Error syncing product_contents: {e}")
        raise
    finally:
        conn.close()
