"""
Coupons API Lambda Handler

Endpoints:
- GET /coupons/validate?code={code}&membership_id={id} - Validate coupon code (public, filtered by application_id)
- GET /admin/coupons - List all coupons (application admin only)
- GET /admin/coupons/{id} - Get single coupon (application admin only)
- POST /admin/coupons - Create coupon (application admin only)
- PUT /admin/coupons/{id} - Update coupon (application admin only)

Requires x-application-id header for all requests.
"""

import json
import logging
import os
from typing import Any, Dict, List
from datetime import datetime, timezone
from uuid import uuid4
import sys

from contentpub_shared.datastore import get_datastore
from contentpub_shared.auth import get_user_from_event, is_admin
from contentpub_shared.application import get_application_id, is_application_admin
from contentpub_shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response, forbidden_response,
    paginated_response, validation_error_response, server_error_response
)
from contentpub_shared.stripe_utils import sync_coupon_to_stripe, is_stripe_connected

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize datastore
ds = get_datastore()


def _to_datetime(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Main Lambda handler."""
    logger.info(f"Received event: {json.dumps(event)}")
    
    http_method = event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("path") or event.get("rawPath", "")
    path_params = event.get("pathParameters") or {}
    
    try:
        # Admin routes
        if "/admin/coupons" in path:
            if http_method == "GET":
                coupon_id = path_params.get("id")
                if coupon_id:
                    return get_coupon_admin(event, coupon_id)
                else:
                    return list_coupons_admin(event)
            elif http_method == "POST":
                return create_coupon(event)
            elif http_method == "PUT":
                coupon_id = path_params.get("id")
                if not coupon_id:
                    return error_response("Coupon ID required", 400)
                return update_coupon(event, coupon_id)
        
        # Public validate route: GET /coupons/validate
        elif "/coupons/validate" in path and http_method == "GET":
            query_params = event.get("queryStringParameters") or {}
            code = query_params.get("code")
            if code:
                return validate_coupon(event, code)
            return error_response("Coupon code required in query parameter", 400)
        
        elif http_method == "OPTIONS":
            return success_response()
        
        else:
            return error_response(f"Method {http_method} not allowed", 405)
    
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return server_error_response(str(e))


def validate_coupon(event: Dict[str, Any], code: str) -> Dict[str, Any]:
    """Validate a coupon code against a specific membership."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    # Require membership_id query parameter
    query_params = event.get("queryStringParameters") or {}
    membership_id = query_params.get("membership_id")
    
    if not membership_id:
        return error_response("membership_id query parameter is required", 400)
    
    coupon = ds.get_coupon_by_code(application_id, code.upper())
    
    if not coupon:
        return error_response("Invalid coupon code for this membership", 400)
    
    # Check validity (use timezone-aware datetime)
    now = datetime.now(timezone.utc)
    
    valid_from_dt = _to_datetime(coupon.get("valid_from"))
    valid_until_dt = _to_datetime(coupon.get("valid_until"))
    
    if valid_from_dt and valid_from_dt > now:
        return error_response("Coupon is not yet valid", 400)
    
    if valid_until_dt and valid_until_dt < now:
        return error_response("Coupon has expired", 400)
    
    if coupon["max_uses"] and coupon["current_uses"] >= coupon["max_uses"]:
        return error_response("Coupon usage limit reached", 400)
    
    # Ensure coupon applies to membership
    membership_ids = coupon.get("membership_ids") or []
    applies_all = coupon.get("applies_to", "all") == "all"
    applies_membership = coupon.get("applies_to") == "membership" and membership_id in membership_ids
    if not (applies_all or applies_membership):
        return error_response("Invalid coupon code for this membership", 400)
    
    # Return valid coupon info with duration and billing period details
    return success_response({
        "valid": True,
        "code": coupon["code"],
        "discount_type": coupon["discount_type"],
        "discount_value": float(coupon["discount_value"]),
        "duration_type": coupon.get("duration_type", "once"),
        "duration_months": coupon.get("duration_months"),
        "billing_period": coupon.get("billing_period"),
        "applies_to": coupon["applies_to"],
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
    
    filters = {}
    status = query_params.get("status")
    if status:
        filters["status"] = status
    
    coupons, total = ds.list_coupons(application_id, filters=filters, limit=page_size, offset=offset)
    return paginated_response(coupons, total, page, page_size)


def get_coupon_admin(event: Dict[str, Any], coupon_id: str) -> Dict[str, Any]:
    """Get a single coupon by ID (application admin only)."""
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
    
    coupon = ds.get_coupon(coupon_id)
    if coupon and coupon.get("application_id") != application_id:
        coupon = None
    
    if not coupon:
        return not_found_response(f"Coupon {coupon_id} not found")
    
    return success_response(coupon)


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
    
    # Validate duration
    duration_type = body.get("duration_type", "once")
    duration_months = body.get("duration_months")
    
    valid_durations = ["once", "repeating", "forever"]
    if duration_type not in valid_durations:
        errors.append(f"duration_type must be one of: {', '.join(valid_durations)}")
    
    if duration_type == "repeating" and not duration_months:
        errors.append("duration_months is required when duration_type is 'repeating'")
    
    if duration_type == "repeating" and duration_months and duration_months <= 0:
        errors.append("duration_months must be greater than 0")
    
    # Validate billing_period
    billing_period = body.get("billing_period")
    if billing_period:
        valid_billing_periods = ["monthly", "annual", "lifetime"]
        if billing_period not in valid_billing_periods:
            errors.append(f"billing_period must be one of: {', '.join(valid_billing_periods)}")
    
    # Validate membership_ids if provided
    if "membership_ids" in body:
        membership_ids = body.get("membership_ids", [])
        if not isinstance(membership_ids, list):
            errors.append("membership_ids must be an array")
        else:
            # Validate UUIDs
            from uuid import UUID
            for mid in membership_ids:
                try:
                    UUID(str(mid))
                except (ValueError, AttributeError):
                    errors.append(f"Invalid UUID in membership_ids: {mid}")
                    break
    
    if errors:
        return validation_error_response(errors)
    
    # Check code uniqueness within application
    existing = ds.get_coupon_by_code(application_id, body["code"].upper())
    if existing:
        return error_response("Coupon code already exists in this application", 409)
    
    coupon_payload = {
        "id": str(uuid4()),
        "application_id": application_id,
        "code": body["code"].upper(),
        "discount_type": body["discount_type"],
        "discount_value": body["discount_value"],
        "max_uses": body.get("max_uses"),
        "current_uses": 0,
        "valid_from": body.get("valid_from"),
        "valid_until": body.get("valid_until"),
        "applies_to": body.get("applies_to", "all"),
        "product_id": body.get("product_id"),
        "status": body.get("status", "draft"),
        "duration_type": duration_type,
        "duration_months": duration_months,
        "billing_period": billing_period,
        "membership_ids": body.get("membership_ids", [])
    }
    
    coupon = ds.create_coupon(coupon_payload)
    
    # Sync to Stripe if created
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
    
    existing = ds.get_coupon(coupon_id)
    if not existing or existing.get("application_id") != application_id:
        return not_found_response("Coupon")
    if not existing:
        return not_found_response("Coupon")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    updates = []
    params = []
    
    updates: Dict[str, Any] = {}
    
    if "code" in body:
        code_check = ds.get_coupon_by_code(application_id, body["code"].upper())
        if code_check and code_check.get("id") != coupon_id:
            return error_response("Coupon code already exists in this application", 409)
        updates["code"] = body["code"].upper()
    if "discount_type" in body:
        updates["discount_type"] = body["discount_type"]
    if "discount_value" in body:
        updates["discount_value"] = body["discount_value"]
    if "max_uses" in body:
        updates["max_uses"] = body["max_uses"]
    if "valid_from" in body:
        updates["valid_from"] = body["valid_from"]
    if "valid_until" in body:
        updates["valid_until"] = body["valid_until"]
    if "applies_to" in body:
        updates["applies_to"] = body["applies_to"]
    if "product_id" in body:
        updates["product_id"] = body["product_id"]
    if "status" in body:
        valid_statuses = ["draft", "published", "archived"]
        if body["status"] not in valid_statuses:
            return validation_error_response([f"status must be one of: {', '.join(valid_statuses)}"])
        updates["status"] = body["status"]
    if "duration_type" in body:
        valid_durations = ["once", "repeating", "forever"]
        if body["duration_type"] not in valid_durations:
            return validation_error_response([f"duration_type must be one of: {', '.join(valid_durations)}"])
        updates["duration_type"] = body["duration_type"]
        if body["duration_type"] == "repeating":
            if "duration_months" not in body or not body.get("duration_months"):
                return validation_error_response(["duration_months is required when duration_type is 'repeating'"])
            if body.get("duration_months", 0) <= 0:
                return validation_error_response(["duration_months must be greater than 0"])
    if "duration_months" in body:
        updates["duration_months"] = body["duration_months"]
    if "billing_period" in body:
        billing_period = body["billing_period"]
        if billing_period:
            valid_billing_periods = ["monthly", "annual", "lifetime"]
            if billing_period not in valid_billing_periods:
                return validation_error_response([f"billing_period must be one of: {', '.join(valid_billing_periods)}"])
        updates["billing_period"] = billing_period
    
    # Validate membership_ids if provided (done before updates to catch errors early)
    if "membership_ids" in body:
        membership_ids = body.get("membership_ids", [])
        if not isinstance(membership_ids, list):
            return validation_error_response(["membership_ids must be an array"])
        else:
            # Validate UUIDs
            from uuid import UUID
            for mid in membership_ids:
                try:
                    UUID(str(mid))
                except (ValueError, AttributeError):
                    return validation_error_response([f"Invalid UUID in membership_ids: {mid}"])
    
    if not updates and "membership_ids" not in body:
        return error_response("No fields to update")
    
    if "membership_ids" in body:
        updates["membership_ids"] = body.get("membership_ids", [])
        
    coupon = ds.update_coupon(coupon_id, updates)
    
    # Sync to Stripe on any update
    if coupon:
        _sync_coupon_to_stripe_if_connected(coupon_id, application_id)
    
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
        application = ds.get_application(application_id)
        
        if not application or not is_stripe_connected(application):
            logger.info(f"Stripe not connected for app {application_id}, skipping coupon sync")
            return
        
        stripe_account_id = application["stripe_account_id"]
        
        # Get coupon with current Stripe info
        coupon = ds.get_coupon(coupon_id)
        
        if not coupon:
            logger.error(f"Coupon {coupon_id} not found for sync")
            return
        
        # Sync coupon to Stripe
        stripe_coupon_id, stripe_promo_id, is_new = sync_coupon_to_stripe(
            coupon, stripe_account_id
        )
        
        # Update coupon with Stripe IDs if new
        if is_new:
            ds.update_coupon(coupon_id, {
                "stripe_coupon_id": stripe_coupon_id,
                "stripe_promotion_code_id": stripe_promo_id
            })
        
        logger.info(f"Synced coupon {coupon_id} to Stripe")
    except Exception as e:
        logger.error(f"Error syncing coupon to Stripe: {e}")
