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

from contentpub_shared.datastore import get_datastore
from contentpub_shared.auth import get_user_from_event, get_user_id
from contentpub_shared.application import get_application_id, is_application_admin
from contentpub_shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response, forbidden_response,
    paginated_response, validation_error_response, server_error_response
)
from contentpub_shared.stripe_utils import create_refund, cancel_subscription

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
        # Get product from DynamoDB
        product = ds.get_product(body["product_id"])
        if not product or product.get('application_id') != application_id:
            return error_response("Product not found in this application", 404)
        
        item_name = product["name"]
        
        # Find price in embedded prices array
        prices = product.get('prices', [])
        if price_id:
            price = next((p for p in prices if p['id'] == price_id), None)
        else:
            price = next((p for p in prices if p.get('is_default')), None)
        
        if not price:
            return error_response("Product price not found", 400)
        
        amount = Decimal(str(price["amount"]))
        price_id = price.get("id", price_id)
    
    elif body.get("membership_id"):
        # Get membership from DynamoDB
        membership = ds.get_membership(body["membership_id"])
        if not membership or membership.get('application_id') != application_id:
            return error_response("Membership not found in this application", 404)
        
        item_name = membership["name"]
        
        # Find price in embedded prices array
        prices = membership.get('prices', [])
        if price_id:
            price = next((p for p in prices if p['id'] == price_id), None)
        else:
            price = next((p for p in prices if p.get('is_default')), None)
        
        if not price:
            return error_response("Membership price not found", 400)
        
        amount = Decimal(str(price["amount"]))
        price_id = price.get("id", price_id)
    
    # Apply coupon if provided
    coupon_id = None
    discount = Decimal("0")
    
    if body.get("coupon_code"):
        # Get coupon by code from DynamoDB
        coupon = ds.get_coupon_by_code(body["coupon_code"].upper(), application_id)
        
        # Validate coupon is still valid
        if coupon:
            from datetime import datetime, timezone
            now = datetime.now(timezone.utc)
            valid = True
            
            if coupon.get('valid_from'):
                valid_from = datetime.fromisoformat(coupon['valid_from'].replace('Z', '+00:00'))
                if now < valid_from:
                    valid = False
            
            if coupon.get('valid_until'):
                valid_until = datetime.fromisoformat(coupon['valid_until'].replace('Z', '+00:00'))
                if now > valid_until:
                    valid = False
            
            max_uses = coupon.get('max_uses')
            current_uses = coupon.get('current_uses', 0)
            if max_uses and current_uses >= max_uses:
                valid = False
        
        if coupon and valid:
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
                
                # Update coupon usage in DynamoDB
                current_uses = int(coupon.get('current_uses', 0)) + 1
                ds.update_coupon(coupon_id, {'current_uses': current_uses})
    
    final_amount = amount - discount
    
    # Determine price_type
    price_type = "product" if body.get("product_id") else "membership"
    
    # Create transaction in DynamoDB (renamed from purchases)
    import uuid
    from datetime import datetime, timezone
    
    transaction_data = {
        'id': str(uuid.uuid4()),
        'application_id': application_id,
        'user_id': user_id,
        'product_id': body.get("product_id"),
        'membership_id': body.get("membership_id"),
        'price_id': price_id,
        'price_type': price_type,
        'coupon_id': coupon_id,
        'original_amount': float(amount),
        'discount_amount': float(discount),
        'amount_paid': float(final_amount),
        'currency': body.get("currency", "USD"),
        'billing_email': user_email,
        'status': "completed",
        'type': "purchase",
        'created_at': datetime.now(timezone.utc).isoformat()
    }
    
    purchase = ds.create_transaction(transaction_data)
    
    # If membership purchase, add to user's memberships array
    if body.get("membership_id"):
        # Get billing period from price
        billing_period = price.get('billing_period', 'monthly')
        
        # Calculate expiry
        from dateutil.relativedelta import relativedelta
        now = datetime.now(timezone.utc)
        if billing_period == "lifetime":
            expires_at = "lifetime"
        elif billing_period == "annual":
            expires_at = (now + relativedelta(years=1)).isoformat()
        else:  # monthly
            expires_at = (now + relativedelta(months=1)).isoformat()
        
        # Get user and update memberships
        user_data = ds.get_user(user_id)
        if user_data:
            memberships = user_data.get('memberships', [])
            new_membership = {
                'id': str(uuid.uuid4()),
                'membership_id': body["membership_id"],
                'price_id': price_id,
                'status': 'active',
                'starts_at': now.isoformat(),
                'expires_at': expires_at,
                'created_at': now.isoformat()
            }
            memberships.append(new_membership)
            ds.update_user(user_id, {'memberships': memberships})
    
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
    
    # Get transaction from DynamoDB
    purchase = ds.get_transaction(purchase_id)
    
    if not purchase or purchase.get('application_id') != application_id:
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
    
    # Get transactions from DynamoDB filtered by application
    all_purchases = ds.list_transactions_by_application(application_id)
    
    # Apply filters
    filtered_purchases = []
    for p in all_purchases:
        if p.get('type') != 'purchase':
            continue
        if user_id_filter and p.get('user_id') != user_id_filter:
            continue
        if status_filter and p.get('status') != status_filter:
            continue
        filtered_purchases.append(p)
    
    # Sort by created_at descending
    filtered_purchases.sort(key=lambda x: x.get('created_at', ''), reverse=True)
    
    # Paginate
    total = len(filtered_purchases)
    purchases = filtered_purchases[offset:offset + page_size]
    
    # Enrich with product/membership/coupon names
    for p in purchases:
        if p.get('product_id'):
            product = ds.get_product(p['product_id'])
            p['product_name'] = product.get('name') if product else None
        if p.get('membership_id'):
            membership = ds.get_membership(p['membership_id'])
            p['membership_name'] = membership.get('name') if membership else None
        if p.get('coupon_id'):
            coupon = ds.get_coupon(p['coupon_id'])
            p['coupon_code'] = coupon.get('code') if coupon else None
    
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
    
    # Get purchase from DynamoDB
    purchase = ds.get_transaction(purchase_id)
    
    if not purchase or purchase.get('application_id') != application_id:
        return not_found_response("Purchase")
    
    # Get application for stripe_account_id
    application = ds.get_application(application_id)
    if application:
        purchase['stripe_account_id'] = application.get('stripe_account_id')
    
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
        
        # Update purchase status in DynamoDB (will be confirmed via webhook)
        refund_amount = body.get("amount") or purchase.get("amount_paid", 0)
        from datetime import datetime, timezone
        ds.update_transaction(purchase_id, {
            'status': 'refund_pending',
            'stripe_refund_id': refund_id,
            'refund_amount': float(refund_amount),
            'updated_at': datetime.now(timezone.utc).isoformat()
        })
        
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
    
    # Get purchase from DynamoDB
    purchase = ds.get_transaction(purchase_id)
    
    if not purchase or purchase.get('application_id') != application_id:
        return not_found_response("Purchase")
    
    # Get application for stripe_account_id
    application = ds.get_application(application_id)
    if application:
        purchase['stripe_account_id'] = application.get('stripe_account_id')
    
    # Check authorization
    if not admin and purchase.get("user_id") != user_id:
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
        
        # Update purchase status in DynamoDB
        new_status = "cancel_pending" if cancel_at_period_end else "cancelled"
        expires_at = None
        if result.get("current_period_end"):
            from datetime import datetime, timezone
            expires_at = datetime.utcfromtimestamp(result["current_period_end"])
        
        now = datetime.now(timezone.utc)
        ds.update_transaction(purchase_id, {
            'status': new_status,
            'expires_at': expires_at.isoformat() if expires_at else None,
            'cancelled_at': now.isoformat(),
            'updated_at': now.isoformat()
        })
        
        return success_response({
            "status": new_status,
            "expires_at": expires_at.isoformat() if expires_at else None,
        })
    except Exception as e:
        logger.error(f"Cancel error: {e}")
        return error_response(f"Cancellation failed: {str(e)}", 500)
