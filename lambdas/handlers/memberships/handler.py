"""
Memberships API Lambda Handler

Endpoints:
- GET /memberships - List active memberships (filtered by application_id)
- GET /memberships/{id} - Get membership with products
- POST /admin/memberships - Create membership (application admin only)
- PUT /admin/memberships/{id} - Update membership (application admin only)

Requires x-application-id header for all requests.
"""

import json
import logging
import os
from typing import Any, Dict
import sys

from contentpub_shared.datastore import get_datastore
from contentpub_shared.auth import get_user_from_event, is_admin
from contentpub_shared.application import get_application_id, is_application_admin
from contentpub_shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response, forbidden_response,
    paginated_response, validation_error_response, server_error_response
)
from contentpub_shared.stripe_utils import (
    sync_membership_to_stripe, sync_membership_price_to_stripe, is_stripe_connected,
    archive_stripe_price
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize datastore
ds = get_datastore()


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Main Lambda handler."""
    logger.info(f"Received event: {json.dumps(event)}")
    
    http_method = event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("path") or event.get("rawPath", "")
    path_params = event.get("pathParameters") or {}
    
    try:
        # User endpoint: Get user's active memberships from purchases
        if http_method == "GET" and "/user/memberships" in path:
            return get_user_memberships(event)
        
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


def get_user_memberships(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Get user's active memberships from purchases.
    DynamoDB-only: reads embedded memberships from users table.
    Endpoint: GET /user/memberships (authenticated, no application_id header needed)
    """
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    user_id = user.get("sub")
    
    logger.info(f"Getting active memberships (DynamoDB) for user: {user_id}")
    
    user_record = ds.get_user(user_id)
    if not user_record:
        return success_response({"items": []})
    
    memberships = user_record.get("memberships", []) or []
    
    # Filter active/cancel_pending and not expired
    from datetime import datetime, timezone
            now = datetime.now(timezone.utc)
    active = []
    for m in memberships:
        status = m.get("status")
        if status not in ("active", "cancel_pending"):
            continue
        expires_at = m.get("expires_at")
        if expires_at and expires_at != "lifetime":
            try:
                if datetime.fromisoformat(expires_at.replace("Z", "+00:00")) < now:
                    continue
            except Exception:
                pass
        active.append(m)
    
    return success_response({"items": active})


def list_memberships(event: Dict[str, Any]) -> Dict[str, Any]:
    """List memberships, filtered by application_id and status based on user role."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    query_params = event.get("queryStringParameters") or {}
    
    # Debug: Log authorizer info
    from contentpub_shared.auth import get_user_id
    user_id = get_user_id(event)
    logger.info(f"list_memberships: user_id={user_id}, application_id={application_id}")
    
    # Check if user is an admin for THIS application (not global admin)
    admin_user = is_application_admin(event, application_id)
    logger.info(f"list_memberships: is_application_admin={admin_user}")
    
    # Build filters for datastore
    filters = {}
    if admin_user:
        status = query_params.get("status")
        if status:
            filters["status"] = status
    else:
        # Regular user: only published memberships
        filters["status"] = "published"
    
    limit = int(query_params.get("limit", 50))
    offset = int(query_params.get("offset", 0))
    
    memberships, total = ds.list_memberships(application_id, filters=filters, limit=limit, offset=offset)
    
    return paginated_response(memberships, total, limit, offset)


def get_membership(event: Dict[str, Any], membership_id: str) -> Dict[str, Any]:
    """Get membership with prices and included products."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    membership = ds.get_membership(membership_id)
    if not membership:
        return not_found_response("Membership")
    
    if membership.get("application_id") != application_id:
        return not_found_response("Membership")
    
    return success_response(membership)


def create_membership(event: Dict[str, Any]) -> Dict[str, Any]:
    """Create membership (application admin only)."""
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
    if not body.get("name"):
        errors.append("name is required")
    if not body.get("slug"):
        errors.append("slug is required")
    
    if errors:
        return validation_error_response(errors)
    
    # Check slug uniqueness within application via datastore
    existing, _ = ds.list_memberships(application_id, filters={"slug": body["slug"]}, limit=1, offset=0)
    if existing:
        return error_response("Membership with this slug already exists in this application", 409)
    
    # Build membership payload for DynamoDB
    membership_data = {
        "application_id": application_id,
        "name": body["name"],
        "slug": body["slug"],
        "description": body.get("description"),
        "status": body.get("status", "active"),
        "products": body.get("product_ids", []),
        "prices": body.get("prices", [])
    }
    
    membership = ds.create_membership(membership_data)
    
    return created_response(membership)


def update_membership(event: Dict[str, Any], membership_id: str) -> Dict[str, Any]:
    """Update membership (application admin only)."""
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
    
    # Fetch existing membership
    existing = ds.get_membership(membership_id)
    if not existing or existing.get("application_id") != application_id:
        return not_found_response("Membership")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    updates: Dict[str, Any] = {}
    
    if "name" in body:
        updates["name"] = body["name"]
    if "slug" in body:
        # Enforce slug uniqueness
        slug_check, _ = ds.list_memberships(
            application_id,
            filters={"slug": body["slug"]},
            limit=1,
            offset=0
        )
        if slug_check and slug_check[0].get("id") != membership_id:
            return error_response("Membership with this slug already exists in this application", 409)
        updates["slug"] = body["slug"]
    if "description" in body:
        updates["description"] = body["description"]
    if "status" in body:
        updates["status"] = body["status"]
    if "product_ids" in body:
        updates["products"] = body["product_ids"]
    if "prices" in body:
        updates["prices"] = body["prices"]
    
    if not updates:
        return error_response("No valid fields to update", 400)
    
    updated = ds.update_membership(membership_id, updates)
    return success_response(updated)


def _sync_membership_products(membership_id: str, product_ids: list) -> None:
    """
    Sync membership-product relationships by deleting all existing relations
    and reinserting the new ones with proper ordering.
    
    Args:
        membership_id: The membership UUID
        product_ids: List of product UUIDs in the desired order
    """
    # DynamoDB embeds products; relationships are handled in ds.update_membership.
    # Keep placeholder to maintain interface.
    return


def _sync_membership_prices(membership_id: str, prices: list) -> list:
    """
    Sync membership prices with archive logic.
    
    - Match prices by billing_period
    - If price is empty/zero/missing: archive existing price
    - If price amount changed: archive old, create new
    - If price amount same: update name/is_default only
    
    Args:
        membership_id: The membership UUID
        prices: List of price objects with name, amount, currency, billing_period, is_default
    
    Returns:
        List of operations performed for each billing_period
    """
    # DynamoDB embeds prices on the membership item; syncing is handled via ds.update_membership.
    return []


def _sync_membership_to_stripe_if_connected(
    membership_id: str, 
    application_id: str,
    price_operations: list = None
) -> dict:
    """
    Sync a membership and its prices to Stripe if the application has Stripe enabled.
    Supports both platform mode (no Connect account) and connect mode.
    
    Handles:
    - Creating new Stripe prices for new/updated DB prices
    - Archiving Stripe prices for archived/updated DB prices
    
    Args:
        membership_id: The membership UUID
        application_id: The application UUID
        price_operations: List of price operations from _sync_membership_prices
    
    Returns:
        Dict mapping billing_period to Stripe operation results
    """
    # Stripe sync logic is handled elsewhere; keep stub for compatibility.
    return {}
