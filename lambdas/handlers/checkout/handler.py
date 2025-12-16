"""
Checkout handler for creating Stripe Checkout sessions.
Supports both platform mode (using platform's Stripe account) and connect mode (using tenant's account).
"""
import json
import logging
import os
from decimal import Decimal
from typing import Any, Dict

import stripe

from shared.db import execute_query, execute_update
from shared.response import success_response, error_response
from shared.application import get_application_id
from shared.auth import get_user_id
from shared.fee_config import get_fee_percent, can_use_payments

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize Stripe with platform's API key
stripe.api_key = os.environ.get("STRIPE_SECRET_KEY", "")


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Main handler for checkout endpoints."""
    logger.info(f"Checkout handler: {json.dumps(event)}")
    
    http_method = event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method", "")
    
    # OPTIONS request for CORS
    if http_method == "OPTIONS":
        return success_response()
    
    if http_method == "POST":
        return create_checkout_session(event)
    
    return error_response("Method not allowed", 405)


def create_checkout_session(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Create a Stripe Checkout session for purchasing a product or membership.
    Supports both platform mode and connect mode.
    """
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Application ID required", 400)
    
    user_id = get_user_id(event)
    if not user_id:
        return error_response("Authentication required", 401)
    
    # Parse request body
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body", 400)
    
    price_id = body.get("price_id")
    membership_id = body.get("membership_id")
    success_url = body.get("success_url")
    cancel_url = body.get("cancel_url")
    coupon_code = body.get("coupon_code")
    
    # Validate required fields
    if not all([price_id, membership_id, success_url, cancel_url]):
        return error_response(
            "price_id, membership_id, success_url, and cancel_url are required", 
            400
        )
    
    # Get application with payment settings
    application = execute_query(
        """
        SELECT 
            id, name, 
            stripe_account_id, stripe_onboarding_complete,
            stripe_mode, approval_status, fee_tier,
            custom_platform_fee_percent, custom_connect_fee_percent
        FROM applications WHERE id = %s
        """,
        (application_id,),
        fetch_one=True
    )
    
    if not application:
        return error_response("Application not found", 404)
    
    # Check if payments are enabled for this application
    stripe_mode = application.get("stripe_mode", "none")
    approval_status = application.get("approval_status", "pending")
    
    if not can_use_payments(approval_status, stripe_mode):
        if approval_status == "pending":
            return error_response("Payments not enabled. Application is pending approval.", 403)
        elif approval_status == "rejected":
            return error_response("Payments not enabled. Application was rejected.", 403)
        elif approval_status == "manual_review":
            return error_response("Payments not enabled. Application is under review.", 403)
        else:
            return error_response("Payments not enabled. Please configure your Stripe settings.", 403)
    
    # Determine which Stripe account to use
    if stripe_mode == "connect":
        # Use tenant's own Stripe account
        stripe_account_id = application.get("stripe_account_id")
        if not stripe_account_id or not application.get("stripe_onboarding_complete"):
            return error_response("Stripe Connect account not configured or onboarding incomplete", 400)
        use_connected_account = True
    else:
        # Use platform's Stripe account (stripe_mode == 'platform')
        stripe_account_id = None  # Will use platform's account
        use_connected_account = False
    
    # Calculate fee percentage based on tier and mode
    fee_tier = application.get("fee_tier", "bronze")
    fee_percent = get_fee_percent(
        stripe_mode=stripe_mode,
        fee_tier=fee_tier,
        custom_platform_fee=application.get("custom_platform_fee_percent"),
        custom_connect_fee=application.get("custom_connect_fee_percent")
    )
    
    # Get price details for membership
    logger.info(f"Looking up price: price_id={price_id}, membership_id={membership_id}, application_id={application_id}")
    
    price = execute_query(
        """
        SELECT mp.*, m.name as product_name, m.stripe_product_id, m.status as membership_status
        FROM membership_prices mp
        JOIN memberships m ON m.id = mp.membership_id
        WHERE mp.id = %s AND m.id = %s AND m.application_id = %s 
        AND m.status = 'published' AND mp.status = 'active'
        """,
        (price_id, membership_id, application_id),
        fetch_one=True
    )
    
    if not price:
        # Debug: check what exists
        debug_info = execute_query(
            """
            SELECT mp.id as price_id, m.id as membership_id, m.application_id, m.status, m.name
            FROM membership_prices mp
            JOIN memberships m ON m.id = mp.membership_id
            WHERE mp.id = %s
            """,
            (price_id,),
            fetch_one=True
        )
        logger.error(f"Price not found. Debug info: {debug_info}, expected app_id: {application_id}")
        return error_response("Price not found or membership not published", 404)
    
    if not price.get("stripe_price_id"):
        return error_response("Price not synced to Stripe. Please update the product.", 400)
    
    # Get or create Stripe customer
    user = execute_query(
        "SELECT id, email, name, stripe_customer_ids FROM users WHERE id = %s",
        (user_id,),
        fetch_one=True
    )
    
    if not user:
        return error_response("User not found", 404)
    
    try:
        # Determine customer ID based on mode
        stripe_customer_ids = user.get("stripe_customer_ids") or {}
        
        if use_connected_account:
            # For connect mode, customer is on connected account
            customer_id = stripe_customer_ids.get(stripe_account_id)
            
            if not customer_id:
                customer = stripe.Customer.create(
                    stripe_account=stripe_account_id,
                    email=user.get("email"),
                    name=user.get("name"),
                    metadata={"contentpub_user_id": str(user_id)}
                )
                customer_id = customer.id
                stripe_customer_ids[stripe_account_id] = customer_id
                execute_update(
                    "UPDATE users SET stripe_customer_ids = %s WHERE id = %s RETURNING id",
                    (json.dumps(stripe_customer_ids), user_id)
                )
                logger.info(f"Created Stripe customer {customer_id} on connected account")
        else:
            # For platform mode, customer is on platform account
            customer_id = stripe_customer_ids.get("platform")
            
            if not customer_id:
                customer = stripe.Customer.create(
                    email=user.get("email"),
                    name=user.get("name"),
                    metadata={"contentpub_user_id": str(user_id)}
                )
                customer_id = customer.id
                stripe_customer_ids["platform"] = customer_id
                execute_update(
                    "UPDATE users SET stripe_customer_ids = %s WHERE id = %s RETURNING id",
                    (json.dumps(stripe_customer_ids), user_id)
                )
                logger.info(f"Created Stripe customer {customer_id} on platform account")
        
        # Build checkout session params
        billing_period = price.get("billing_period", "one_time")
        is_subscription = billing_period not in ("one_time", "lifetime")
        
        session_params = {
            "customer": customer_id,
            "line_items": [{
                "price": price["stripe_price_id"],
                "quantity": 1,
            }],
            "mode": "subscription" if is_subscription else "payment",
            "success_url": success_url,
            "cancel_url": cancel_url,
            "metadata": {
                "application_id": str(application_id),
                "user_id": str(user_id),
                "membership_id": str(membership_id),
                "price_id": str(price_id),
                "billing_period": billing_period,
                "stripe_mode": stripe_mode,
                "fee_tier": fee_tier,
                "fee_percent": str(fee_percent),
            },
        }
        
        # Add platform fee (only for Connect mode - when money goes to connected account)
        # Platform mode: platform keeps 100% (no application_fee_percent needed)
        # Connect mode: platform takes a fee from connected account's payment
        if use_connected_account and fee_percent > 0:
            fee_data = {"application_fee_percent": float(fee_percent)}
            if is_subscription:
                session_params["subscription_data"] = fee_data
            else:
                session_params["payment_intent_data"] = fee_data
        
        # Handle coupon
        if coupon_code:
            coupon = execute_query(
                """
                SELECT stripe_promotion_code_id FROM coupons 
                WHERE code = %s AND application_id = %s 
                AND (valid_until IS NULL OR valid_until > NOW())
                AND (max_uses IS NULL OR current_uses < max_uses)
                """,
                (coupon_code, application_id),
                fetch_one=True
            )
            if coupon and coupon.get("stripe_promotion_code_id"):
                session_params["discounts"] = [{"promotion_code": coupon["stripe_promotion_code_id"]}]
            else:
                session_params["allow_promotion_codes"] = True
        
        # Create checkout session
        if use_connected_account:
            session = stripe.checkout.Session.create(
                stripe_account=stripe_account_id,
                **session_params
            )
        else:
            session = stripe.checkout.Session.create(**session_params)
        
        logger.info(f"Created checkout session {session.id} (mode={stripe_mode}, fee={fee_percent}%)")
        
        return success_response({
            "checkout_url": session.url,
            "session_id": session.id,
            "stripe_mode": stripe_mode,
            "fee_percent": float(fee_percent),
        })
    except stripe.error.StripeError as e:
        logger.error(f"Stripe error: {e}")
        return error_response(f"Stripe error: {str(e)}", 500)
