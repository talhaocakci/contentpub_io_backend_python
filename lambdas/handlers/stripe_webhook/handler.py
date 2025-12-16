"""
Stripe Webhook handler for processing payment events.
"""
import json
import logging
import os
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

import stripe

from shared.db import execute_query, execute_insert, execute_update

logger = logging.getLogger()
logger.setLevel(logging.INFO)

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
    elif billing_period == "yearly":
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
    
    execute_insert(
        """
        INSERT INTO purchases (
            application_id, user_id, membership_id,
            amount, original_amount, discount_amount, final_amount, tax_amount,
            currency, status, expires_at, billing_period,
            stripe_account_id, stripe_session_id, stripe_payment_intent_id,
            stripe_subscription_id, stripe_customer_id, stripe_invoice_id,
            customer_email, customer_name, customer_country, billing_address,
            payment_mode, payment_status, entity_type,
            stripe_metadata, fee_percent, fee_tier
        ) VALUES (
            %s, %s, %s,
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s
        )
        RETURNING id
        """,
        (
            application_id, user_id, membership_id,
            amount_total, amount_subtotal, discount_amount, amount_total, tax_amount,
            currency, "completed", expires_at, billing_period,
            account_id, session["id"], session.get("payment_intent"),
            session.get("subscription"), stripe_customer_id, stripe_invoice_id,
            customer_email, customer_name, customer_country, 
            json.dumps(customer_address) if customer_address else None,
            payment_mode, payment_status, "membership",
            json.dumps(metadata), float(fee_percent) if fee_percent else None, fee_tier
        )
    )
    
    logger.info(f"Created purchase for user {user_id}, membership {membership_id}, amount {amount_total} {currency}")

    # Invalidate DynamoDB cache - user must call /user/memberships to refresh
    from shared.content_access import delete_user_content_access
    delete_user_content_access(user_id)
    logger.info(f"Invalidated content access cache for user {user_id}")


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
    
    expires_at = datetime.utcfromtimestamp(period_end)
    
    # Update purchase expiration
    result = execute_update(
        """
        UPDATE purchases 
        SET expires_at = %s, status = 'completed', updated_at = NOW()
        WHERE stripe_subscription_id = %s
        RETURNING id
        """,
        (expires_at, subscription_id)
    )
    
    if result:
        logger.info(f"Extended subscription {subscription_id} to {expires_at}")


def handle_invoice_payment_failed(invoice: Dict[str, Any], account_id: str) -> None:
    """Handle failed invoice payment - mark subscription as past due."""
    subscription_id = invoice.get("subscription")
    if not subscription_id:
        return
    
    execute_update(
        """
        UPDATE purchases 
        SET status = 'past_due', updated_at = NOW()
        WHERE stripe_subscription_id = %s
        RETURNING id
        """,
        (subscription_id,)
    )
    
    logger.info(f"Marked subscription {subscription_id} as past_due")


def handle_charge_refunded(charge: Dict[str, Any], account_id: str) -> None:
    """Handle refund - revoke access immediately."""
    payment_intent_id = charge.get("payment_intent")
    if not payment_intent_id:
        return
    
    refund_amount = charge.get("amount_refunded", 0) / 100
    
    result = execute_update(
        """
        UPDATE purchases 
        SET status = 'refunded', 
            expires_at = NOW(),
            refund_amount = %s,
            refunded_at = NOW(),
            updated_at = NOW()
        WHERE stripe_payment_intent_id = %s
        RETURNING id, user_id
        """,
        (refund_amount, payment_intent_id)
    )
    
    logger.info(f"Revoked access for refunded payment {payment_intent_id}")
    
    # Invalidate DynamoDB cache
    if result and result.get("user_id"):
        from shared.content_access import delete_user_content_access
        delete_user_content_access(result["user_id"])
        logger.info(f"Invalidated content access cache for user {result['user_id']}")


def handle_subscription_updated(subscription: Dict[str, Any], account_id: str) -> None:
    """Handle subscription status changes."""
    subscription_id = subscription.get("id")
    status = subscription.get("status")
    cancel_at_period_end = subscription.get("cancel_at_period_end", False)
    
    # Map Stripe status to our status
    status_map = {
        "active": "completed",
        "past_due": "past_due",
        "canceled": "cancelled",
        "unpaid": "past_due",
        "incomplete": "pending",
        "incomplete_expired": "cancelled",
        "trialing": "completed",
    }
    
    our_status = status_map.get(status, status)
    
    # If cancelling at period end, keep status as completed until then
    if cancel_at_period_end and status == "active":
        our_status = "cancel_pending"
    
    execute_update(
        """
        UPDATE purchases 
        SET status = %s, updated_at = NOW()
        WHERE stripe_subscription_id = %s
        RETURNING id
        """,
        (our_status, subscription_id)
    )
    
    logger.info(f"Updated subscription {subscription_id} status to {our_status}")


def handle_subscription_deleted(subscription: Dict[str, Any], account_id: str) -> None:
    """Handle subscription cancellation - end access."""
    subscription_id = subscription.get("id")
    
    # Set expires_at to now (or cancel_at if set)
    cancel_at = subscription.get("cancel_at")
    if cancel_at:
        expires_at = datetime.utcfromtimestamp(cancel_at)
    else:
        expires_at = datetime.utcnow()
    
    result = execute_update(
        """
        UPDATE purchases 
        SET status = 'cancelled', 
            expires_at = %s,
            cancelled_at = NOW(),
            updated_at = NOW()
        WHERE stripe_subscription_id = %s
        RETURNING id, user_id
        """,
        (expires_at, subscription_id)
    )
    
    logger.info(f"Cancelled subscription {subscription_id}, expires at {expires_at}")
    
    # Invalidate DynamoDB cache
    if result and result.get("user_id"):
        from shared.content_access import delete_user_content_access
        delete_user_content_access(result["user_id"])
        logger.info(f"Invalidated content access cache for user {result['user_id']}")


def handle_account_updated(account: Dict[str, Any]) -> None:
    """Handle Connect account updates - check onboarding status."""
    account_id = account.get("id")
    charges_enabled = account.get("charges_enabled", False)
    payouts_enabled = account.get("payouts_enabled", False)
    
    onboarding_complete = charges_enabled and payouts_enabled
    
    execute_update(
        """
        UPDATE applications 
        SET stripe_onboarding_complete = %s, updated_at = NOW()
        WHERE stripe_account_id = %s
        RETURNING id
        """,
        (onboarding_complete, account_id)
    )
    
    logger.info(f"Updated account {account_id} onboarding: {onboarding_complete}")

