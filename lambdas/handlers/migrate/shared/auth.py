"""
Authentication and authorization utilities for Lambda functions.

For application-scoped authorization, use the application module:
- is_application_admin(event)
- require_application_admin(handler)
"""

import json
import logging
import base64
from functools import wraps
from typing import Any, Callable, Dict, Optional

from .response import unauthorized_response, forbidden_response

logger = logging.getLogger()


# Re-export application-scoped auth functions for convenience
def get_application_context_helpers():
    """Lazy import to avoid circular dependencies."""
    from .application import (
        get_application_id,
        is_application_admin,
        is_application_editor,
        has_application_access,
        require_application,
        require_application_access,
        require_application_admin,
        require_application_editor,
    )
    return {
        'get_application_id': get_application_id,
        'is_application_admin': is_application_admin,
        'is_application_editor': is_application_editor,
        'has_application_access': has_application_access,
        'require_application': require_application,
        'require_application_access': require_application_access,
        'require_application_admin': require_application_admin,
        'require_application_editor': require_application_editor,
    }


def get_user_from_event(event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Extract user information from API Gateway event.
    
    Supports:
    - REST API with Cognito authorizer
    - HTTP API with JWT authorizer
    - Direct JWT token in Authorization header (for testing)
    
    Returns:
        User claims dict or None if not authenticated
    """
    request_context = event.get("requestContext", {})
    
    # Try REST API format (Cognito User Pool Authorizer)
    authorizer = request_context.get("authorizer", {})
    if "claims" in authorizer:
        return authorizer["claims"]
    
    # Try HTTP API format (JWT Authorizer)
    if "jwt" in authorizer:
        return authorizer["jwt"].get("claims", {})
    
    # Check for custom authorizer context
    if authorizer and isinstance(authorizer, dict):
        if "sub" in authorizer or "email" in authorizer:
            return authorizer
    
    # Fallback: Decode JWT from Authorization header (for testing)
    auth_header = event.get("headers", {}).get("Authorization") or \
                  event.get("headers", {}).get("authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:]
        claims = _decode_jwt_claims(token)
        if claims:
            logger.warning("Using JWT from header (authorizer bypassed)")
            return claims
    
    return None


def _decode_jwt_claims(token: str) -> Optional[Dict[str, Any]]:
    """
    Decode JWT claims without verification (for testing only).
    """
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        
        payload = parts[1]
        padding = 4 - len(payload) % 4
        if padding != 4:
            payload += "=" * padding
        
        decoded = base64.urlsafe_b64decode(payload)
        return json.loads(decoded)
    except Exception as e:
        logger.error(f"Failed to decode JWT: {e}")
        return None


def get_user_id(event: Dict[str, Any]) -> Optional[str]:
    """
    Get the user ID (sub) from the event.
    """
    user = get_user_from_event(event)
    return user.get("sub") if user else None


def get_user_email(event: Dict[str, Any]) -> Optional[str]:
    """
    Get the user email from the event.
    """
    user = get_user_from_event(event)
    return user.get("email") if user else None


def is_admin(event: Dict[str, Any]) -> bool:
    """
    Check if the current user is an admin.
    
    Checks in order:
    1. 'custom:role' claim in JWT
    2. 'cognito:groups' for admin groups
    3. Database 'admins' table lookup by email
    """
    user = get_user_from_event(event)
    if not user:
        return False
    
    # Check custom role claim
    role = user.get("custom:role", "")
    if role in ["admin", "super_admin", "content_admin"]:
        return True
    
    # Check Cognito groups
    groups = user.get("cognito:groups", [])
    if isinstance(groups, str):
        groups = [groups]
    
    admin_groups = ["admins", "admin", "super_admin", "content_admin"]
    if any(g in admin_groups for g in groups):
        return True
    
    # Check database admins table
    email = user.get("email")
    if email:
        try:
            from .db import execute_query
            result = execute_query(
                """
                SELECT a.role FROM admins a
                JOIN users u ON u.id = a.user_id
                WHERE u.email = %s
                """,
                (email,),
                fetch_one=True
            )
            if result:
                logger.info(f"User {email} is admin via database (role: {result.get('role')})")
                return True
        except Exception as e:
            logger.warning(f"Failed to check admin status in database: {e}")
    
    return False


def require_auth(handler: Callable) -> Callable:
    """
    Decorator that requires authentication.
    Returns 401 if user is not authenticated.
    """
    @wraps(handler)
    def wrapper(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
        user = get_user_from_event(event)
        if not user:
            return unauthorized_response("Authentication required")
        return handler(event, context)
    return wrapper


def require_admin(handler: Callable) -> Callable:
    """
    Decorator that requires admin privileges.
    Returns 401 if not authenticated, 403 if not admin.
    """
    @wraps(handler)
    def wrapper(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
        user = get_user_from_event(event)
        if not user:
            return unauthorized_response("Authentication required")
        if not is_admin(event):
            return forbidden_response("Admin privileges required")
        return handler(event, context)
    return wrapper

