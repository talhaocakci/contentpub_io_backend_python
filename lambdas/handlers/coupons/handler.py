"""
Coupons API Lambda Handler

Endpoints:
- GET /coupons/{code} - Validate coupon code (public, filtered by application_id)
- POST /admin/coupons - Create coupon (application admin only)
- PUT /admin/coupons/{id} - Update coupon (application admin only)
- GET /admin/coupons - List all coupons (application admin only)

Requires x-application-id header for all requests.
"""

import json
import logging
import os
from typing import Any, Dict
from datetime import datetime
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.db import execute_query, execute_insert, execute_update
from shared.auth import get_user_from_event, is_admin
from shared.application import get_application_id, is_application_admin
from shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response, forbidden_response,
    paginated_response, validation_error_response, server_error_response
)
from shared.stripe_utils import sync_coupon_to_stripe, is_stripe_connected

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
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    # Regular users can only see published coupons
    query = """
        SELECT 
            id, code, discount_type, discount_value, 
            max_uses, current_uses, valid_from, valid_until,
            applies_to, product_id, membership_id, application_id, status
        FROM coupons
        WHERE code = %s AND application_id = %s AND status = 'published'
    """
    
    coupon = execute_query(query, (code.upper(), application_id), fetch_one=True)
    
    if not coupon:
        return not_found_response("Coupon")
    
    # Check validity
    now = datetime.utcnow()
    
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
        "applies_to": coupon["applies_to"],
        "valid": True
    })


def list_coupons_admin(event: Dict[str, Any]) -> Dict[str, Any]:
    """List all coupons (application admin only)."""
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
    
    query_params = event.get("queryStringParameters") or {}
    
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 20)), 100)
    offset = (page - 1) * page_size
    
    # Build WHERE clause with optional status filter
    where_clauses = ["application_id = %s"]
    params = [application_id]
    
    # Admin: use status filter if provided, otherwise show all
    status = query_params.get("status")
    if status:
        where_clauses.append("status = %s")
        params.append(status)
    
    where_sql = " AND ".join(where_clauses)
    
    # Get total count
    count_result = execute_query(
        f"SELECT COUNT(*) as total FROM coupons WHERE {where_sql}",
        tuple(params),
        fetch_one=True
    )
    total = count_result["total"] if count_result else 0
    
    query = f"""
        SELECT 
            id, code, discount_type, discount_value,
            max_uses, current_uses, valid_from, valid_until,
            applies_to, product_id, membership_id, application_id,
            status, created_at
        FROM coupons
        WHERE {where_sql}
        ORDER BY created_at DESC
        LIMIT %s OFFSET %s
    """
    
    coupons = execute_query(query, tuple(params) + (page_size, offset))
    
    return paginated_response(coupons, total, page, page_size)


def create_coupon(event: Dict[str, Any]) -> Dict[str, Any]:
    """Create a coupon (application admin only)."""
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
    
    # Check code uniqueness within application
    existing = execute_query(
        "SELECT id FROM coupons WHERE code = %s AND application_id = %s",
        (body["code"].upper(), application_id),
        fetch_one=True
    )
    if existing:
        return error_response("Coupon code already exists in this application", 409)
    
    query = """
        INSERT INTO coupons (
            application_id, code, discount_type, discount_value,
            max_uses, valid_from, valid_until,
            applies_to, product_id, membership_id, status
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id, code, discount_type, discount_value,
                  max_uses, current_uses, valid_from, valid_until,
                  applies_to, product_id, membership_id, application_id, status, created_at
    """
    
    coupon = execute_insert(query, (
        application_id,
        body["code"].upper(),
        body["discount_type"],
        body["discount_value"],
        body.get("max_uses"),
        body.get("valid_from"),
        body.get("valid_until"),
        body.get("applies_to", "all"),
        body.get("product_id"),
        body.get("membership_id"),
        body.get("status", "draft")
    ))
    
    # Sync to Stripe if created as published or if valid (not expired)
    if coupon:
        _sync_coupon_to_stripe_if_connected(coupon["id"], application_id)
    
    return created_response(coupon)


def update_coupon(event: Dict[str, Any], coupon_id: str) -> Dict[str, Any]:
    """Update a coupon (application admin only)."""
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
        "SELECT id FROM coupons WHERE id = %s AND application_id = %s",
        (coupon_id, application_id),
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
            "SELECT id FROM coupons WHERE code = %s AND application_id = %s AND id != %s",
            (body["code"].upper(), application_id, coupon_id),
            fetch_one=True
        )
        if code_check:
            return error_response("Coupon code already exists in this application", 409)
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
    if "applies_to" in body:
        updates.append("applies_to = %s")
        params.append(body["applies_to"])
    if "product_id" in body:
        updates.append("product_id = %s")
        params.append(body["product_id"])
    if "membership_id" in body:
        updates.append("membership_id = %s")
        params.append(body["membership_id"])
    if "status" in body:
        valid_statuses = ["draft", "published", "archived"]
        if body["status"] not in valid_statuses:
            return validation_error_response([f"status must be one of: {', '.join(valid_statuses)}"])
        updates.append("status = %s")
        params.append(body["status"])
    
    if not updates:
        return error_response("No fields to update")
    
    params.append(coupon_id)
    
    query = f"""
        UPDATE coupons SET {", ".join(updates)}
        WHERE id = %s
        RETURNING id, code, discount_type, discount_value,
                  max_uses, current_uses, valid_from, valid_until,
                  applies_to, product_id, membership_id, application_id, status, created_at
    """
    
    coupon = execute_update(query, tuple(params))
    
    # Sync to Stripe on any update
    if coupon:
        _sync_coupon_to_stripe_if_connected(coupon["id"], application_id)
    
    return success_response(coupon)


def _sync_coupon_to_stripe_if_connected(coupon_id: str, application_id: str) -> None:
    """
    Sync a coupon to Stripe if the application has Stripe connected.
    
    Args:
        coupon_id: The coupon UUID
        application_id: The application UUID
    """
    try:
        # Get application with Stripe info
        application = execute_query(
            """
            SELECT id, stripe_account_id, stripe_onboarding_complete 
            FROM applications WHERE id = %s
            """,
            (application_id,),
            fetch_one=True
        )
        
        if not application or not is_stripe_connected(application):
            logger.info(f"Stripe not connected for app {application_id}, skipping coupon sync")
            return
        
        stripe_account_id = application["stripe_account_id"]
        
        # Get coupon with current Stripe info
        coupon = execute_query(
            """
            SELECT id, code, discount_type, discount_value, max_uses, 
                   valid_until, application_id, stripe_coupon_id, stripe_promotion_code_id
            FROM coupons WHERE id = %s
            """,
            (coupon_id,),
            fetch_one=True
        )
        
        if not coupon:
            logger.error(f"Coupon {coupon_id} not found for sync")
            return
        
        # Sync coupon to Stripe
        stripe_coupon_id, stripe_promo_id, is_new = sync_coupon_to_stripe(
            coupon, stripe_account_id
        )
        
        # Update coupon with Stripe IDs if new
        if is_new:
            execute_update(
                """
                UPDATE coupons 
                SET stripe_coupon_id = %s, stripe_promotion_code_id = %s 
                WHERE id = %s RETURNING id
                """,
                (stripe_coupon_id, stripe_promo_id, coupon_id)
            )
        
        logger.info(f"Synced coupon {coupon_id} to Stripe")
    except Exception as e:
        logger.error(f"Error syncing coupon to Stripe: {e}")
