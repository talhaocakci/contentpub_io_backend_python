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

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.db import execute_query, execute_insert, execute_update, execute_delete, execute_many
from shared.auth import get_user_from_event, is_admin
from shared.application import get_application_id, is_application_admin
from shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response, forbidden_response,
    paginated_response, validation_error_response, server_error_response
)
from shared.stripe_utils import (
    sync_membership_to_stripe, sync_membership_price_to_stripe, is_stripe_connected,
    archive_stripe_price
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
    Also updates DynamoDB with content access map.
    
    Returns only memberships that the user has purchased and are currently active.
    Each membership includes all products that it grants access to.
    
    Endpoint: GET /user/memberships (authenticated, no application_id header needed)
    """
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    user_id = user.get("sub")
    
    logger.info(f"Getting active memberships for user: {user_id}")
    
    # Query active membership purchases with all included products AND their contents
    # Use DISTINCT ON to get only the latest purchase for each membership
    query = """
        SELECT DISTINCT ON (pur.membership_id)
            pur.id as purchase_id,
            pur.membership_id,
            pur.expires_at,
            pur.created_at as purchased_at,
            pur.status,
            pur.billing_period,
            m.name,
            m.slug,
            m.description,
            m.application_id,
            a.name as application_name,
            a.slug as application_slug,
            (
                SELECT json_agg(json_build_object(
                    'id', p.id,
                    'name', p.name,
                    'slug', p.slug,
                    'description', p.description,
                    'thumbnail_url', p.thumbnail_url,
                    'status', p.status,
                    'content_ids', (
                        SELECT json_agg(pc.content_id)
                        FROM product_contents pc
                        WHERE pc.product_id = p.id
                    )
                ) ORDER BY mp.order_index, p.name)
                FROM membership_products mp
                JOIN products p ON p.id = mp.product_id
                WHERE mp.membership_id = pur.membership_id
            ) as products
        FROM purchases pur
        JOIN memberships m ON m.id = pur.membership_id
        JOIN applications a ON a.id = m.application_id
        WHERE pur.user_id = %s
          AND pur.membership_id IS NOT NULL
          AND pur.status = 'completed'
          AND (pur.expires_at IS NULL OR pur.expires_at > NOW())
        ORDER BY pur.membership_id, pur.created_at DESC
    """
    
    results = execute_query(query, (user_id,))
    
    from datetime import datetime, timezone
    
    memberships = []
    content_access_map = {}  # {content_id: furthest_expiry}
    
    for row in results:
        membership_expiry = row.get("expires_at")
        expiry_str = "lifetime" if not membership_expiry else membership_expiry.isoformat()
        
        membership = {
            "id": str(row.get("membership_id")),
            "name": row.get("name"),
            "slug": row.get("slug"),
            "description": row.get("description"),
            "application_id": str(row.get("application_id")),
            "application_name": row.get("application_name"),
            "application_slug": row.get("application_slug"),
            "purchased_at": row.get("purchased_at").isoformat() if row.get("purchased_at") else None,
            "expires_at": membership_expiry.isoformat() if membership_expiry else None,
            "billing_period": row.get("billing_period"),
            "products": row.get("products") or []
        }
        
        # Calculate days remaining for expiring memberships
        if membership_expiry:
            now = datetime.now(timezone.utc)
            if membership_expiry.tzinfo is None:
                membership_expiry = membership_expiry.replace(tzinfo=timezone.utc)
            
            days_remaining = (membership_expiry - now).days
            membership["days_remaining"] = max(0, days_remaining)
            
            if days_remaining < 0:
                membership["status"] = "expired"
            elif days_remaining <= 7:
                membership["status"] = "expiring_soon"
            else:
                membership["status"] = "active"
        else:
            membership["days_remaining"] = None
            membership["status"] = "active"
        
        # Build content access map from products
        products = row.get("products") or []
        for product in products:
            content_ids = product.get("content_ids") or []
            for content_id in content_ids:
                content_id_str = str(content_id)
                
                # Keep the furthest expiry for each content
                if content_id_str not in content_access_map:
                    content_access_map[content_id_str] = expiry_str
                else:
                    existing_expiry = content_access_map[content_id_str]
                    
                    # Lifetime always wins
                    if expiry_str == "lifetime":
                        content_access_map[content_id_str] = "lifetime"
                    elif existing_expiry != "lifetime":
                        # Compare dates, keep furthest
                        try:
                            existing_date = datetime.fromisoformat(existing_expiry.replace('Z', '+00:00'))
                            new_date = datetime.fromisoformat(expiry_str.replace('Z', '+00:00'))
                            if new_date > existing_date:
                                content_access_map[content_id_str] = expiry_str
                        except (ValueError, AttributeError):
                            pass
        
        memberships.append(membership)
    
    # Update DynamoDB with content access map
    from shared.content_access import update_user_content_access, delete_user_content_access
    
    if content_access_map:
        logger.info(f"Updating DynamoDB with {len(content_access_map)} content access entries")
        update_user_content_access(user_id, content_access_map)
    else:
        # No active memberships - delete entry
        delete_user_content_access(user_id)
        logger.info("No active memberships, deleted DynamoDB entry")
    
    logger.info(f"Found {len(memberships)} active memberships for user {user_id}")
    
    return success_response({
        "memberships": memberships,
        "total": len(memberships),
        "content_access_count": len(content_access_map)
    })


def list_memberships(event: Dict[str, Any]) -> Dict[str, Any]:
    """List memberships, filtered by application_id and status based on user role."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    query_params = event.get("queryStringParameters") or {}
    
    # Debug: Log authorizer info
    from shared.auth import get_user_id
    user_id = get_user_id(event)
    logger.info(f"list_memberships: user_id={user_id}, application_id={application_id}")
    
    # Check if user is an admin for THIS application (not global admin)
    admin_user = is_application_admin(event, application_id)
    logger.info(f"list_memberships: is_application_admin={admin_user}")
    
    # Build WHERE clause based on user type
    where_clauses = ["m.application_id = %s"]
    params = [application_id]
    
    if admin_user:
        # Application admin: use status filter if provided, otherwise show all
        status = query_params.get("status")
        if status:
            where_clauses.append("m.status = %s")
            params.append(status)
    else:
        # Regular user: always filter by published
        where_clauses.append("m.status = %s")
        params.append("published")
    
    where_clause = "WHERE " + " AND ".join(where_clauses)
    
    query = f"""
        SELECT 
            m.id, m.name, m.slug, m.description, m.status, m.application_id,
            m.stripe_product_id,
            m.created_at, m.updated_at,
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
                SELECT COUNT(*)::int
                FROM membership_products mprod
                WHERE mprod.membership_id = m.id
            ) as product_count
        FROM memberships m
        {where_clause}
        ORDER BY m.name
    """
    
    memberships = execute_query(query, tuple(params))
    
    return success_response({"items": memberships})


def get_membership(event: Dict[str, Any], membership_id: str) -> Dict[str, Any]:
    """Get membership with prices and included products."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    query = """
        SELECT 
            m.id, m.name, m.slug, m.description, m.status, m.application_id,
            m.stripe_product_id,
            m.created_at, m.updated_at,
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
                    'id', p.id,
                    'name', p.name,
                    'slug', p.slug,
                    'description', p.description,
                    'thumbnail_url', p.thumbnail_url,
                    'order_index', mprod.order_index
                ) ORDER BY mprod.order_index)
                FROM membership_products mprod
                JOIN products p ON p.id = mprod.product_id
                WHERE mprod.membership_id = m.id
            ) as products
        FROM memberships m
        WHERE m.id = %s AND m.application_id = %s
    """
    
    membership = execute_query(query, (membership_id, application_id), fetch_one=True)
    
    if not membership:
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
    
    # Check slug uniqueness within application
    existing = execute_query(
        "SELECT id FROM memberships WHERE slug = %s AND application_id = %s",
        (body["slug"], application_id),
        fetch_one=True
    )
    if existing:
        return error_response("Membership with this slug already exists in this application", 409)
    
    # Create membership with application_id
    query = """
        INSERT INTO memberships (application_id, name, slug, description, status)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING id, application_id, name, slug, description, status, created_at
    """
    
    membership = execute_insert(query, (
        application_id,
        body["name"],
        body["slug"],
        body.get("description"),
        body.get("status", "draft")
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
    
    # Add products with order
    if body.get("product_ids"):
        _sync_membership_products(membership["id"], body["product_ids"])
    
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
    
    existing = execute_query(
        "SELECT id, status FROM memberships WHERE id = %s AND application_id = %s",
        (membership_id, application_id),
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
            "SELECT id FROM memberships WHERE slug = %s AND application_id = %s AND id != %s",
            (body["slug"], application_id, membership_id),
            fetch_one=True
        )
        if slug_check:
            return error_response("Membership with this slug already exists in this application", 409)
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
    
    # Update products if provided (delete and reinsert)
    if "product_ids" in body:
        _sync_membership_products(membership_id, body["product_ids"])
    
    # Update prices if provided (with archive logic)
    price_operations = []
    if "prices" in body:
        price_operations = _sync_membership_prices(membership_id, body["prices"])
    
    # Sync to Stripe if published or becoming published
    new_status = body.get("status")
    if new_status == "published" or (not new_status and existing.get("status") == "published"):
        stripe_operations = _sync_membership_to_stripe_if_connected(
            membership_id, application_id, price_operations
        )
        # Merge Stripe IDs into price operations
        if stripe_operations:
            for op in price_operations:
                stripe_op = stripe_operations.get(op["billing_period"])
                if stripe_op:
                    op.update(stripe_op)
    
    # Get full membership data and add price operations
    response = get_membership(event, membership_id)
    if response.get("statusCode") == 200:
        import json as json_module
        response_body = json_module.loads(response["body"])
        response_body["price_operations"] = price_operations
        response["body"] = json_module.dumps(response_body)
    
    return response


def _sync_membership_products(membership_id: str, product_ids: list) -> None:
    """
    Sync membership-product relationships by deleting all existing relations
    and reinserting the new ones with proper ordering.
    
    Args:
        membership_id: The membership UUID
        product_ids: List of product UUIDs in the desired order
    """
    # Delete all existing relations for this membership
    execute_delete("DELETE FROM membership_products WHERE membership_id = %s", (membership_id,))
    
    # Insert new relations with order_index
    if product_ids:
        for order_index, product_id in enumerate(product_ids):
            insert_query = """
                INSERT INTO membership_products (membership_id, product_id, order_index)
                VALUES (%s, %s, %s)
                ON CONFLICT (membership_id, product_id) DO UPDATE SET order_index = EXCLUDED.order_index
            """
            execute_insert(insert_query, (membership_id, product_id, order_index), returning=False)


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
    operations = []
    billing_periods = ["monthly", "annual", "lifetime"]
    
    # Build lookup of new prices by billing_period
    # Support both "yearly" and "annual" as the same billing period
    new_prices_map = {}
    for price in (prices or []):
        bp = price.get("billing_period", "monthly")
        # Normalize "yearly" to "annual" for DB consistency
        if bp == "yearly":
            bp = "annual"
        new_prices_map[bp] = price
    
    # Get existing active prices for this membership
    existing_prices = execute_query(
        """
        SELECT id, name, amount, currency, billing_period, is_default, stripe_price_id, status
        FROM membership_prices 
        WHERE membership_id = %s AND status = 'active'
        """,
        (membership_id,)
    )
    existing_map = {p["billing_period"]: p for p in existing_prices}
    
    for bp in billing_periods:
        new_price = new_prices_map.get(bp)
        existing = existing_map.get(bp)
        
        # Check if new price is empty/zero/missing
        new_amount = float(new_price.get("amount", 0)) if new_price else 0
        is_empty = new_price is None or new_amount <= 0
        
        if is_empty:
            # No price wanted for this billing period
            if existing:
                # Archive the existing price
                execute_update(
                    "UPDATE membership_prices SET status = 'archived' WHERE id = %s RETURNING id",
                    (existing["id"],)
                )
                operations.append({
                    "billing_period": bp,
                    "action": "archived",
                    "archived_price_id": str(existing["id"]),
                    "archived_stripe_price_id": existing.get("stripe_price_id")
                })
            else:
                operations.append({
                    "billing_period": bp,
                    "action": "skipped",
                    "reason": "no existing price and no new price provided"
                })
        
        elif not existing:
            # Create new price (no existing)
            result = execute_insert(
                """
                INSERT INTO membership_prices 
                (membership_id, name, amount, currency, billing_period, is_default, status)
                VALUES (%s, %s, %s, %s, %s, %s, 'active')
                RETURNING id
                """,
                (
                    membership_id,
                    new_price.get("name", bp.capitalize()),
                    new_amount,
                    new_price.get("currency", "USD"),
                    bp,
                    new_price.get("is_default", False)
                )
            )
            operations.append({
                "billing_period": bp,
                "action": "created",
                "price_id": str(result["id"])
            })
        
        elif float(existing["amount"]) != new_amount:
            # Amount changed - archive old and create new
            execute_update(
                "UPDATE membership_prices SET status = 'archived' WHERE id = %s RETURNING id",
                (existing["id"],)
            )
            
            result = execute_insert(
                """
                INSERT INTO membership_prices 
                (membership_id, name, amount, currency, billing_period, is_default, status)
                VALUES (%s, %s, %s, %s, %s, %s, 'active')
                RETURNING id
                """,
                (
                    membership_id,
                    new_price.get("name", bp.capitalize()),
                    new_amount,
                    new_price.get("currency", "USD"),
                    bp,
                    new_price.get("is_default", False)
                )
            )
            operations.append({
                "billing_period": bp,
                "action": "updated",
                "price_id": str(result["id"]),
                "archived_price_id": str(existing["id"]),
                "archived_stripe_price_id": existing.get("stripe_price_id"),
                "old_amount": float(existing["amount"]),
                "new_amount": new_amount
            })
        
        else:
            # Amount same - just update name/is_default if different
            name_changed = existing["name"] != new_price.get("name", bp.capitalize())
            default_changed = existing["is_default"] != new_price.get("is_default", False)
            
            if name_changed or default_changed:
                execute_update(
                    """
                    UPDATE membership_prices 
                    SET name = %s, is_default = %s 
                    WHERE id = %s RETURNING id
                    """,
                    (
                        new_price.get("name", bp.capitalize()),
                        new_price.get("is_default", False),
                        existing["id"]
                    )
                )
                operations.append({
                    "billing_period": bp,
                    "action": "metadata_updated",
                    "price_id": str(existing["id"]),
                    "changes": {
                        "name": new_price.get("name") if name_changed else None,
                        "is_default": new_price.get("is_default") if default_changed else None
                    }
                })
            else:
                operations.append({
                    "billing_period": bp,
                    "action": "unchanged",
                    "price_id": str(existing["id"])
                })
    
    return operations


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
    stripe_operations = {}
    
    try:
        # Get application with Stripe info
        application = execute_query(
            """
            SELECT id, stripe_account_id, stripe_onboarding_complete, stripe_mode, approval_status
            FROM applications WHERE id = %s
            """,
            (application_id,),
            fetch_one=True
        )
        
        if not application:
            logger.info(f"Application {application_id} not found, skipping sync")
            return stripe_operations
        
        stripe_mode = application.get("stripe_mode", "none")
        approval_status = application.get("approval_status", "pending")
        
        # Check if payments are enabled
        if stripe_mode == "none":
            logger.info(f"Stripe not enabled for app {application_id}, skipping sync")
            return stripe_operations
        
        if approval_status not in ("approved", "auto_approved"):
            logger.info(f"App {application_id} not approved (status={approval_status}), skipping sync")
            return stripe_operations
        
        # Determine Stripe account ID based on mode
        if stripe_mode == "connect":
            if not is_stripe_connected(application):
                logger.info(f"Stripe Connect not complete for app {application_id}, skipping sync")
                return stripe_operations
            stripe_account_id = application["stripe_account_id"]
        else:
            # Platform mode - use None (platform's own account)
            stripe_account_id = None
        
        # Get membership with current Stripe info
        membership = execute_query(
            """
            SELECT id, name, slug, description, application_id, stripe_product_id
            FROM memberships WHERE id = %s
            """,
            (membership_id,),
            fetch_one=True
        )
        
        if not membership:
            logger.error(f"Membership {membership_id} not found for sync")
            return stripe_operations
        
        # Sync membership to Stripe (as a Product)
        stripe_product_id, is_new = sync_membership_to_stripe(membership, stripe_account_id)
        
        # Update membership with Stripe ID if new
        if is_new:
            execute_update(
                "UPDATE memberships SET stripe_product_id = %s WHERE id = %s RETURNING id",
                (stripe_product_id, membership_id)
            )
        
        # Process price operations - archive Stripe prices where needed
        if price_operations:
            for op in price_operations:
                bp = op["billing_period"]
                action = op["action"]
                
                # Archive old Stripe price if we archived or updated a price
                if action in ("archived", "updated"):
                    old_stripe_id = op.get("archived_stripe_price_id")
                    if old_stripe_id:
                        try:
                            archive_stripe_price(old_stripe_id, stripe_account_id)
                            stripe_operations[bp] = stripe_operations.get(bp, {})
                            stripe_operations[bp]["archived_on_stripe"] = True
                        except Exception as e:
                            logger.error(f"Failed to archive Stripe price {old_stripe_id}: {e}")
                            stripe_operations[bp] = stripe_operations.get(bp, {})
                            stripe_operations[bp]["archive_error"] = str(e)
        
        # Sync all ACTIVE prices to Stripe
        prices = execute_query(
            """
            SELECT id, name, amount, currency, billing_period, is_default, stripe_price_id
            FROM membership_prices 
            WHERE membership_id = %s AND status = 'active'
            """,
            (membership_id,)
        )
        
        for price in prices:
            bp = price["billing_period"]
            try:
                stripe_price_id, price_is_new = sync_membership_price_to_stripe(
                    price, stripe_product_id, stripe_account_id
                )
                
                if price_is_new or stripe_price_id != price.get("stripe_price_id"):
                    execute_update(
                        "UPDATE membership_prices SET stripe_price_id = %s WHERE id = %s RETURNING id",
                        (stripe_price_id, price["id"])
                    )
                
                stripe_operations[bp] = stripe_operations.get(bp, {})
                stripe_operations[bp]["stripe_price_id"] = stripe_price_id
                stripe_operations[bp]["stripe_created"] = price_is_new
                
            except Exception as e:
                logger.error(f"Failed to sync price {price['id']}: {e}")
                stripe_operations[bp] = stripe_operations.get(bp, {})
                stripe_operations[bp]["sync_error"] = str(e)
        
        logger.info(f"Synced membership {membership_id} to Stripe")
        return stripe_operations
        
    except Exception as e:
        logger.error(f"Error syncing membership to Stripe: {e}")
        return stripe_operations
