"""
Pre Token Generation Lambda Handler

This Lambda is triggered by Cognito before issuing a token.
Currently a placeholder that can be extended to add custom claims.

Trigger: Cognito User Pool - Pre Token Generation

Note: Active purchases/memberships should be retrieved via the
GET /user/memberships API endpoint instead of JWT claims to avoid
timeout issues and database load during authentication.
"""

import json
import logging

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)


def handler(event, context):
    """
    Cognito Pre Token Generation trigger handler.
    
    Currently returns the event unchanged. Can be extended to add custom claims.
    
    Event structure:
    {
        "request": {
            "userAttributes": {
                "sub": "user-uuid",
                "email": "user@example.com",
                ...
            }
        },
        "response": {
            "claimsOverrideDetails": null
        }
    }
    
    Returns the modified event.
    """
    # Handle warmer ping
    if event.get("source") == "warmer":
        logger.info("Warmer ping received")
        return {"statusCode": 200, "body": "warm"}
    
    try:
        user_attributes = event.get("request", {}).get("userAttributes", {})
        user_id = user_attributes.get("sub")
        
        if user_id:
            logger.info(f"Token generation for user: {user_id}")
        
        # Return event unchanged - no custom claims needed
        # Active purchases should be retrieved via GET /user/memberships API
        return event
        
    except Exception as e:
        logger.error(f"Error in pre token generation: {str(e)}", exc_info=True)
        # Return event unchanged on error - don't block login
        return event

