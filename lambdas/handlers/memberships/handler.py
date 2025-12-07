"""
Memberships API Lambda Handler

Endpoints:
- GET /memberships - List active memberships
- GET /memberships/{id} - Get membership with products
- POST /memberships - Create membership (admin only)
- PUT /memberships/{id} - Update membership (admin only)
"""

import json
import logging
from typing import Any, Dict
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.db import execute_query, execute_insert, execute_update, execute_delete, execute_many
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
                return get_membership(event, path_params["id"])
            return list_memberships(event)
        
        elif http_method == "POST":
            return create_membership(event)
        
        elif http_method == "PUT":
            if not path_params.get("id"):
                return error_response("Membership ID required", 400)
            return update_membership(event, path_params["id"])
        
        elif http_method == "OPTIONS":
            return success_response()
        
        else:
            return error_response(f"Method {http_method} not allowed", 405)
    
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return server_error_response(str(e))


def list_memberships(event: Dict[str, Any]) -> Dict[str, Any]:
    """List active memberships."""
    query_params = event.get("queryStringParameters") or {}
    status = query_params.get("status", "active")
    
    query = """
        SELECT 
            m.id, m.name, m.slug, m.description, m.status,
            m.created_at, m.updated_at,
            (
                SELECT json_agg(json_build_object(
                    'id', mp.id,
                    'name', mp.name,
                    'amount', mp.amount,
                    'currency', mp.currency,
                    'billing_period', mp.billing_period,
                    'is_default', mp.is_default
                ) ORDER BY mp.is_default DESC, mp.amount)
                FROM membership_prices mp
                WHERE mp.membership_id = m.id
            ) as prices,
            (
                SELECT COUNT(*)::int
                FROM membership_products mprod
                WHERE mprod.membership_id = m.id
            ) as product_count
        FROM memberships m
        WHERE m.status = %s
        ORDER BY m.name
    """
    
    memberships = execute_query(query, (status,))
    
    return success_response({"items": memberships})


def get_membership(event: Dict[str, Any], membership_id: str) -> Dict[str, Any]:
    """Get membership with prices and included products."""
    query = """
        SELECT 
            m.id, m.name, m.slug, m.description, m.status,
            m.created_at, m.updated_at,
            (
                SELECT json_agg(json_build_object(
                    'id', mp.id,
                    'name', mp.name,
                    'amount', mp.amount,
                    'currency', mp.currency,
                    'billing_period', mp.billing_period,
                    'is_default', mp.is_default
                ) ORDER BY mp.is_default DESC, mp.amount)
                FROM membership_prices mp
                WHERE mp.membership_id = m.id
            ) as prices,
            (
                SELECT json_agg(json_build_object(
                    'id', p.id,
                    'name', p.name,
                    'slug', p.slug,
                    'description', p.description,
                    'thumbnail_url', p.thumbnail_url
                ) ORDER BY p.name)
                FROM membership_products mprod
                JOIN products p ON p.id = mprod.product_id
                WHERE mprod.membership_id = m.id
            ) as products
        FROM memberships m
        WHERE m.id = %s
    """
    
    membership = execute_query(query, (membership_id,), fetch_one=True)
    
    if not membership:
        return not_found_response("Membership")
    
    return success_response(membership)


def create_membership(event: Dict[str, Any]) -> Dict[str, Any]:
    """Create membership (admin only)."""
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
    if not body.get("name"):
        errors.append("name is required")
    if not body.get("slug"):
        errors.append("slug is required")
    
    if errors:
        return validation_error_response(errors)
    
    # Check slug uniqueness
    existing = execute_query(
        "SELECT id FROM memberships WHERE slug = %s",
        (body["slug"],),
        fetch_one=True
    )
    if existing:
        return error_response("Membership with this slug already exists", 409)
    
    # Create membership
    query = """
        INSERT INTO memberships (name, slug, description, status)
        VALUES (%s, %s, %s, %s)
        RETURNING id, name, slug, description, status, created_at
    """
    
    membership = execute_insert(query, (
        body["name"],
        body["slug"],
        body.get("description"),
        body.get("status", "active")
    ))
    
    # Create prices
    if body.get("prices"):
        for price in body["prices"]:
            execute_insert("""
                INSERT INTO membership_prices (membership_id, name, amount, currency, billing_period, is_default)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (
                membership["id"],
                price.get("name", "Default"),
                price.get("amount", 0),
                price.get("currency", "USD"),
                price.get("billing_period", "monthly"),
                price.get("is_default", False)
            ), returning=False)
    
    # Add products
    if body.get("product_ids"):
        for product_id in body["product_ids"]:
            execute_insert("""
                INSERT INTO membership_products (membership_id, product_id)
                VALUES (%s, %s)
            """, (membership["id"], product_id), returning=False)
    
    return created_response(membership)


def update_membership(event: Dict[str, Any], membership_id: str) -> Dict[str, Any]:
    """Update membership (admin only)."""
    if not is_admin(event):
        user = get_user_from_event(event)
        if not user:
            return unauthorized_response()
        return forbidden_response("Admin privileges required")
    
    existing = execute_query(
        "SELECT id FROM memberships WHERE id = %s",
        (membership_id,),
        fetch_one=True
    )
    if not existing:
        return not_found_response("Membership")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    updates = []
    params = []
    
    if "name" in body:
        updates.append("name = %s")
        params.append(body["name"])
    if "slug" in body:
        slug_check = execute_query(
            "SELECT id FROM memberships WHERE slug = %s AND id != %s",
            (body["slug"], membership_id),
            fetch_one=True
        )
        if slug_check:
            return error_response("Membership with this slug already exists", 409)
        updates.append("slug = %s")
        params.append(body["slug"])
    if "description" in body:
        updates.append("description = %s")
        params.append(body["description"])
    if "status" in body:
        updates.append("status = %s")
        params.append(body["status"])
    
    if updates:
        params.append(membership_id)
        execute_update(f"""
            UPDATE memberships SET {", ".join(updates)}
            WHERE id = %s
        """, tuple(params), returning=False)
    
    # Update products if provided
    if "product_ids" in body:
        execute_delete(
            "DELETE FROM membership_products WHERE membership_id = %s",
            (membership_id,)
        )
        for product_id in body["product_ids"]:
            execute_insert("""
                INSERT INTO membership_products (membership_id, product_id)
                VALUES (%s, %s)
            """, (membership_id, product_id), returning=False)
    
    return get_membership(event, membership_id)

