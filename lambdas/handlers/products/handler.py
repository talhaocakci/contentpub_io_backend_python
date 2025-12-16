"""
Products API Lambda Handler

Endpoints:
- GET /products - List all published products (filtered by application_id)
- GET /products/{id} - Get product with prices
- POST /admin/products - Create product (application admin only)
- PUT /admin/products/{id} - Update product (application admin only)
- DELETE /admin/products/{id} - Delete product (application admin only)

Requires x-application-id header for all requests.
"""

import json
import logging
import os
from typing import Any, Dict
import sys

# Add shared module to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.db import execute_query, execute_insert, execute_update, execute_delete
from shared.auth import get_user_from_event
from shared.application import (
    get_application_id, is_application_admin, 
    require_application, require_application_admin
)
from shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response, forbidden_response,
    paginated_response, validation_error_response, server_error_response
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Main Lambda handler - routes to appropriate function based on HTTP method."""
    logger.info(f"Received event: {json.dumps(event)}")
    
    http_method = event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("path") or event.get("rawPath", "")
    path_params = event.get("pathParameters") or {}
    
    try:
        # Route based on method and path
        if http_method == "GET":
            if path_params.get("id"):
                return get_product(event, path_params["id"])
            return list_products(event)
        
        elif http_method == "POST":
            return create_product(event)
        
        elif http_method == "PUT":
            if not path_params.get("id"):
                return error_response("Product ID required", 400)
            return update_product(event, path_params["id"])
        
        elif http_method == "DELETE":
            if not path_params.get("id"):
                return error_response("Product ID required", 400)
            return delete_product(event, path_params["id"])
        
        elif http_method == "OPTIONS":
            return success_response()
        
        else:
            return error_response(f"Method {http_method} not allowed", 405)
    
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return server_error_response(str(e))


def list_products(event: Dict[str, Any]) -> Dict[str, Any]:
    """List all published products with pagination, filtered by application_id."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    query_params = event.get("queryStringParameters") or {}
    
    # Pagination
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 20)), 100)
    offset = (page - 1) * page_size
    
    # Filters - always filter by application_id
    # Debug: Log authorizer info
    request_context = event.get("requestContext", {})
    authorizer = request_context.get("authorizer", {})
    logger.info(f"list_products: authorizer keys={list(authorizer.keys()) if authorizer else 'None'}")
    logger.info(f"list_products: authorizer content={json.dumps(authorizer) if authorizer else 'None'}")
    
    from shared.auth import get_user_id
    user_id = get_user_id(event)
    logger.info(f"list_products: user_id={user_id}, application_id={application_id}")
    
    admin_user = is_application_admin(event, application_id)
    logger.info(f"list_products: is_application_admin={admin_user}")
    
    where_clauses = ["p.application_id = %s"]
    params = [application_id]
    
    # Build query based on user type
    if admin_user:
        # Admin: use status filter if provided, otherwise show all
        status = query_params.get("status")
        if status:
            where_clauses.append("p.status = %s")
            params.append(status)
    else:
        # Regular user: always filter by published
        where_clauses.append("p.status = %s")
        params.append("published")
    
    where_clause = "WHERE " + " AND ".join(where_clauses)
    
    # Get total count
    count_query = f"SELECT COUNT(*) as total FROM products p {where_clause}"
    count_result = execute_query(count_query, tuple(params), fetch_one=True)
    total = count_result["total"] if count_result else 0
    
    # Get products with their default price
    query = f"""
        SELECT 
            p.id, p.name, p.slug, p.description, p.thumbnail_url, 
            p.status, p.application_id, p.created_at, p.updated_at,
            (
                SELECT json_agg(json_build_object(
                    'id', pp.id,
                    'name', pp.name,
                    'amount', pp.amount,
                    'currency', pp.currency,
                    'billing_period', pp.billing_period,
                    'is_default', pp.is_default
                ))
                FROM product_prices pp
                WHERE pp.product_id = p.id
            ) as prices
        FROM products p
        {where_clause}
        ORDER BY p.created_at DESC
        LIMIT %s OFFSET %s
    """
    
    query_params_list = params + [page_size, offset]
    products = execute_query(query, tuple(query_params_list))
    
    return paginated_response(products, total, page, page_size)


def get_product(event: Dict[str, Any], product_id: str) -> Dict[str, Any]:
    """Get a single product with all prices and contents."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    query = """
        SELECT 
            p.id, p.name, p.slug, p.description, p.thumbnail_url,
            p.status, p.application_id, p.created_at, p.updated_at,
            (
                SELECT json_agg(json_build_object(
                    'id', pp.id,
                    'name', pp.name,
                    'amount', pp.amount,
                    'currency', pp.currency,
                    'billing_period', pp.billing_period,
                    'is_default', pp.is_default
                ) ORDER BY pp.is_default DESC, pp.amount)
                FROM product_prices pp
                WHERE pp.product_id = p.id
            ) as prices,
            (
                SELECT json_agg(json_build_object(
                    'id', c.id,
                    'type', c.type,
                    'title', c.title,
                    'description', c.description,
                    'thumbnail_url', c.thumbnail_url,
                    'order_index', pc.order_index
                ) ORDER BY pc.order_index)
                FROM product_contents pc
                JOIN contents c ON c.id = pc.content_id
                WHERE pc.product_id = p.id
            ) as contents
        FROM products p
        WHERE p.id = %s AND p.application_id = %s
    """
    
    product = execute_query(query, (product_id, application_id), fetch_one=True)
    
    if not product:
        return not_found_response("Product")
    
    return success_response(product)


def create_product(event: Dict[str, Any]) -> Dict[str, Any]:
    """Create a new product (application admin only)."""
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
    
    # Parse body
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    # Validate required fields
    errors = []
    if not body.get("name"):
        errors.append("name is required")
    if not body.get("slug"):
        errors.append("slug is required")
    
    if errors:
        return validation_error_response(errors)
    
    # Check slug uniqueness within the application
    existing = execute_query(
        "SELECT id FROM products WHERE slug = %s AND application_id = %s",
        (body["slug"], application_id),
        fetch_one=True
    )
    if existing:
        return error_response("Product with this slug already exists in this application", 409)
    
    # Insert product with application_id
    query = """
        INSERT INTO products (application_id, name, slug, description, thumbnail_url, status)
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING id, application_id, name, slug, description, thumbnail_url, status, created_at, updated_at
    """
    
    product = execute_insert(query, (
        application_id,
        body["name"],
        body["slug"],
        body.get("description"),
        body.get("thumbnail_url"),
        body.get("status", "draft")
    ))
    
    # Create prices if provided
    if body.get("prices"):
        for price in body["prices"]:
            price_query = """
                INSERT INTO product_prices (product_id, name, amount, currency, billing_period, is_default)
                VALUES (%s, %s, %s, %s, %s, %s)
            """
            execute_insert(price_query, (
                product["id"],
                price.get("name", "Default"),
                price.get("amount", 0),
                price.get("currency", "USD"),
                price.get("billing_period", "one_time"),
                price.get("is_default", False)
            ), returning=False)
    
    # Create product-content relations if content_ids provided
    if body.get("content_ids"):
        _sync_product_contents(product["id"], body["content_ids"])
    
    return created_response(product)


def update_product(event: Dict[str, Any], product_id: str) -> Dict[str, Any]:
    """Update a product (application admin only)."""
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
    
    # Check product exists within this application (include status for sync check)
    existing = execute_query(
        "SELECT id, status FROM products WHERE id = %s AND application_id = %s",
        (product_id, application_id),
        fetch_one=True
    )
    if not existing:
        return not_found_response("Product")
    
    # Parse body
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    # Build update query dynamically
    updates = []
    params = []
    
    if "name" in body:
        updates.append("name = %s")
        params.append(body["name"])
    if "slug" in body:
        # Check slug uniqueness within the application
        slug_check = execute_query(
            "SELECT id FROM products WHERE slug = %s AND application_id = %s AND id != %s",
            (body["slug"], application_id, product_id),
            fetch_one=True
        )
        if slug_check:
            return error_response("Product with this slug already exists in this application", 409)
        updates.append("slug = %s")
        params.append(body["slug"])
    if "description" in body:
        updates.append("description = %s")
        params.append(body["description"])
    if "thumbnail_url" in body:
        updates.append("thumbnail_url = %s")
        params.append(body["thumbnail_url"])
    if "status" in body:
        updates.append("status = %s")
        params.append(body["status"])
    
    # Sync product-content relations if content_ids provided
    if "content_ids" in body:
        _sync_product_contents(product_id, body["content_ids"])
    
    if not updates:
        # If only content_ids were updated, still return the product
        product = execute_query(
            "SELECT id, application_id, name, slug, description, thumbnail_url, status, created_at, updated_at FROM products WHERE id = %s",
            (product_id,),
            fetch_one=True
        )
        return success_response(product)
    
    params.append(product_id)
    
    query = f"""
        UPDATE products
        SET {", ".join(updates)}
        WHERE id = %s
        RETURNING id, application_id, name, slug, description, thumbnail_url, status, created_at, updated_at
    """
    
    product = execute_update(query, tuple(params))
    
    return success_response(product)


def delete_product(event: Dict[str, Any], product_id: str) -> Dict[str, Any]:
    """Delete a product (application admin only)."""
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
    
    # Check product exists within this application
    existing = execute_query(
        "SELECT id FROM products WHERE id = %s AND application_id = %s",
        (product_id, application_id),
        fetch_one=True
    )
    if not existing:
        return not_found_response("Product")
    
    # Delete product (cascades to prices and product_contents)
    execute_delete("DELETE FROM products WHERE id = %s", (product_id,))
    
    return success_response(message="Product deleted successfully")


def _sync_product_contents(product_id: str, content_ids: list) -> None:
    """
    Sync product-content relationships by deleting all existing relations
    and reinserting the new ones with proper ordering.
    
    Args:
        product_id: The product UUID
        content_ids: List of content UUIDs in the desired order
    """
    # Delete all existing relations for this product
    execute_delete("DELETE FROM product_contents WHERE product_id = %s", (product_id,))
    
    # Insert new relations with order_index
    if content_ids:
        for order_index, content_id in enumerate(content_ids):
            insert_query = """
                INSERT INTO product_contents (product_id, content_id, order_index)
                VALUES (%s, %s, %s)
                ON CONFLICT (product_id, content_id) DO UPDATE SET order_index = EXCLUDED.order_index
            """
            execute_insert(insert_query, (product_id, content_id, order_index), returning=False)



