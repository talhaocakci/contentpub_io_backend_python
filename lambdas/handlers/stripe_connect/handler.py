"""
Stripe Connect handler for application owner onboarding.
"""
import json
import logging
import os
from typing import Any, Dict

import stripe

from shared.db import execute_query, execute_update
from shared.response import (
    success_response,
    error_response,
    forbidden_response,
)
from shared.application import get_application_id, is_application_owner

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize Stripe
stripe.api_key = os.environ.get("STRIPE_SECRET_KEY", "")


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Main handler for Stripe Connect endpoints."""
    logger.info(f"Stripe Connect handler: {json.dumps(event)}")
    
    http_method = event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method", "")
    path = event.get("path") or event.get("rawPath", "")
    
    # OPTIONS request for CORS
    if http_method == "OPTIONS":
        return success_response()
    
    try:
        if "/status" in path:
            if http_method == "GET":
                return get_connect_status(event)
        elif "/connect" in path:
            if http_method == "POST":
                return start_connect_onboarding(event)
        
        return error_response("Not found", 404)
    except Exception as e:
        logger.error(f"Error in stripe_connect handler: {e}")
        return error_response(str(e), 500)


def start_connect_onboarding(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Start Stripe Connect onboarding for an application.
    Only application owners can do this.
    """
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Application ID required", 400)
    
    # Check if user is application owner
    if not is_application_owner(event, application_id):
        return forbidden_response("Only application owners can connect Stripe")
    
    # Parse request body
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        body = {}
    
    return_url = body.get("return_url")
    refresh_url = body.get("refresh_url")
    
    if not return_url or not refresh_url:
        return error_response("return_url and refresh_url are required", 400)
    
    # Get application
    application = execute_query(
        "SELECT id, name, stripe_account_id FROM applications WHERE id = %s",
        (application_id,),
        fetch_one=True
    )
    
    if not application:
        return error_response("Application not found", 404)
    
    try:
        stripe_account_id = application.get("stripe_account_id")
        
        if not stripe_account_id:
            # Create new Connect account
            account = stripe.Account.create(
                type="express",
                metadata={
                    "contentpub_application_id": str(application_id),
                    "application_name": application.get("name", ""),
                }
            )
            stripe_account_id = account.id
            
            # Save to database
            execute_update(
                """
                UPDATE applications 
                SET stripe_account_id = %s, updated_at = NOW()
                WHERE id = %s
                RETURNING id
                """,
                (stripe_account_id, application_id)
            )
            logger.info(f"Created Stripe Connect account {stripe_account_id} for app {application_id}")
        
        # Create account link for onboarding
        account_link = stripe.AccountLink.create(
            account=stripe_account_id,
            refresh_url=refresh_url,
            return_url=return_url,
            type="account_onboarding",
        )
        
        return success_response({
            "onboarding_url": account_link.url,
            "stripe_account_id": stripe_account_id,
        })
    except stripe.error.StripeError as e:
        logger.error(f"Stripe error: {e}")
        return error_response(f"Stripe error: {str(e)}", 500)


def get_connect_status(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Get Stripe Connect onboarding status for an application.
    """
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Application ID required", 400)
    
    # Check if user is application owner or admin
    if not is_application_owner(event, application_id):
        return forbidden_response("Only application owners can view Stripe status")
    
    # Get application
    application = execute_query(
        """
        SELECT id, stripe_account_id, stripe_onboarding_complete 
        FROM applications WHERE id = %s
        """,
        (application_id,),
        fetch_one=True
    )
    
    if not application:
        return error_response("Application not found", 404)
    
    stripe_account_id = application.get("stripe_account_id")
    
    if not stripe_account_id:
        return success_response({
            "stripe_account_id": None,
            "onboarding_complete": False,
            "charges_enabled": False,
            "payouts_enabled": False,
        })
    
    try:
        # Get account details from Stripe
        account = stripe.Account.retrieve(stripe_account_id)
        
        charges_enabled = account.charges_enabled
        payouts_enabled = account.payouts_enabled
        onboarding_complete = charges_enabled and payouts_enabled
        
        # Update database if onboarding status changed
        if onboarding_complete and not application.get("stripe_onboarding_complete"):
            execute_update(
                """
                UPDATE applications 
                SET stripe_onboarding_complete = TRUE, updated_at = NOW()
                WHERE id = %s
                RETURNING id
                """,
                (application_id,)
            )
            logger.info(f"Marked onboarding complete for app {application_id}")
        
        return success_response({
            "stripe_account_id": stripe_account_id,
            "onboarding_complete": onboarding_complete,
            "charges_enabled": charges_enabled,
            "payouts_enabled": payouts_enabled,
        })
    except stripe.error.StripeError as e:
        logger.error(f"Stripe error: {e}")
        return error_response(f"Stripe error: {str(e)}", 500)

