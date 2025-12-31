"""
Application context utilities for multi-tenancy support.

This module provides helpers for:
- Extracting application_id from request headers
- Validating user access to applications
- Checking admin privileges per application
"""

import logging
from typing import Any, Dict, Optional, Tuple
from functools import wraps

from .auth import get_user_from_event, get_user_id
from .response import error_response, forbidden_response, unauthorized_response
from .datastore import get_datastore

logger = logging.getLogger()

# Header name for application ID
APPLICATION_HEADER = "x-application-id"


def get_application_id(event: Dict[str, Any]) -> Optional[str]:
    """
    Extract application_id from request headers.
    
    Checks both lowercase and mixed-case header names.
    
    Returns:
        Application ID string or None if not provided
    """
    headers = event.get("headers") or {}
    
    # API Gateway normalizes headers to lowercase for HTTP API
    # but REST API may preserve case
    app_id = (
        headers.get(APPLICATION_HEADER) or
        headers.get(APPLICATION_HEADER.lower()) or
        headers.get("X-Application-Id") or
        headers.get("X-Application-ID")
    )
    
    return app_id


def get_user_application_role(user_id: str, application_id: str) -> Optional[str]:
    """
    Get the user's role for a specific application from the database.
    
    Args:
        user_id: Cognito sub (user ID from JWT) - must match users.id
        application_id: Application UUID
    
    Returns:
        Role string ('owner', 'admin', 'editor', 'viewer', 'user') or None if no access
    """
    if not user_id or not application_id:
        return None
    
    try:
        ds = get_datastore()
        user = ds.get_user(user_id)
        # Platform-level contributor override (admin/editor)
        platform_role = user.get("contributor") if user else None
        if platform_role in ("admin", "editor", "owner"):
            return "admin"
        role = None
        if user:
            role = (
                (user.get("applications") or {})
                .get(application_id, {})
                .get("role")
            )
        if role:
            return role
        # Fallback: check application contributors map
        app = ds.get_application(application_id)
        if app:
            contributors = app.get("contributors") or {}
            contrib = contributors.get(user_id)
            if contrib:
                role = contrib.get("role")
        return role
    except Exception as e:
        logger.error(f"Failed to get user application role: {e}")
        return None


def is_application_owner(event: Dict[str, Any], application_id: Optional[str] = None) -> bool:
    """
    Check if the current user is the owner of the specified application.
    
    Args:
        event: Lambda event
        application_id: Application ID (will be extracted from headers if not provided)
    
    Returns:
        True if user is owner for this application
    """
    if application_id is None:
        application_id = get_application_id(event)
    
    if not application_id:
        return False
    
    user_id = get_user_id(event)
    if not user_id:
        return False
    
    role = get_user_application_role(user_id, application_id)
    return role == "owner"


def is_application_admin(event: Dict[str, Any], application_id: Optional[str] = None) -> bool:
    """
    Check if the current user is an admin for the specified application.
    
    Admin roles: 'owner', 'admin'
    
    Args:
        event: Lambda event
        application_id: Application ID (will be extracted from headers if not provided)
    
    Returns:
        True if user is admin for this application
    """
    if application_id is None:
        application_id = get_application_id(event)
    
    if not application_id:
        return False
    
    user_id = get_user_id(event)
    if not user_id:
        return False
    
    role = get_user_application_role(user_id, application_id)
    return role in ("owner", "admin")


def is_application_editor(event: Dict[str, Any], application_id: Optional[str] = None) -> bool:
    """
    Check if the current user can edit content in the application.
    
    Editor roles: 'owner', 'admin', 'editor'
    """
    if application_id is None:
        application_id = get_application_id(event)
    
    if not application_id:
        return False
    
    user_id = get_user_id(event)
    if not user_id:
        return False
    
    role = get_user_application_role(user_id, application_id)
    return role in ("owner", "admin", "editor")


def has_application_access(event: Dict[str, Any], application_id: Optional[str] = None) -> bool:
    """
    Check if the current user has any access to the application.
    """
    if application_id is None:
        application_id = get_application_id(event)
    
    if not application_id:
        return False
    
    user_id = get_user_id(event)
    if not user_id:
        # For public endpoints, check if application exists and is active
        try:
            ds = get_datastore()
            app = ds.get_application(application_id)
            return app is not None and app.get("status") in (None, "active", "published", "enabled")
        except Exception:
            return False
    
    role = get_user_application_role(user_id, application_id)
    return role is not None


def get_application_context(event: Dict[str, Any]) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """
    Get full application context from the event.
    
    Returns:
        Tuple of (application_id, user_id, user_role)
    """
    application_id = get_application_id(event)
    user_id = get_user_id(event)
    
    if not application_id or not user_id:
        return application_id, user_id, None
    
    role = get_user_application_role(user_id, application_id)
    return application_id, user_id, role


def require_application(handler):
    """
    Decorator that requires a valid application_id header.
    Returns 400 if application_id header is missing.
    """
    @wraps(handler)
    def wrapper(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
        application_id = get_application_id(event)
        if not application_id:
            return error_response(
                f"Missing required header: {APPLICATION_HEADER}",
                400
            )
        return handler(event, context)
    return wrapper


def require_application_access(handler):
    """
    Decorator that requires user to have access to the application.
    Returns 400 if no application_id, 403 if no access.
    """
    @wraps(handler)
    def wrapper(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
        application_id = get_application_id(event)
        if not application_id:
            return error_response(
                f"Missing required header: {APPLICATION_HEADER}",
                400
            )
        
        if not has_application_access(event, application_id):
            return forbidden_response(
                f"You do not have access to application: {application_id}"
            )
        
        return handler(event, context)
    return wrapper


def require_application_admin(handler):
    """
    Decorator that requires user to be an admin for the application.
    Returns 400 if no application_id, 401 if not authenticated, 403 if not admin.
    """
    @wraps(handler)
    def wrapper(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
        application_id = get_application_id(event)
        if not application_id:
            return error_response(
                f"Missing required header: {APPLICATION_HEADER}",
                400
            )
        
        user = get_user_from_event(event)
        if not user:
            return unauthorized_response("Authentication required")
        
        if not is_application_admin(event, application_id):
            return forbidden_response(
                f"Admin privileges required for application: {application_id}"
            )
        
        return handler(event, context)
    return wrapper


def require_application_editor(handler):
    """
    Decorator that requires user to be an editor for the application.
    Returns 400 if no application_id, 401 if not authenticated, 403 if not editor.
    """
    @wraps(handler)
    def wrapper(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
        application_id = get_application_id(event)
        if not application_id:
            return error_response(
                f"Missing required header: {APPLICATION_HEADER}",
                400
            )
        
        user = get_user_from_event(event)
        if not user:
            return unauthorized_response("Authentication required")
        
        if not is_application_editor(event, application_id):
            return forbidden_response(
                f"Editor privileges required for application: {application_id}"
            )
        
        return handler(event, context)
    return wrapper

