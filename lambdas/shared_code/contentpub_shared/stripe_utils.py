"""
Stripe utilities for syncing products, memberships, prices, and coupons.
"""
import os
import logging
from typing import Dict, Any, Optional, Tuple
from decimal import Decimal

import stripe

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize Stripe with platform API key
stripe.api_key = os.environ.get("STRIPE_SECRET_KEY", "")

# Billing period mapping to Stripe intervals
# Note: "lifetime" is handled as a one-time payment (no recurring)
BILLING_PERIOD_MAP = {
    "monthly": {"interval": "month", "interval_count": 1},
    "annual": {"interval": "year", "interval_count": 1},
    "annual": {"interval": "year", "interval_count": 1},
}


def get_stripe_account_id(application: Dict[str, Any]) -> Optional[str]:
    """Get the Stripe Connect account ID for an application."""
    return application.get("stripe_account_id")


def is_stripe_connected(application: Dict[str, Any]) -> bool:
    """Check if application has completed Stripe Connect onboarding."""
    return bool(
        application.get("stripe_account_id") and 
        application.get("stripe_onboarding_complete")
    )


# ============================================================================
# Product Syncing
# ============================================================================

def sync_product_to_stripe(
    product: Dict[str, Any],
    stripe_account_id: Optional[str]
) -> Tuple[str, bool]:
    """
    Sync a product to Stripe. Creates or updates the Stripe Product.
    
    Args:
        product: Product data dict
        stripe_account_id: Connect account ID, or None for platform account
    
    Returns:
        Tuple of (stripe_product_id, is_new)
    """
    existing_stripe_id = product.get("stripe_product_id")
    
    product_data = {
        "name": product["name"],
        "description": product.get("description", ""),
        "metadata": {
            "contentpub_product_id": str(product["id"]),
            "application_id": str(product["application_id"]),
        }
    }
    
    if product.get("thumbnail_url"):
        product_data["images"] = [product["thumbnail_url"]]
    
    # Build kwargs - only include stripe_account if using Connect
    api_kwargs = {}
    if stripe_account_id:
        api_kwargs["stripe_account"] = stripe_account_id
    
    try:
        if existing_stripe_id:
            # Update existing product
            stripe_product = stripe.Product.modify(
                existing_stripe_id,
                **api_kwargs,
                **product_data
            )
            logger.info(f"Updated Stripe product {existing_stripe_id}")
            return stripe_product.id, False
        else:
            # Create new product
            stripe_product = stripe.Product.create(
                **api_kwargs,
                **product_data
            )
            logger.info(f"Created Stripe product {stripe_product.id}")
            return stripe_product.id, True
    except stripe.error.StripeError as e:
        logger.error(f"Stripe error syncing product: {e}")
        raise


def sync_product_price_to_stripe(
    price: Dict[str, Any],
    stripe_product_id: str,
    stripe_account_id: Optional[str]
) -> Tuple[str, bool]:
    """
    Sync a product price to Stripe. 
    Prices are immutable in Stripe, so if amount/period changes, create a new price.
    
    Args:
        price: Price data dict
        stripe_product_id: Stripe Product ID
        stripe_account_id: Connect account ID, or None for platform account
    
    Returns:
        Tuple of (stripe_price_id, is_new)
    """
    existing_stripe_id = price.get("stripe_price_id")
    amount_cents = int(Decimal(str(price["amount"])) * 100)
    billing_period = price.get("billing_period", "one_time")
    
    price_data = {
        "product": stripe_product_id,
        "currency": price.get("currency", "usd").lower(),
        "nickname": price.get("name", ""),
        "metadata": {
            "contentpub_price_id": str(price["id"]),
            "billing_period": billing_period,
        }
    }
    
    # Set unit_amount
    price_data["unit_amount"] = amount_cents
    
    # Set recurring if not one-time
    if billing_period not in ("one_time", "lifetime"):
        interval_config = BILLING_PERIOD_MAP.get(billing_period, {"interval": "month", "interval_count": 1})
        price_data["recurring"] = interval_config
    
    # Store trial_period_days in metadata for reference (actual trial is set on subscription)
    trial_period_days = price.get("trial_period_days", 0)
    if trial_period_days > 0:
        price_data["metadata"]["trial_period_days"] = str(trial_period_days)
    
    # Build kwargs - only include stripe_account if using Connect
    api_kwargs = {}
    if stripe_account_id:
        api_kwargs["stripe_account"] = stripe_account_id
    
    try:
        if existing_stripe_id:
            # Check if we need to create a new price (amount or billing period changed)
            # Stripe prices are immutable for these fields
            existing_price = stripe.Price.retrieve(
                existing_stripe_id,
                **api_kwargs
            )
            
            existing_amount = existing_price.unit_amount
            existing_recurring = existing_price.recurring
            
            needs_new_price = False
            
            if existing_amount != amount_cents:
                needs_new_price = True
            
            if billing_period in ("one_time", "lifetime"):
                if existing_recurring is not None:
                    needs_new_price = True
            else:
                if existing_recurring is None:
                    needs_new_price = True
                else:
                    interval_config = BILLING_PERIOD_MAP.get(billing_period)
                    if interval_config is None:
                        # Unknown billing period, default to monthly
                        logger.warning(f"Unknown billing_period '{billing_period}', defaulting to monthly")
                        interval_config = {"interval": "month", "interval_count": 1}
                    if (existing_recurring.interval != interval_config["interval"] or
                        existing_recurring.interval_count != interval_config["interval_count"]):
                        needs_new_price = True
            
            if needs_new_price:
                # Archive old price
                stripe.Price.modify(
                    existing_stripe_id,
                    active=False,
                    **api_kwargs
                )
                logger.info(f"Archived old Stripe price {existing_stripe_id}")
                
                # Create new price
                new_price = stripe.Price.create(
                    **api_kwargs,
                    **price_data
                )
                logger.info(f"Created new Stripe price {new_price.id}")
                return new_price.id, True
            else:
                # Just update metadata/nickname
                stripe.Price.modify(
                    existing_stripe_id,
                    nickname=price.get("name", ""),
                    metadata=price_data["metadata"],
                    **api_kwargs
                )
                logger.info(f"Updated Stripe price {existing_stripe_id}")
                return existing_stripe_id, False
        else:
            # Create new price
            new_price = stripe.Price.create(
                **api_kwargs,
                **price_data
            )
            logger.info(f"Created Stripe price {new_price.id}")
            return new_price.id, True
    except stripe.error.StripeError as e:
        logger.error(f"Stripe error syncing price: {e}")
        raise


# ============================================================================
# Membership Syncing
# ============================================================================

def sync_membership_to_stripe(
    membership: Dict[str, Any],
    stripe_account_id: Optional[str]
) -> Tuple[str, bool]:
    """
    Sync a membership to Stripe. Creates or updates the Stripe Product.
    
    Args:
        membership: Membership data dict
        stripe_account_id: Connect account ID, or None for platform account
    
    Returns:
        Tuple of (stripe_product_id, is_new)
    """
    existing_stripe_id = membership.get("stripe_product_id")
    
    product_data = {
        "name": membership["name"],
        "description": membership.get("description", ""),
        "metadata": {
            "contentpub_membership_id": str(membership["id"]),
            "application_id": str(membership["application_id"]),
            "type": "membership",
        }
    }
    
    # Build kwargs - only include stripe_account if using Connect
    api_kwargs = {}
    if stripe_account_id:
        api_kwargs["stripe_account"] = stripe_account_id
    
    try:
        if existing_stripe_id:
            stripe_product = stripe.Product.modify(
                existing_stripe_id,
                **api_kwargs,
                **product_data
            )
            logger.info(f"Updated Stripe product for membership {existing_stripe_id}")
            return stripe_product.id, False
        else:
            stripe_product = stripe.Product.create(
                **api_kwargs,
                **product_data
            )
            logger.info(f"Created Stripe product for membership {stripe_product.id}")
            return stripe_product.id, True
    except stripe.error.StripeError as e:
        logger.error(f"Stripe error syncing membership: {e}")
        raise


def sync_membership_price_to_stripe(
    price: Dict[str, Any],
    stripe_product_id: str,
    stripe_account_id: Optional[str]
) -> Tuple[str, bool]:
    """
    Sync a membership price to Stripe.
    Same logic as product prices.
    
    Args:
        price: Price data dict
        stripe_product_id: Stripe Product ID
        stripe_account_id: Connect account ID, or None for platform account
    """
    return sync_product_price_to_stripe(price, stripe_product_id, stripe_account_id)


# ============================================================================
# Coupon Syncing
# ============================================================================

def sync_coupon_to_stripe(
    coupon: Dict[str, Any],
    stripe_account_id: Optional[str] = None
) -> Tuple[str, str, bool]:
    """
    Sync a coupon to Stripe. Creates Stripe Coupon and PromotionCode.
    
    Args:
        coupon: Coupon data dict
        stripe_account_id: Connect account ID, or None for platform account
    
    Returns:
        Tuple of (stripe_coupon_id, stripe_promotion_code_id, is_new)
    """
    existing_coupon_id = coupon.get("stripe_coupon_id")
    existing_promo_id = coupon.get("stripe_promotion_code_id")
    
    discount_type = coupon.get("discount_type", "percentage")
    discount_value = Decimal(str(coupon.get("discount_value", 0)))
    duration_type = coupon.get("duration_type", "once")
    duration_months = coupon.get("duration_months")
    
    coupon_data = {
        "metadata": {
            "contentpub_coupon_id": str(coupon["id"]),
            "application_id": str(coupon.get("application_id", "")),
        }
    }
    
    # Add billing_period to metadata if specified
    if coupon.get("billing_period"):
        coupon_data["metadata"]["billing_period"] = coupon["billing_period"]
    
    # Set discount amount
    if discount_type == "percentage":
        coupon_data["percent_off"] = float(discount_value)
    else:  # fixed
        coupon_data["amount_off"] = int(discount_value * 100)
        coupon_data["currency"] = coupon.get("currency", "usd").lower()
    
    # Set duration
    if duration_type == "once":
        coupon_data["duration"] = "once"
    elif duration_type == "repeating":
        coupon_data["duration"] = "repeating"
        coupon_data["duration_in_months"] = duration_months or 1
    elif duration_type == "forever":
        coupon_data["duration"] = "forever"
    
    # Set max redemptions (different from max uses per customer)
    if coupon.get("max_uses"):
        coupon_data["max_redemptions"] = coupon["max_uses"]
    
    # Set expiration
    if coupon.get("valid_until"):
        # Convert datetime to Unix timestamp
        from datetime import datetime
        valid_until = coupon["valid_until"]
        if isinstance(valid_until, str):
            valid_until = datetime.fromisoformat(valid_until.replace("Z", "+00:00"))
        coupon_data["redeem_by"] = int(valid_until.timestamp())
    
    # Build API kwargs
    api_kwargs = {}
    if stripe_account_id:
        api_kwargs["stripe_account"] = stripe_account_id
    
    try:
        if existing_coupon_id and existing_promo_id:
            # Check if coupon needs to be recreated (duration changed)
            try:
                existing_stripe_coupon = stripe.Coupon.retrieve(
                    existing_coupon_id,
                    **api_kwargs
                )
                
                # Check if duration changed - if so, must recreate
                needs_recreate = False
                if existing_stripe_coupon.duration != coupon_data.get("duration"):
                    needs_recreate = True
                elif duration_type == "repeating":
                    if existing_stripe_coupon.duration_in_months != coupon_data.get("duration_in_months"):
                        needs_recreate = True
                
                if needs_recreate:
                    logger.info(f"Coupon duration changed, recreating Stripe coupon {existing_coupon_id}")
                    # Cannot modify duration, must create new
                    stripe.Coupon.delete(existing_coupon_id, **api_kwargs)
                    existing_coupon_id = None
                    existing_promo_id = None
                else:
                    # Just update metadata
                    stripe.Coupon.modify(
                        existing_coupon_id,
                        metadata=coupon_data["metadata"],
                        **api_kwargs
                    )
                    logger.info(f"Updated Stripe coupon {existing_coupon_id}")
                    return existing_coupon_id, existing_promo_id, False
            except stripe.error.InvalidRequestError:
                # Coupon no longer exists, create new
                existing_coupon_id = None
                existing_promo_id = None
        
        if not existing_coupon_id:
            # Create new coupon
            stripe_coupon = stripe.Coupon.create(
                **api_kwargs,
                **coupon_data
            )
            logger.info(f"Created Stripe coupon {stripe_coupon.id} with duration {duration_type}")
            
            # Create promotion code
            # Note: max_redemptions is set on the Coupon, not the PromotionCode
            # The PromotionCode inherits the limit from the Coupon
            
            # According to Stripe API docs, the coupon must be passed inside a 'promotion' object
            promo_data = {
                "promotion": {
                    "type": "coupon",
                    "coupon": stripe_coupon.id
                },
                "code": coupon["code"].upper(),
                "metadata": coupon_data["metadata"]
            }
            
            stripe_promo = stripe.PromotionCode.create(
                **api_kwargs,
                **promo_data
            )
            logger.info(f"Created Stripe promotion code {stripe_promo.id} for code {coupon['code']}")
            
            return stripe_coupon.id, stripe_promo.id, True
    except stripe.error.StripeError as e:
        logger.error(f"Stripe error syncing coupon: {e}")
        raise


# ============================================================================
# Customer Management
# ============================================================================

def get_or_create_customer(
    user: Dict[str, Any],
    stripe_account_id: str
) -> str:
    """
    Get or create a Stripe Customer for the user on the connected account.
    
    Returns:
        Stripe customer ID
    """
    stripe_customer_ids = user.get("stripe_customer_ids", {}) or {}
    
    if stripe_account_id in stripe_customer_ids:
        return stripe_customer_ids[stripe_account_id]
    
    try:
        customer = stripe.Customer.create(
            stripe_account=stripe_account_id,
            email=user.get("email"),
            name=user.get("name"),
            metadata={
                "contentpub_user_id": str(user["id"]),
            }
        )
        logger.info(f"Created Stripe customer {customer.id} for user {user['id']}")
        return customer.id
    except stripe.error.StripeError as e:
        logger.error(f"Stripe error creating customer: {e}")
        raise


# ============================================================================
# Refund and Cancellation
# ============================================================================

def create_refund(
    payment_intent_id: str,
    stripe_account_id: str,
    amount: Optional[int] = None,
    reason: str = "requested_by_customer"
) -> str:
    """
    Create a refund for a payment.
    
    Args:
        payment_intent_id: Stripe PaymentIntent ID
        stripe_account_id: Connected account ID
        amount: Optional amount in cents (None for full refund)
        reason: Refund reason
    
    Returns:
        Stripe refund ID
    """
    try:
        refund_data = {
            "payment_intent": payment_intent_id,
            "reason": reason,
        }
        if amount:
            refund_data["amount"] = amount
        
        refund = stripe.Refund.create(
            stripe_account=stripe_account_id,
            **refund_data
        )
        logger.info(f"Created refund {refund.id} for payment {payment_intent_id}")
        return refund.id
    except stripe.error.StripeError as e:
        logger.error(f"Stripe error creating refund: {e}")
        raise


def cancel_subscription(
    subscription_id: str,
    stripe_account_id: str,
    cancel_at_period_end: bool = True
) -> Dict[str, Any]:
    """
    Cancel a subscription.
    
    Args:
        subscription_id: Stripe Subscription ID
        stripe_account_id: Connected account ID
        cancel_at_period_end: If True, cancel at end of billing period
    
    Returns:
        Updated subscription data
    """
    try:
        if cancel_at_period_end:
            subscription = stripe.Subscription.modify(
                subscription_id,
                stripe_account=stripe_account_id,
                cancel_at_period_end=True
            )
        else:
            subscription = stripe.Subscription.cancel(
                subscription_id,
                stripe_account=stripe_account_id
            )
        
        logger.info(f"Cancelled subscription {subscription_id}, cancel_at_period_end={subscription.cancel_at_period_end}")
        
        result = {
            "id": subscription.id,
            "status": subscription.status,
            "cancel_at_period_end": getattr(subscription, 'cancel_at_period_end', False),
        }
        
        # Add current_period_end if available
        if hasattr(subscription, 'current_period_end') and subscription.current_period_end:
            result["current_period_end"] = subscription.current_period_end
        
        return result
    except stripe.error.StripeError as e:
        logger.error(f"Stripe error cancelling subscription: {e}")
        raise


def archive_stripe_price(
    stripe_price_id: str,
    stripe_account_id: Optional[str] = None
) -> bool:
    """
    Archive a Stripe price by setting active=False.
    
    Args:
        stripe_price_id: The Stripe price ID to archive
        stripe_account_id: Connect account ID, or None for platform account
    
    Returns:
        True if successfully archived, False if already archived or not found
    """
    if not stripe_price_id:
        return False
    
    try:
        api_kwargs = {}
        if stripe_account_id:
            api_kwargs["stripe_account"] = stripe_account_id
        
        stripe.Price.modify(
            stripe_price_id,
            active=False,
            **api_kwargs
        )
        logger.info(f"Archived Stripe price {stripe_price_id}")
        return True
    except stripe.error.InvalidRequestError as e:
        if "No such price" in str(e):
            logger.warning(f"Stripe price {stripe_price_id} not found, skipping archive")
            return False
        raise
    except stripe.error.StripeError as e:
        logger.error(f"Stripe error archiving price {stripe_price_id}: {e}")
        raise

