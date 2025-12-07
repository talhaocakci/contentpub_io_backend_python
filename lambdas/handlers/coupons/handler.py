"""
Coupons API Lambda Handler

Endpoints:
- GET /coupons/{code} - Validate coupon code (public)
- POST /coupons - Create coupon (admin only)
- PUT /coupons/{id} - Update coupon (admin only)
- GET /admin/coupons - List all coupons (admin only)
"""

import json
import logging
from typing import Any, Dict
from datetime import datetime
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.db import execute_query, execute_insert, execute_update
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
    path = event.get("path") or event.get("rawPath", "")
    path_params = event.get("pathParameters") or {}
    
    try:
        # Check if this is an admin list request
        if "/admin/coupons" in path and http_method == "GET":
            return list_coupons_admin(event)
        
        if http_method == "GET":
            code = path_params.get("code") or path_params.get("id")
            if code:
                return validate_coupon(event, code)
            return error_response("Coupon code required", 400)
        
        elif http_method == "POST":
            return create_coupon(event)
        
        elif http_method == "PUT":
            coupon_id = path_params.get("id")
            if not coupon_id:
                return error_response("Coupon ID required", 400)
            return update_coupon(event, coupon_id)
        
        elif http_method == "OPTIONS":
            return success_response()
        
        else:
            return error_response(f"Method {http_method} not allowed", 405)
    
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return server_error_response(str(e))


def validate_coupon(event: Dict[str, Any], code: str) -> Dict[str, Any]:
    """Validate a coupon code and return details if valid."""
    query = """
        SELECT 
            id, code, discount_type, discount_value, 
            max_uses, current_uses, valid_from, valid_until,
            applies_to_products, applies_to_memberships,
            is_active
        FROM coupons
        WHERE code = %s
    """
    
    coupon = execute_query(query, (code.upper(),), fetch_one=True)
    
    if not coupon:
        return not_found_response("Coupon")
    
    # Check validity
    now = datetime.utcnow()
    
    if not coupon["is_active"]:
        return error_response("Coupon is not active", 400)
    
    if coupon["valid_from"] and coupon["valid_from"] > now:
        return error_response("Coupon is not yet valid", 400)
    
    if coupon["valid_until"] and coupon["valid_until"] < now:
        return error_response("Coupon has expired", 400)
    
    if coupon["max_uses"] and coupon["current_uses"] >= coupon["max_uses"]:
        return error_response("Coupon usage limit reached", 400)
    
    # Return valid coupon info (hide sensitive fields)
    return success_response({
        "code": coupon["code"],
        "discount_type": coupon["discount_type"],
        "discount_value": coupon["discount_value"],
        "applies_to_products": coupon["applies_to_products"],
        "applies_to_memberships": coupon["applies_to_memberships"],
        "valid": True
    })


def list_coupons_admin(event: Dict[str, Any]) -> Dict[str, Any]:
    """List all coupons (admin only)."""
    if not is_admin(event):
        user = get_user_from_event(event)
        if not user:
            return unauthorized_response()
        return forbidden_response("Admin privileges required")
    
    query_params = event.get("queryStringParameters") or {}
    
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 20)), 100)
    offset = (page - 1) * page_size
    
    # Get total count
    count_result = execute_query("SELECT COUNT(*) as total FROM coupons", fetch_one=True)
    total = count_result["total"] if count_result else 0
    
    query = """
        SELECT 
            id, code, discount_type, discount_value,
            max_uses, current_uses, valid_from, valid_until,
            applies_to_products, applies_to_memberships,
            is_active, created_at, updated_at
        FROM coupons
        ORDER BY created_at DESC
        LIMIT %s OFFSET %s
    """
    
    coupons = execute_query(query, (page_size, offset))
    
    return paginated_response(coupons, total, page, page_size)


def create_coupon(event: Dict[str, Any]) -> Dict[str, Any]:
    """Create a coupon (admin only)."""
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
    if not body.get("code"):
        errors.append("code is required")
    if not body.get("discount_type"):
        errors.append("discount_type is required")
    if body.get("discount_value") is None:
        errors.append("discount_value is required")
    
    valid_types = ["percentage", "fixed"]
    if body.get("discount_type") and body["discount_type"] not in valid_types:
        errors.append(f"discount_type must be one of: {', '.join(valid_types)}")
    
    if errors:
        return validation_error_response(errors)
    
    # Check code uniqueness
    existing = execute_query(
        "SELECT id FROM coupons WHERE code = %s",
        (body["code"].upper(),),
        fetch_one=True
    )
    if existing:
        return error_response("Coupon code already exists", 409)
    
    query = """
        INSERT INTO coupons (
            code, discount_type, discount_value,
            max_uses, valid_from, valid_until,
            applies_to_products, applies_to_memberships, is_active
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id, code, discount_type, discount_value,
                  max_uses, current_uses, valid_from, valid_until,
                  applies_to_products, applies_to_memberships, is_active, created_at
    """
    
    coupon = execute_insert(query, (
        body["code"].upper(),
        body["discount_type"],
        body["discount_value"],
        body.get("max_uses"),
        body.get("valid_from"),
        body.get("valid_until"),
        body.get("applies_to_products", True),
        body.get("applies_to_memberships", True),
        body.get("is_active", True)
    ))
    
    return created_response(coupon)


def update_coupon(event: Dict[str, Any], coupon_id: str) -> Dict[str, Any]:
    """Update a coupon (admin only)."""
    if not is_admin(event):
        user = get_user_from_event(event)
        if not user:
            return unauthorized_response()
        return forbidden_response("Admin privileges required")
    
    existing = execute_query(
        "SELECT id FROM coupons WHERE id = %s",
        (coupon_id,),
        fetch_one=True
    )
    if not existing:
        return not_found_response("Coupon")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    updates = []
    params = []
    
    if "code" in body:
        code_check = execute_query(
            "SELECT id FROM coupons WHERE code = %s AND id != %s",
            (body["code"].upper(), coupon_id),
            fetch_one=True
        )
        if code_check:
            return error_response("Coupon code already exists", 409)
        updates.append("code = %s")
        params.append(body["code"].upper())
    if "discount_type" in body:
        updates.append("discount_type = %s")
        params.append(body["discount_type"])
    if "discount_value" in body:
        updates.append("discount_value = %s")
        params.append(body["discount_value"])
    if "max_uses" in body:
        updates.append("max_uses = %s")
        params.append(body["max_uses"])
    if "valid_from" in body:
        updates.append("valid_from = %s")
        params.append(body["valid_from"])
    if "valid_until" in body:
        updates.append("valid_until = %s")
        params.append(body["valid_until"])
    if "applies_to_products" in body:
        updates.append("applies_to_products = %s")
        params.append(body["applies_to_products"])
    if "applies_to_memberships" in body:
        updates.append("applies_to_memberships = %s")
        params.append(body["applies_to_memberships"])
    if "is_active" in body:
        updates.append("is_active = %s")
        params.append(body["is_active"])
    
    if not updates:
        return error_response("No fields to update")
    
    params.append(coupon_id)
    
    query = f"""
        UPDATE coupons SET {", ".join(updates)}
        WHERE id = %s
        RETURNING id, code, discount_type, discount_value,
                  max_uses, current_uses, valid_from, valid_until,
                  applies_to_products, applies_to_memberships, is_active, created_at, updated_at
    """
    
    coupon = execute_update(query, tuple(params))
    
    return success_response(coupon)

