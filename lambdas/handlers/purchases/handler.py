"""
Purchases API Lambda Handler

Endpoints:
- POST /purchases - Create a purchase (authenticated, filtered by application_id)
- GET /purchases/{id} - Get purchase details (authenticated, own purchase)
- GET /admin/purchases - List all purchases (application admin only)

Requires x-application-id header for all requests.
"""

import json
import logging
import os
from typing import Any, Dict
from decimal import Decimal
from datetime import datetime
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.db import execute_query, execute_insert, execute_update
from shared.auth import get_user_from_event, get_user_id
from shared.application import get_application_id, is_application_admin
from shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response, forbidden_response,
    paginated_response, validation_error_response, server_error_response
)
from shared.stripe_utils import create_refund, cancel_subscription

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Main Lambda handler."""
    logger.info(f"Received event: {json.dumps(event)}")
    
    http_method = event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("path") or event.get("rawPath", "")
    path_params = event.get("pathParameters") or {}
    
    try:
        # Admin endpoints
        if "/admin/purchases" in path:
            if http_method == "GET":
                return list_purchases_admin(event)
            elif http_method == "POST" and "/refund" in path:
                purchase_id = path_params.get("id")
                if not purchase_id:
                    return error_response("Purchase ID required", 400)
                return refund_purchase(event, purchase_id)
        
        # User cancel endpoint
        if "/cancel" in path and http_method == "POST":
            purchase_id = path_params.get("id")
            if not purchase_id:
                return error_response("Purchase ID required", 400)
            return cancel_purchase_subscription(event, purchase_id)
        
        if http_method == "POST":
            return create_purchase(event)
        
        elif http_method == "GET":
            purchase_id = path_params.get("id")
            if purchase_id:
                return get_purchase(event, purchase_id)
            return error_response("Purchase ID required", 400)
        
        elif http_method == "OPTIONS":
            return success_response()
        
        else:
            return error_response(f"Method {http_method} not allowed", 405)
    
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return server_error_response(str(e))


def create_purchase(event: Dict[str, Any]) -> Dict[str, Any]:
    """Create a purchase (authenticated users only)."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    user_id = user.get("sub")
    user_email = user.get("email")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    errors = []
    
    # Must have either product_id or membership_id
    if not body.get("product_id") and not body.get("membership_id"):
        errors.append("Either product_id or membership_id is required")
    if body.get("product_id") and body.get("membership_id"):
        errors.append("Cannot purchase both product and membership in single transaction")
    
    if errors:
        return validation_error_response(errors)
    
    # Calculate price
    amount = Decimal("0")
    item_name = ""
    price_id = body.get("price_id")
    
    if body.get("product_id"):
        # Verify product belongs to this application
        product_check = execute_query(
            "SELECT id, name FROM products WHERE id = %s AND application_id = %s",
            (body["product_id"], application_id),
            fetch_one=True
        )
        if not product_check:
            return error_response("Product not found in this application", 404)
        
        item_name = product_check["name"]
        
        if price_id:
            price = execute_query(
                "SELECT amount, name FROM product_prices WHERE id = %s AND product_id = %s",
                (price_id, body["product_id"]),
                fetch_one=True
            )
        else:
            price = execute_query(
                "SELECT id, amount, name FROM product_prices WHERE product_id = %s AND is_default = true",
                (body["product_id"],),
                fetch_one=True
            )
        
        if not price:
            return error_response("Product price not found", 400)
        
        amount = price["amount"]
        price_id = price.get("id", price_id)
    
    elif body.get("membership_id"):
        # Verify membership belongs to this application
        membership_check = execute_query(
            "SELECT id, name FROM memberships WHERE id = %s AND application_id = %s",
            (body["membership_id"], application_id),
            fetch_one=True
        )
        if not membership_check:
            return error_response("Membership not found in this application", 404)
        
        item_name = membership_check["name"]
        
        if price_id:
            price = execute_query(
                "SELECT amount, name FROM membership_prices WHERE id = %s AND membership_id = %s",
                (price_id, body["membership_id"]),
                fetch_one=True
            )
        else:
            price = execute_query(
                "SELECT id, amount, name FROM membership_prices WHERE membership_id = %s AND is_default = true",
                (body["membership_id"],),
                fetch_one=True
            )
        
        if not price:
            return error_response("Membership price not found", 400)
        
        amount = price["amount"]
        price_id = price.get("id", price_id)
    
    # Apply coupon if provided
    coupon_id = None
    discount = Decimal("0")
    
    if body.get("coupon_code"):
        coupon = execute_query("""
            SELECT id, discount_type, discount_value, applies_to
            FROM coupons
            WHERE code = %s AND application_id = %s
              AND (valid_from IS NULL OR valid_from <= NOW())
              AND (valid_until IS NULL OR valid_until >= NOW())
              AND (max_uses IS NULL OR current_uses < max_uses)
        """, (body["coupon_code"].upper(), application_id), fetch_one=True)
        
        if coupon:
            # Check if coupon applies
            applies = False
            if body.get("product_id") and coupon["applies_to"] in ("product", "all"):
                applies = True
            if body.get("membership_id") and coupon["applies_to"] in ("membership", "all"):
                applies = True
            
            if applies:
                coupon_id = coupon["id"]
                if coupon["discount_type"] == "percentage":
                    discount = amount * (Decimal(str(coupon["discount_value"])) / 100)
                else:
                    discount = Decimal(str(coupon["discount_value"]))
                
                # Don't allow negative
                if discount > amount:
                    discount = amount
                
                # Update coupon usage
                execute_update(
                    "UPDATE coupons SET current_uses = current_uses + 1 WHERE id = %s",
                    (coupon_id,),
                    returning=False
                )
    
    final_amount = amount - discount
    
    # Determine price_type
    price_type = "product" if body.get("product_id") else "membership"
    
    # Create purchase record with application_id
    query = """
        INSERT INTO purchases (
            application_id, user_id, product_id, membership_id, 
            price_id, price_type, coupon_id,
            original_amount, discount_amount, amount_paid,
            currency, billing_email, status
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id, application_id, user_id, product_id, membership_id, coupon_id,
                  original_amount, discount_amount, amount_paid, status, created_at
    """
    
    purchase = execute_insert(query, (
        application_id,
        user_id,
        body.get("product_id"),
        body.get("membership_id"),
        price_id,
        price_type,
        coupon_id,
        amount,
        discount,
        final_amount,
        body.get("currency", "USD"),
        user_email,
        "completed"  # In real app, this would be "pending" until payment confirms
    ))
    
    # If membership purchase, create user_membership record
    if body.get("membership_id"):
        # Determine expiry based on price billing period
        billing_period_query = execute_query(
            "SELECT billing_period FROM membership_prices WHERE id = %s",
            (price_id,),
            fetch_one=True
        )
        billing_period = billing_period_query["billing_period"] if billing_period_query else "monthly"
        
        interval_map = {
            "monthly": "1 month",
            "yearly": "1 year",
            "lifetime": "100 years"
        }
        interval = interval_map.get(billing_period, "1 month")
        
        execute_insert(f"""
            INSERT INTO user_memberships (user_id, membership_id, price_id, status, expires_at)
            VALUES (%s, %s, %s, 'active', NOW() + INTERVAL '{interval}')
        """, (user_id, body["membership_id"], price_id), returning=False)
    
    purchase["item_name"] = item_name
    
    return created_response(purchase)


def get_purchase(event: Dict[str, Any], purchase_id: str) -> Dict[str, Any]:
    """Get purchase details (user can only see their own, admin can see all in app)."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    user_id = user.get("sub")
    admin = is_application_admin(event, application_id)
    
    query = """
        SELECT 
            p.id, p.application_id, p.user_id, p.product_id, p.membership_id,
            p.original_amount, p.discount_amount, p.amount_paid,
            p.status, p.created_at,
            prod.name as product_name,
            m.name as membership_name,
            c.code as coupon_code
        FROM purchases p
        LEFT JOIN products prod ON prod.id = p.product_id
        LEFT JOIN memberships m ON m.id = p.membership_id
        LEFT JOIN coupons c ON c.id = p.coupon_id
        WHERE p.id = %s AND p.application_id = %s
    """
    
    purchase = execute_query(query, (purchase_id, application_id), fetch_one=True)
    
    if not purchase:
        return not_found_response("Purchase")
    
    # Check ownership
    if not admin and purchase["user_id"] != user_id:
        return forbidden_response("You can only view your own purchases")
    
    return success_response(purchase)


def list_purchases_admin(event: Dict[str, Any]) -> Dict[str, Any]:
    """List all purchases (application admin only)."""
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
    
    # Filters - always include application_id
    where_clauses = ["p.application_id = %s"]
    params = [application_id]
    
    user_id_filter = query_params.get("user_id")
    status_filter = query_params.get("status")
    
    if user_id_filter:
        where_clauses.append("p.user_id = %s")
        params.append(user_id_filter)
    if status_filter:
        where_clauses.append("p.status = %s")
        params.append(status_filter)
    
    where_sql = "WHERE " + " AND ".join(where_clauses)
    
    # Get total count
    count_query = f"SELECT COUNT(*) as total FROM purchases p {where_sql}"
    count_result = execute_query(count_query, tuple(params), fetch_one=True)
    total = count_result["total"] if count_result else 0
    
    # Get purchases
    query = f"""
        SELECT 
            p.id, p.application_id, p.user_id, p.product_id, p.membership_id,
            p.original_amount, p.discount_amount, p.amount_paid,
            p.status, p.created_at,
            prod.name as product_name,
            m.name as membership_name,
            c.code as coupon_code
        FROM purchases p
        LEFT JOIN products prod ON prod.id = p.product_id
        LEFT JOIN memberships m ON m.id = p.membership_id
        LEFT JOIN coupons c ON c.id = p.coupon_id
        {where_sql}
        ORDER BY p.created_at DESC
        LIMIT %s OFFSET %s
    """
    params.extend([page_size, offset])
    
    purchases = execute_query(query, tuple(params))
    
    return paginated_response(purchases, total, page, page_size)


def refund_purchase(event: Dict[str, Any], purchase_id: str) -> Dict[str, Any]:
    """
    Refund a purchase (application admin only).
    POST /admin/purchases/{id}/refund
    """
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    if not is_application_admin(event, application_id):
        return forbidden_response(f"Admin privileges required for application: {application_id}")
    
    # Get purchase
    purchase = execute_query(
        """
        SELECT p.*, a.stripe_account_id 
        FROM purchases p
        JOIN applications a ON a.id = p.application_id
        WHERE p.id = %s AND p.application_id = %s
        """,
        (purchase_id, application_id),
        fetch_one=True
    )
    
    if not purchase:
        return not_found_response("Purchase")
    
    if purchase["status"] == "refunded":
        return error_response("Purchase has already been refunded", 400)
    
    if not purchase.get("stripe_payment_intent_id"):
        return error_response("No Stripe payment found for this purchase", 400)
    
    if not purchase.get("stripe_account_id"):
        return error_response("Stripe account not connected", 400)
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        body = {}
    
    # Calculate refund amount (in cents for Stripe)
    amount_cents = None
    if body.get("amount"):
        amount_cents = int(Decimal(str(body["amount"])) * 100)
    
    reason = body.get("reason", "requested_by_customer")
    valid_reasons = ["duplicate", "fraudulent", "requested_by_customer"]
    if reason not in valid_reasons:
        reason = "requested_by_customer"
    
    try:
        # Create refund in Stripe
        refund_id = create_refund(
            payment_intent_id=purchase["stripe_payment_intent_id"],
            stripe_account_id=purchase["stripe_account_id"],
            amount=amount_cents,
            reason=reason
        )
        
        # Update purchase status (will be confirmed via webhook)
        refund_amount = body.get("amount") or purchase.get("amount_paid", 0)
        execute_update(
            """
            UPDATE purchases 
            SET status = 'refund_pending', 
                stripe_refund_id = %s,
                refund_amount = %s,
                updated_at = NOW()
            WHERE id = %s
            RETURNING id
            """,
            (refund_id, refund_amount, purchase_id)
        )
        
        return success_response({
            "refund_id": refund_id,
            "status": "pending",
            "amount": float(refund_amount),
        })
    except Exception as e:
        logger.error(f"Refund error: {e}")
        return error_response(f"Refund failed: {str(e)}", 500)


def cancel_purchase_subscription(event: Dict[str, Any], purchase_id: str) -> Dict[str, Any]:
    """
    Cancel a subscription purchase.
    POST /purchases/{id}/cancel
    
    User can cancel their own subscriptions.
    Admin can cancel any subscription in their application.
    """
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    user_id = user.get("sub")
    admin = is_application_admin(event, application_id)
    
    # Get purchase
    purchase = execute_query(
        """
        SELECT p.*, a.stripe_account_id 
        FROM purchases p
        JOIN applications a ON a.id = p.application_id
        WHERE p.id = %s AND p.application_id = %s
        """,
        (purchase_id, application_id),
        fetch_one=True
    )
    
    if not purchase:
        return not_found_response("Purchase")
    
    # Check authorization
    if not admin and purchase["user_id"] != user_id:
        return forbidden_response("You can only cancel your own subscriptions")
    
    if not purchase.get("stripe_subscription_id"):
        return error_response("This is not a subscription purchase", 400)
    
    if purchase["status"] in ("cancelled", "refunded"):
        return error_response("Subscription is already cancelled", 400)
    
    if not purchase.get("stripe_account_id"):
        return error_response("Stripe account not connected", 400)
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        body = {}
    
    cancel_at_period_end = body.get("cancel_at_period_end", True)
    
    try:
        # Cancel in Stripe
        result = cancel_subscription(
            subscription_id=purchase["stripe_subscription_id"],
            stripe_account_id=purchase["stripe_account_id"],
            cancel_at_period_end=cancel_at_period_end
        )
        
        # Update purchase status
        new_status = "cancel_pending" if cancel_at_period_end else "cancelled"
        expires_at = None
        if result.get("current_period_end"):
            expires_at = datetime.utcfromtimestamp(result["current_period_end"])
        
        execute_update(
            """
            UPDATE purchases 
            SET status = %s, 
                expires_at = %s,
                cancelled_at = NOW(),
                updated_at = NOW()
            WHERE id = %s
            RETURNING id
            """,
            (new_status, expires_at, purchase_id)
        )
        
        return success_response({
            "status": new_status,
            "expires_at": expires_at.isoformat() if expires_at else None,
        })
    except Exception as e:
        logger.error(f"Cancel error: {e}")
        return error_response(f"Cancellation failed: {str(e)}", 500)
