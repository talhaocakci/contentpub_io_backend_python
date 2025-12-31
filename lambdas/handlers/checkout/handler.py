"""
Checkout handler for creating Stripe Checkout sessions.
Supports both platform mode (using platform's Stripe account) and connect mode (using tenant's account).
"""
import json
import logging
import os
from decimal import Decimal
from typing import Any, Dict
from datetime import datetime, timezone, timedelta

import stripe

from contentpub_shared.datastore import get_datastore
from contentpub_shared.response import success_response, error_response
from contentpub_shared.application import get_application_id
from contentpub_shared.auth import get_user_id
from contentpub_shared.fee_config import get_fee_percent, can_use_payments

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize datastore
ds = get_datastore()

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
    application = ds.get_application(application_id)
    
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
    
    membership = ds.get_membership(membership_id)
    if not membership or membership.get("application_id") != application_id or membership.get("status") != "published":
        return error_response("Membership not found or not published", 404)
    
    price = None
    for p in membership.get("prices", []) or []:
        if str(p.get("id")) == str(price_id):
            price = p
            break
    if not price:
        logger.error(f"Price not found for membership {membership_id} in app {application_id}")
        return error_response("Price not found or membership not published", 404)
    
    if not price.get("stripe_price_id"):
        return error_response("Price not synced to Stripe. Please update the membership.", 400)
    
    # Get or create Stripe customer
    user = ds.get_user(user_id)
    
    if not user:
        return error_response("User not found", 404)
    
    # Check if user has already used trial for this membership
    memberships_embedded = user.get("memberships", []) or []
    has_used_trial = any(
        m.get("membership_id") == membership_id and m.get("trial_used")
        for m in memberships_embedded
    )
    trial_period_days = price.get("trial_period_days", 0)
    
    # Only apply trial if user hasn't used it before
    apply_trial = trial_period_days > 0 and not has_used_trial
    
    # Extract billing_period for coupon validation
    billing_period = price.get("billing_period")
    
    logger.info(f"Trial check: trial_period_days={trial_period_days}, has_used_trial={has_used_trial}, apply_trial={apply_trial}, billing_period={billing_period}")
    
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
                ds.update_user(user_id, {"stripe_customer_ids": stripe_customer_ids})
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
                ds.update_user(user_id, {"stripe_customer_ids": stripe_customer_ids})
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
        
        # Add trial period to subscription if applicable
        if is_subscription and apply_trial:
            if "subscription_data" not in session_params:
                session_params["subscription_data"] = {}
            
            session_params["subscription_data"]["trial_period_days"] = trial_period_days
            
            # Add to metadata for webhook
            session_params["metadata"]["trial_period_days"] = str(trial_period_days)
            trial_ends_at = datetime.now(timezone.utc) + timedelta(days=trial_period_days)
            session_params["metadata"]["trial_ends_at"] = trial_ends_at.isoformat()
            
            logger.info(f"Applied trial: {trial_period_days} days, ends at {trial_ends_at.isoformat()}")
        
        # Handle coupon
        if coupon_code:
            coupon = ds.get_coupon_by_code(application_id, coupon_code.upper())
            
            if not coupon:
                return error_response("Invalid coupon code for this membership and billing period", 400)
            
            # Validate coupon status and dates
            if coupon.get("status") != "published":
                return error_response("Invalid coupon code for this membership and billing period", 400)
            valid_from = coupon.get("valid_from")
            valid_until = coupon.get("valid_until")
            now = datetime.now(timezone.utc)
            if valid_from and datetime.fromisoformat(str(valid_from).replace("Z", "+00:00")) > now:
                return error_response("Coupon is not yet valid", 400)
            if valid_until and datetime.fromisoformat(str(valid_until).replace("Z", "+00:00")) < now:
                return error_response("Coupon has expired", 400)
            if coupon.get("max_uses") and coupon.get("current_uses", 0) >= coupon["max_uses"]:
                return error_response("Coupon usage limit reached", 400)
            if coupon.get("billing_period") and coupon.get("billing_period") != billing_period:
                return error_response("Invalid coupon code for this membership and billing period", 400)
            applies_all = coupon.get("applies_to", "all") == "all"
            applies_membership = coupon.get("applies_to") == "membership" and membership_id in (coupon.get("membership_ids") or [])
            if not (applies_all or applies_membership):
                return error_response("Invalid coupon code for this membership and billing period", 400)
            
            # Sync to Stripe if not already synced
            if not coupon.get("stripe_promotion_code_id"):
                from contentpub_shared.stripe_utils import sync_coupon_to_stripe
                
                logger.info(f"Coupon {coupon['code']} not synced to Stripe, syncing now...")
                
                try:
                    stripe_coupon_id, stripe_promo_id, is_new = sync_coupon_to_stripe(
                        coupon,
                        stripe_account_id if use_connected_account else None
                    )
                    
                    # Update database with Stripe IDs
                    ds.update_coupon(coupon["id"], {
                        "stripe_coupon_id": stripe_coupon_id,
                        "stripe_promotion_code_id": stripe_promo_id
                    })
                    
                    # Update local coupon object
                    coupon["stripe_coupon_id"] = stripe_coupon_id
                    coupon["stripe_promotion_code_id"] = stripe_promo_id
                    
                    logger.info(f"Synced coupon to Stripe: {stripe_coupon_id}, promo: {stripe_promo_id}")
                except Exception as e:
                    logger.error(f"Failed to sync coupon to Stripe: {e}")
                    return error_response(f"Failed to sync coupon to Stripe: {str(e)}", 500)
            
            # Apply coupon to session
            session_params["discounts"] = [{"promotion_code": coupon["stripe_promotion_code_id"]}]
            
            # Store coupon info in metadata for webhook
            session_params["metadata"]["coupon_id"] = str(coupon["id"])
            session_params["metadata"]["coupon_code"] = coupon["code"]
            session_params["metadata"]["coupon_discount_type"] = coupon["discount_type"]
            session_params["metadata"]["coupon_discount_value"] = str(coupon["discount_value"])
            
            logger.info(f"Applied coupon {coupon['code']} to checkout session")
        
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
