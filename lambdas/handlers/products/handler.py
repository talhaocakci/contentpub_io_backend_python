"""
Products API Lambda Handler

Endpoints:
- GET /products - List all published products
- GET /products/{id} - Get product with prices
- POST /products - Create product (admin only)
- PUT /products/{id} - Update product (admin only)
- DELETE /products/{id} - Delete product (admin only)
"""

import json
import logging
from typing import Any, Dict
import sys
import os

# Add shared module to path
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
    """List all published products with pagination."""
    query_params = event.get("queryStringParameters") or {}
    
    # Pagination
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 20)), 100)
    offset = (page - 1) * page_size
    
    # Filters
    admin_user = is_admin(event)
    
    # Build query based on user type
    if admin_user:
        # Admin: use status filter if provided, otherwise show all
        status = query_params.get("status")
        if status:
            where_clause = "WHERE p.status = %s"
            count_params = (status,)
            query_params_list = [status, page_size, offset]
        else:
            where_clause = ""
            count_params = ()
            query_params_list = [page_size, offset]
    else:
        # Regular user: always filter by published, ignore any status param
        where_clause = "WHERE p.status = %s"
        count_params = ("published",)
        query_params_list = ["published", page_size, offset]
    
    # Get total count
    count_query = f"SELECT COUNT(*) as total FROM products p {where_clause}"
    count_result = execute_query(count_query, count_params, fetch_one=True)
    total = count_result["total"] if count_result else 0
    
    # Get products with their default price
    query = f"""
        SELECT 
            p.id, p.name, p.slug, p.description, p.thumbnail_url, 
            p.status, p.created_at, p.updated_at,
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
    
    products = execute_query(query, tuple(query_params_list))
    
    return paginated_response(products, total, page, page_size)


def get_product(event: Dict[str, Any], product_id: str) -> Dict[str, Any]:
    """Get a single product with all prices and contents."""
    query = """
        SELECT 
            p.id, p.name, p.slug, p.description, p.thumbnail_url,
            p.status, p.created_at, p.updated_at,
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
                    'thumbnail_url', c.thumbnail_url
                ) ORDER BY c.created_at)
                FROM contents c
                WHERE c.product_id = p.id
            ) as contents
        FROM products p
        WHERE p.id = %s
    """
    
    product = execute_query(query, (product_id,), fetch_one=True)
    
    if not product:
        return not_found_response("Product")
    
    return success_response(product)


def create_product(event: Dict[str, Any]) -> Dict[str, Any]:
    """Create a new product (admin only)."""
    # Check admin
    if not is_admin(event):
        user = get_user_from_event(event)
        if not user:
            return unauthorized_response()
        return forbidden_response("Admin privileges required")
    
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
    
    # Check slug uniqueness
    existing = execute_query(
        "SELECT id FROM products WHERE slug = %s",
        (body["slug"],),
        fetch_one=True
    )
    if existing:
        return error_response("Product with this slug already exists", 409)
    
    # Insert product
    query = """
        INSERT INTO products (name, slug, description, thumbnail_url, status)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING id, name, slug, description, thumbnail_url, status, created_at, updated_at
    """
    
    product = execute_insert(query, (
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
    
    return created_response(product)


def update_product(event: Dict[str, Any], product_id: str) -> Dict[str, Any]:
    """Update a product (admin only)."""
    # Check admin
    if not is_admin(event):
        user = get_user_from_event(event)
        if not user:
            return unauthorized_response()
        return forbidden_response("Admin privileges required")
    
    # Check product exists
    existing = execute_query(
        "SELECT id FROM products WHERE id = %s",
        (product_id,),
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
        # Check slug uniqueness
        slug_check = execute_query(
            "SELECT id FROM products WHERE slug = %s AND id != %s",
            (body["slug"], product_id),
            fetch_one=True
        )
        if slug_check:
            return error_response("Product with this slug already exists", 409)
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
    
    if not updates:
        return error_response("No fields to update")
    
    params.append(product_id)
    
    query = f"""
        UPDATE products
        SET {", ".join(updates)}
        WHERE id = %s
        RETURNING id, name, slug, description, thumbnail_url, status, created_at, updated_at
    """
    
    product = execute_update(query, tuple(params))
    
    return success_response(product)


def delete_product(event: Dict[str, Any], product_id: str) -> Dict[str, Any]:
    """Delete a product (admin only)."""
    # Check admin
    if not is_admin(event):
        user = get_user_from_event(event)
        if not user:
            return unauthorized_response()
        return forbidden_response("Admin privileges required")
    
    # Check product exists
    existing = execute_query(
        "SELECT id FROM products WHERE id = %s",
        (product_id,),
        fetch_one=True
    )
    if not existing:
        return not_found_response("Product")
    
    # Delete product (cascades to prices)
    execute_delete("DELETE FROM products WHERE id = %s", (product_id,))
    
    return success_response(message="Product deleted successfully")

