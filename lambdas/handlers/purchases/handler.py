"""
Purchases API Lambda Handler

Endpoints:
- POST /purchases - Create a purchase (authenticated)
- GET /purchases/{id} - Get purchase details (authenticated, own purchase)
- GET /admin/purchases - List all purchases (admin only)
"""

import json
import logging
from typing import Any, Dict
from decimal import Decimal
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.db import execute_query, execute_insert, execute_update
from shared.auth import get_user_from_event, get_user_id, is_admin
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
        # Admin endpoint
        if "/admin/purchases" in path and http_method == "GET":
            return list_purchases_admin(event)
        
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
        
        product = execute_query(
            "SELECT name FROM products WHERE id = %s",
            (body["product_id"],),
            fetch_one=True
        )
        item_name = product["name"] if product else "Product"
    
    elif body.get("membership_id"):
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
        
        membership = execute_query(
            "SELECT name FROM memberships WHERE id = %s",
            (body["membership_id"],),
            fetch_one=True
        )
        item_name = membership["name"] if membership else "Membership"
    
    # Apply coupon if provided
    coupon_id = None
    discount = Decimal("0")
    
    if body.get("coupon_code"):
        coupon = execute_query("""
            SELECT id, discount_type, discount_value, applies_to_products, applies_to_memberships
            FROM coupons
            WHERE code = %s AND is_active = true
              AND (valid_from IS NULL OR valid_from <= NOW())
              AND (valid_until IS NULL OR valid_until >= NOW())
              AND (max_uses IS NULL OR current_uses < max_uses)
        """, (body["coupon_code"].upper(),), fetch_one=True)
        
        if coupon:
            # Check if coupon applies
            applies = False
            if body.get("product_id") and coupon["applies_to_products"]:
                applies = True
            if body.get("membership_id") and coupon["applies_to_memberships"]:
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
    
    # Create purchase record
    query = """
        INSERT INTO purchases (
            user_id, product_id, membership_id, coupon_id,
            amount, discount_amount, final_amount,
            status, payment_info
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id, user_id, product_id, membership_id, coupon_id,
                  amount, discount_amount, final_amount, status, created_at
    """
    
    purchase = execute_insert(query, (
        user_id,
        body.get("product_id"),
        body.get("membership_id"),
        coupon_id,
        amount,
        discount,
        final_amount,
        "completed",  # In real app, this would be "pending" until payment confirms
        json.dumps(body.get("payment_info", {}))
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
            "annual": "1 year",
            "lifetime": "100 years"
        }
        interval = interval_map.get(billing_period, "1 month")
        
        execute_insert(f"""
            INSERT INTO user_memberships (user_id, membership_id, status, expires_at)
            VALUES (%s, %s, 'active', NOW() + INTERVAL '{interval}')
        """, (user_id, body["membership_id"]), returning=False)
    
    purchase["item_name"] = item_name
    
    return created_response(purchase)


def get_purchase(event: Dict[str, Any], purchase_id: str) -> Dict[str, Any]:
    """Get purchase details (user can only see their own, admin can see all)."""
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    user_id = user.get("sub")
    admin = is_admin(event)
    
    query = """
        SELECT 
            p.id, p.user_id, p.product_id, p.membership_id,
            p.amount, p.discount_amount, p.final_amount,
            p.status, p.created_at,
            prod.name as product_name,
            m.name as membership_name,
            c.code as coupon_code
        FROM purchases p
        LEFT JOIN products prod ON prod.id = p.product_id
        LEFT JOIN memberships m ON m.id = p.membership_id
        LEFT JOIN coupons c ON c.id = p.coupon_id
        WHERE p.id = %s
    """
    
    purchase = execute_query(query, (purchase_id,), fetch_one=True)
    
    if not purchase:
        return not_found_response("Purchase")
    
    # Check ownership
    if not admin and purchase["user_id"] != user_id:
        return forbidden_response("You can only view your own purchases")
    
    return success_response(purchase)


def list_purchases_admin(event: Dict[str, Any]) -> Dict[str, Any]:
    """List all purchases (admin only)."""
    if not is_admin(event):
        user = get_user_from_event(event)
        if not user:
            return unauthorized_response()
        return forbidden_response("Admin privileges required")
    
    query_params = event.get("queryStringParameters") or {}
    
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 20)), 100)
    offset = (page - 1) * page_size
    
    # Filters
    user_id_filter = query_params.get("user_id")
    status_filter = query_params.get("status")
    
    where_clauses = []
    params = []
    
    if user_id_filter:
        where_clauses.append("p.user_id = %s")
        params.append(user_id_filter)
    if status_filter:
        where_clauses.append("p.status = %s")
        params.append(status_filter)
    
    where_sql = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""
    
    # Get total count
    count_query = f"SELECT COUNT(*) as total FROM purchases p {where_sql}"
    count_result = execute_query(count_query, tuple(params), fetch_one=True)
    total = count_result["total"] if count_result else 0
    
    # Get purchases
    query = f"""
        SELECT 
            p.id, p.user_id, p.product_id, p.membership_id,
            p.amount, p.discount_amount, p.final_amount,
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

