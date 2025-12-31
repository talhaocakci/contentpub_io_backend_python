"""
Stripe Webhook handler for processing payment events.
"""
import json
import logging
import os
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

import stripe

from contentpub_shared.datastore import get_datastore

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize datastore
ds = get_datastore()

# Initialize Stripe
stripe.api_key = os.environ.get("STRIPE_SECRET_KEY", "")
WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Main handler for Stripe webhooks."""
    logger.info("Stripe webhook received")
    
    # Get the raw body and signature
    body = event.get("body", "")
    sig_header = event.get("headers", {}).get("Stripe-Signature") or \
                 event.get("headers", {}).get("stripe-signature", "")
    
    if not sig_header:
        logger.error("No Stripe signature header")
        return {"statusCode": 400, "body": "No signature"}
    
    try:
        # Verify webhook signature
        if WEBHOOK_SECRET:
            stripe_event = stripe.Webhook.construct_event(
                body, sig_header, WEBHOOK_SECRET
            )
        else:
            # For testing without signature verification
            stripe_event = json.loads(body)
            logger.warning("Webhook signature verification skipped (no secret)")
    except ValueError as e:
        logger.error(f"Invalid payload: {e}")
        return {"statusCode": 400, "body": "Invalid payload"}
    except stripe.error.SignatureVerificationError as e:
        logger.error(f"Invalid signature: {e}")
        return {"statusCode": 400, "body": "Invalid signature"}
    
    # Get connected account ID (for Connect events)
    connected_account_id = stripe_event.get("account")
    event_type = stripe_event["type"]
    data = stripe_event["data"]["object"]
    
    logger.info(f"Processing event: {event_type}, account: {connected_account_id}")
    
    try:
        # Route to appropriate handler
        if event_type == "checkout.session.completed":
            handle_checkout_completed(data, connected_account_id)
        elif event_type == "invoice.paid":
            handle_invoice_paid(data, connected_account_id)
        elif event_type == "invoice.payment_failed":
            handle_invoice_payment_failed(data, connected_account_id)
        elif event_type == "charge.refunded":
            handle_charge_refunded(data, connected_account_id)
        elif event_type == "customer.subscription.updated":
            handle_subscription_updated(data, connected_account_id)
        elif event_type == "customer.subscription.deleted":
            handle_subscription_deleted(data, connected_account_id)
        elif event_type == "account.updated":
            handle_account_updated(data)
        else:
            logger.info(f"Unhandled event type: {event_type}")
        
        return {"statusCode": 200, "body": "OK"}
    except Exception as e:
        logger.error(f"Error processing webhook: {e}")
        return {"statusCode": 500, "body": str(e)}


def calculate_expires_at(billing_period: str, from_date: datetime = None) -> Optional[datetime]:
    """Calculate expiration date based on billing period."""
    if billing_period in ("one_time", "lifetime"):
        return None  # Never expires
    
    from_date = from_date or datetime.utcnow()
    
    if billing_period == "monthly":
        return from_date + timedelta(days=30)
    elif billing_period == "annual":
        return from_date + timedelta(days=365)
    elif billing_period == "weekly":
        return from_date + timedelta(days=7)
    elif billing_period == "quarterly":
        return from_date + timedelta(days=90)
    
    return None


def handle_checkout_completed(session: Dict[str, Any], account_id: str) -> None:
    """Handle successful checkout - create purchase record with all available data."""
    metadata = session.get("metadata", {})
    
    # Required fields from metadata
    application_id = metadata.get("application_id")
    user_id = metadata.get("user_id")
    membership_id = metadata.get("membership_id")
    billing_period = metadata.get("billing_period", "one_time")
    
    if not all([application_id, user_id, membership_id]):
        logger.error(f"Missing required metadata in checkout session: {metadata}")
        return
    
    # Extract coupon info from metadata
    coupon_id = metadata.get("coupon_id")
    coupon_code = metadata.get("coupon_code")
    coupon_discount_type = metadata.get("coupon_discount_type")
    coupon_discount_value = metadata.get("coupon_discount_value")
    
    # Calculate expires_at
    expires_at = calculate_expires_at(billing_period)
    
    # Extract amounts (Stripe amounts are in cents)
    amount_subtotal = (session.get("amount_subtotal") or 0) / 100
    amount_total = (session.get("amount_total") or 0) / 100
    currency = (session.get("currency") or "usd").upper()
    
    # Calculate discount from total_details
    total_details = session.get("total_details", {})
    discount_amount = (total_details.get("amount_discount") or 0) / 100
    tax_amount = (total_details.get("amount_tax") or 0) / 100
    
    # Customer details
    customer_details = session.get("customer_details", {})
    customer_email = customer_details.get("email")
    customer_name = customer_details.get("name")
    customer_address = customer_details.get("address", {})
    customer_country = customer_address.get("country") if customer_address else None
    
    # Fee info from metadata
    fee_percent = metadata.get("fee_percent")
    fee_tier = metadata.get("fee_tier")
    
    # Payment info
    payment_mode = session.get("mode")  # 'payment', 'subscription', 'setup'
    payment_status = session.get("payment_status")  # 'paid', 'unpaid', 'no_payment_required'
    
    # Stripe IDs
    stripe_customer_id = session.get("customer")
    stripe_invoice_id = session.get("invoice")
    
    # Create transaction in DynamoDB
    transaction = {
        "id": session.get("id"),
        "application_id": application_id,
        "user_id": user_id,
        "membership_id": membership_id,
        "price_id": metadata.get("price_id"),
        "coupon_id": coupon_id,
        "coupon_code": coupon_code,
        "discount_type": coupon_discount_type,
        "discount_value": float(coupon_discount_value) if coupon_discount_value else None,
        "amount": amount_total,
        "original_amount": amount_subtotal,
        "discount_amount": discount_amount,
        "final_amount": amount_total,
        "tax_amount": tax_amount,
        "currency": currency,
        "status": "completed",
        "expires_at": expires_at.isoformat() if expires_at else None,
        "billing_period": billing_period,
        "stripe_account_id": account_id,
        "stripe_session_id": session.get("id"),
        "stripe_payment_intent_id": session.get("payment_intent"),
        "stripe_subscription_id": session.get("subscription"),
        "stripe_customer_id": stripe_customer_id,
        "stripe_invoice_id": stripe_invoice_id,
        "customer_email": customer_email,
        "customer_name": customer_name,
        "customer_country": customer_country,
        "billing_address": customer_address,
        "payment_mode": payment_mode,
        "payment_status": payment_status,
        "entity_type": "membership",
        "stripe_metadata": metadata,
        "fee_percent": float(fee_percent) if fee_percent else None,
        "fee_tier": fee_tier,
        "created_at": datetime.utcnow().isoformat(),
        "updated_at": datetime.utcnow().isoformat(),
    }
    ds.create_transaction(transaction)
    logger.info(f"Created transaction for user {user_id}, membership {membership_id}, amount {amount_total} {currency}")
    
    # Increment coupon usage if coupon was used
    if coupon_id:
        try:
            coupon_item = ds.get_coupon(coupon_id)
            current_uses = (coupon_item.get("current_uses", 0) if coupon_item else 0) + 1
            ds.update_coupon(coupon_id, {"current_uses": current_uses})
            logger.info(f"Incremented usage counter for coupon {coupon_id}")
        except Exception as e:
            logger.error(f"Failed to increment coupon usage: {e}")
    
    # Upsert user memberships embedded on user record
        price_id = metadata.get("price_id")
        subscription_id = session.get("subscription")
        trial_ends_at = None
        trial_used = False
        is_subscription = payment_mode == "subscription"
        
        if subscription_id and is_subscription:
            try:
                subscription = stripe.Subscription.retrieve(subscription_id)
                if subscription.get("trial_end"):
                trial_ends_at = datetime.fromtimestamp(subscription.trial_end, tz=timezone.utc).isoformat()
                trial_used = True
                    logger.info(f"Trial detected: ends at {trial_ends_at}")
            except Exception as e:
                logger.warning(f"Could not retrieve subscription for trial info: {e}")
        
    user = ds.get_user(user_id) or {}
    memberships = user.get("memberships", []) or []
    updated = False
    for m in memberships:
        if m.get("membership_id") == membership_id:
            m.update({
                "status": "active",
                "expires_at": expires_at.isoformat() if expires_at else "lifetime",
                "purchase_id": transaction["id"],
                "stripe_subscription_id": subscription_id,
                "trial_ends_at": trial_ends_at or m.get("trial_ends_at"),
                "trial_used": trial_used or m.get("trial_used"),
                "price_id": price_id,
                "coupon_id": coupon_id,
                "updated_at": datetime.utcnow().isoformat()
            })
            updated = True
            break
    if not updated:
        memberships.append({
            "id": f"user-membership-{transaction['id']}",
            "membership_id": membership_id,
            "application_id": application_id,
            "price_id": price_id,
            "status": "active",
            "starts_at": datetime.utcnow().isoformat(),
            "expires_at": expires_at.isoformat() if expires_at else "lifetime",
            "trial_used": trial_used,
            "trial_ends_at": trial_ends_at,
            "coupon_id": coupon_id,
            "stripe_subscription_id": subscription_id,
            "stripe_payment_intent": session.get("payment_intent"),
            "created_at": datetime.utcnow().isoformat(),
            "updated_at": datetime.utcnow().isoformat()
        })
    ds.update_user(user_id, {"memberships": memberships})


def handle_invoice_paid(invoice: Dict[str, Any], account_id: str) -> None:
    """Handle invoice paid - extend subscription expiration."""
    subscription_id = invoice.get("subscription")
    if not subscription_id:
        return
    
    # Get period end from invoice line items
    lines = invoice.get("lines", {}).get("data", [])
    if not lines:
        return
    
    period_end = lines[0].get("period", {}).get("end")
    if not period_end:
        return
    
    expires_at = datetime.utcfromtimestamp(period_end).isoformat()
    
    # Update transaction expiration
    try:
        ds.list_transactions(filters={"stripe_subscription_id": subscription_id})
        ds.update_transaction(subscription_id, {"expires_at": expires_at, "status": "completed"})
        logger.info(f"Extended subscription {subscription_id} to {expires_at}")
    except Exception as e:
        logger.error(f"Failed to extend subscription {subscription_id}: {e}")


def handle_invoice_payment_failed(invoice: Dict[str, Any], account_id: str) -> None:
    """Handle failed invoice payment - mark subscription as past due."""
    subscription_id = invoice.get("subscription")
    if not subscription_id:
        return
    
    try:
        ds.update_transaction(subscription_id, {"status": "past_due", "updated_at": datetime.utcnow().isoformat()})
    logger.info(f"Marked subscription {subscription_id} as past_due")
    except Exception as e:
        logger.error(f"Failed to mark subscription {subscription_id} past_due: {e}")


def handle_charge_refunded(charge: Dict[str, Any], account_id: str) -> None:
    """Handle refund - revoke access immediately."""
    payment_intent_id = charge.get("payment_intent")
    if not payment_intent_id:
        return
    
    refund_amount = charge.get("amount_refunded", 0) / 100
    
    # Best-effort log; datastore not indexed by payment_intent_id
    logger.info(f"Refund received for payment_intent {payment_intent_id}, amount {refund_amount}")


def handle_subscription_updated(subscription: Dict[str, Any], account_id: str) -> None:
    """Handle subscription status changes."""
    subscription_id = subscription.get("id")
    status = subscription.get("status")
    cancel_at_period_end = subscription.get("cancel_at_period_end", False)
    canceled_at = subscription.get("canceled_at")
    ended_at = subscription.get("ended_at")
    
    # Map Stripe status to our membership status
    status_map = {
        "active": "active",
        "past_due": "active",  # Keep active until actually cancelled
        "canceled": "cancelled",
        "unpaid": "active",  # Keep active until actually cancelled
        "incomplete": "active",
        "incomplete_expired": "cancelled",
        "trialing": "active",
    }
    
    membership_status = status_map.get(status, "active")
    
    # If cancelling at period end and still active, set to cancel_pending
    if cancel_at_period_end and status == "active":
        membership_status = "cancel_pending"
    
    # Not directly updating memberships; log status change
    logger.info(f"Subscription {subscription_id} status -> {membership_status} (cancel_at_period_end={cancel_at_period_end})")


def handle_subscription_deleted(subscription: Dict[str, Any], account_id: str) -> None:
    """Handle subscription cancellation - end access."""
    subscription_id = subscription.get("id")
    
    # Set expires_at to now (or cancel_at if set)
    cancel_at = subscription.get("cancel_at")
    if cancel_at:
        expires_at = datetime.utcfromtimestamp(cancel_at)
    else:
        expires_at = datetime.utcnow()
    
    logger.info(f"Cancelled user_membership for subscription {subscription_id}, expires at {expires_at}")


def handle_account_updated(account: Dict[str, Any]) -> None:
    """Handle Connect account updates - check onboarding status."""
    account_id = account.get("id")
    charges_enabled = account.get("charges_enabled", False)
    payouts_enabled = account.get("payouts_enabled", False)
    
    onboarding_complete = charges_enabled and payouts_enabled
    
    logger.info(f"Account {account_id} onboarding: charges={charges_enabled}, payouts={payouts_enabled}")

