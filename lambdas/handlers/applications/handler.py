"""
Applications API Lambda Handler

Endpoints:
- GET /applications/by-slug/{slug} - Get application ID by slug (public)
- GET /admin/applications - List user's applications with roles
- POST /admin/applications - Create new application (user becomes owner)
- GET /admin/applications/{id} - Get application details (requires access)
- PUT /admin/applications/{id} - Update application (owner only)
- DELETE /admin/applications/{id} - Delete application (owner only)
"""

import json
import logging
import uuid
from typing import Any, Dict, Optional
import sys
import os

from contentpub_shared.datastore import get_datastore
from contentpub_shared.auth import get_user_from_event, get_user_id, get_user_email
from contentpub_shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response, forbidden_response,
    validation_error_response, server_error_response
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize datastore
ds = get_datastore()


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Main Lambda handler."""
    logger.info(f"Received event: {json.dumps(event)}")
    
    http_method = event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("path", "") or event.get("rawPath", "")
    path_params = event.get("pathParameters") or {}
    
    try:
        # Public endpoint: Get application by slug (no auth required)
        if http_method == "GET" and "/by-slug/" in path:
            slug = path_params.get("slug") or path_params.get("id")
            if not slug:
                return error_response("Application slug is required", 400)
            return get_application_by_slug(slug)
        
        # All other application endpoints require authentication
        user = get_user_from_event(event)
        if not user:
            return unauthorized_response()
        
        if http_method == "GET":
            if path_params.get("id"):
                return get_application(event, path_params["id"])
            return list_user_applications(event)
        
        elif http_method == "POST":
            # Check for special action endpoints
            if "/approve" in path:
                return approve_application(event, path_params.get("id"))
            elif "/reject" in path:
                return reject_application(event, path_params.get("id"))
            return create_application(event)
        
        elif http_method == "PUT":
            if not path_params.get("id"):
                return error_response("Application ID required", 400)
            # Check for special action endpoints
            if "/set-tier" in path:
                return set_application_tier(event, path_params["id"])
            elif "/stripe-mode" in path:
                return set_stripe_mode(event, path_params["id"])
            return update_application(event, path_params["id"])
        
        elif http_method == "DELETE":
            if not path_params.get("id"):
                return error_response("Application ID required", 400)
            return delete_application(event, path_params["id"])
        
        elif http_method == "OPTIONS":
            return success_response()
        
        else:
            return error_response(f"Method {http_method} not allowed", 405)
    
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return server_error_response(str(e))


def get_application_by_slug(slug: str) -> Dict[str, Any]:
    """
    Get application ID and basic info by slug (public endpoint).
    
    This is useful for frontend apps to resolve a slug to an application ID
    which can then be used in the x-application-id header for subsequent requests.
    """
    application = ds.get_application_by_slug(slug)
    
    if not application or application.get('status') != 'active':
        return not_found_response("Application")
    
    # Return only public fields
    public_app = {
        'id': application['id'],
        'name': application['name'],
        'slug': application['slug'],
        'description': application.get('description'),
        'logo_url': application.get('logo_url'),
        'status': application['status']
    }
    
    return success_response(public_app)


def get_user_application_role(user_id: str, application_id: str) -> Optional[str]:
    """Get user's role for an application from embedded user.applications."""
    user = ds.get_user(user_id)
    if not user:
        return None
    
    applications = user.get('applications', {})
    app_info = applications.get(application_id)
    
    return app_info.get('role') if app_info else None


def list_user_applications(event: Dict[str, Any]) -> Dict[str, Any]:
    """List all applications the user has access to from embedded user.applications."""
    logger.info("Listing user applications")
    
    user_id = get_user_id(event)

    # Get user with embedded applications
    user = ds.get_user(user_id)
    if not user:
        return success_response({"items": [], "count": 0})
    
    applications_map = user.get('applications', {})
    
    # Fetch full application details for each application the user has access to
    applications = []
    for app_id, app_role_info in applications_map.items():
        app = ds.get_application(app_id)
        if app and app.get('status') != 'suspended':
            applications.append({
                'id': app['id'],
                'name': app['name'],
                'slug': app['slug'],
                'description': app.get('description'),
                'logo_url': app.get('logo_url'),
                'domain': app.get('domain'),
                'status': app['status'],
                'role': app_role_info.get('role'),
                'joined_at': app_role_info.get('joined_at')
            })
    
    # Sort by joined_at desc
    applications.sort(key=lambda x: x.get('joined_at', ''), reverse=True)

    logger.info(f"Found {len(applications)} applications for user")
    
    return success_response({
        "items": applications,
        "count": len(applications)
    })


def get_application(event: Dict[str, Any], application_id: str) -> Dict[str, Any]:
    """Get application details (requires access)."""
    user_id = get_user_id(event)
    
    # Check user has access to this application
    role = get_user_application_role(user_id, application_id)
    if not role:
        return forbidden_response("You do not have access to this application")
    
    application = ds.get_application(application_id)
    
    if not application:
        return not_found_response("Application")
    
    # Count members, products, memberships from embedded contributors
    member_count = len(application.get('contributors', {}))
    
    # For products and memberships, we need to query (or could cache these counts)
    # For now, let's do a simple list to get counts
    products, product_count = ds.list_products(application_id, limit=1, offset=0)
    memberships, membership_count = ds.list_memberships(application_id, limit=1, offset=0)
    
    application["member_count"] = member_count
    application["product_count"] = product_count
    application["membership_count"] = membership_count
    application["your_role"] = role
    
    return success_response(application)


def create_application(event: Dict[str, Any]) -> Dict[str, Any]:
    """Create a new application (user becomes owner)."""
    user_id = get_user_id(event)
    user_email = get_user_email(event)
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    # Validate required fields
    errors = []
    if not body.get("name"):
        errors.append("name is required")
    if not body.get("slug"):
        errors.append("slug is required")
    
    if errors:
        return validation_error_response(errors)
    
    # Validate slug format (alphanumeric and hyphens only)
    slug = body["slug"].lower()
    if not slug.replace("-", "").isalnum():
        return error_response("slug must contain only letters, numbers, and hyphens", 400)
    
    # Check slug uniqueness
    existing = ds.get_application_by_slug(slug)
    if existing:
        return error_response("Application with this slug already exists", 409)
    
    # Ensure user exists
    user = ds.get_user(user_id)
    if not user:
        # Create user record
        user = ds.create_user({
            'id': user_id,
            'email': user_email,
            'name': body.get("owner_name", "App Owner")
        })
    
    # Create application with user as first contributor
    app_id = str(uuid.uuid4())
    joined_at = ds.dynamodb._get_timestamp() if hasattr(ds, 'dynamodb') else None
    
    application = ds.create_application({
        'id': app_id,
        'name': body["name"],
        'slug': slug,
        'description': body.get("description"),
        'logo_url': body.get("logo_url"),
        'domain': body.get("domain"),
        'settings': body.get("settings", {}),
        'status': body.get("status", "active"),
        'contributors': {
            user_id: {
                'role': 'owner',
                'joined_at': joined_at
            }
        }
    })
    
    # Add application to user's applications
    ds.add_user_application(user_id, app_id, 'owner')
    
    logger.info(f"Created application {app_id} with user {user_id} as owner")
    
    application["your_role"] = "owner"
    
    return created_response(application)


def update_application(event: Dict[str, Any], application_id: str) -> Dict[str, Any]:
    """Update an application (owner only)."""
    user_id = get_user_id(event)
    
    # Check user is owner
    role = get_user_application_role(user_id, application_id)
    if role != "owner":
        return forbidden_response("Only the owner can update the application")
    
    # Check application exists
    existing = ds.get_application(application_id)
    if not existing:
        return not_found_response("Application")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    # Build updates
    updates = {}
    
    if "name" in body:
        updates["name"] = body["name"]
    
    if "slug" in body:
        slug = body["slug"].lower()
        if not slug.replace("-", "").isalnum():
            return error_response("slug must contain only letters, numbers, and hyphens", 400)
        
        # Check slug uniqueness
        slug_check = ds.get_application_by_slug(slug)
        if slug_check and slug_check['id'] != application_id:
            return error_response("Application with this slug already exists", 409)
        
        updates["slug"] = slug
    
    if "description" in body:
        updates["description"] = body["description"]
    
    if "logo_url" in body:
        updates["logo_url"] = body["logo_url"]
    
    if "domain" in body:
        updates["domain"] = body["domain"]
    
    if "settings" in body:
        updates["settings"] = body["settings"]
    
    if "status" in body:
        if body["status"] not in ["active", "inactive"]:
            return error_response("status must be 'active' or 'inactive'", 400)
        updates["status"] = body["status"]
    
    if not updates:
        return error_response("No fields to update")
    
    application = ds.update_application(application_id, updates)
    application["your_role"] = "owner"
    
    return success_response(application)


def delete_application(event: Dict[str, Any], application_id: str) -> Dict[str, Any]:
    """Delete an application (owner only)."""
    user_id = get_user_id(event)
    
    # Check user is owner
    role = get_user_application_role(user_id, application_id)
    if role != "owner":
        return forbidden_response("Only the owner can delete the application")
    
    # Check application exists
    existing = ds.get_application(application_id)
    if not existing:
        return not_found_response("Application")
    
    # Delete application
    ds.delete_application(application_id)
    
    # Also remove from all users' applications
    contributors = existing.get('contributors', {})
    for contributor_id in contributors.keys():
        ds.remove_user_application(contributor_id, application_id)
    
    return success_response(message=f"Application '{existing['name']}' deleted successfully")


# ============================================================================
# PLATFORM ADMIN FUNCTIONS (for approving/rejecting tenant applications)
# ============================================================================

def is_platform_admin(event: Dict[str, Any]) -> bool:
    """
    Check if the current user is a platform admin.
    Platform admins can approve/reject applications and set tiers.
    """
    from contentpub_shared.auth import is_admin
    return is_admin(event)


def approve_application(event: Dict[str, Any], application_id: str) -> Dict[str, Any]:
    """
    Approve an application for payments (platform admin only).
    POST /admin/applications/{id}/approve
    """
    if not application_id:
        return error_response("Application ID required", 400)
    
    if not is_platform_admin(event):
        return forbidden_response("Platform admin privileges required")
    
    user_id = get_user_id(event)
    
    # Check application exists
    application = ds.get_application(application_id)
    if not application:
        return not_found_response("Application")
    
    # Update approval status
    from datetime import datetime
    result = ds.update_application(application_id, {
        'approval_status': 'approved',
        'approved_at': datetime.utcnow().isoformat(),
        'approved_by': user_id,
        'rejection_reason': None
    })
    
    logger.info(f"Application {application_id} approved by {user_id}")
    
    return success_response({
        "message": f"Application '{application['name']}' approved for payments",
        "application": result,
    })


def reject_application(event: Dict[str, Any], application_id: str) -> Dict[str, Any]:
    """
    Reject an application for payments (platform admin only).
    POST /admin/applications/{id}/reject
    """
    if not application_id:
        return error_response("Application ID required", 400)
    
    if not is_platform_admin(event):
        return forbidden_response("Platform admin privileges required")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        body = {}
    
    reason = body.get("reason", "")
    
    # Check application exists
    application = ds.get_application(application_id)
    if not application:
        return not_found_response("Application")
    
    # Update approval status
    result = ds.update_application(application_id, {
        'approval_status': 'rejected',
        'rejection_reason': reason,
        'stripe_mode': 'none'
    })
    
    logger.info(f"Application {application_id} rejected: {reason}")
    
    return success_response({
        "message": f"Application '{application['name']}' rejected",
        "application": result,
    })


def set_application_tier(event: Dict[str, Any], application_id: str) -> Dict[str, Any]:
    """
    Set the fee tier for an application (platform admin only).
    PUT /admin/applications/{id}/set-tier
    """
    if not application_id:
        return error_response("Application ID required", 400)
    
    if not is_platform_admin(event):
        return forbidden_response("Platform admin privileges required")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body", 400)
    
    fee_tier = body.get("fee_tier")
    valid_tiers = ["bronze", "silver", "gold", "custom"]
    
    if fee_tier not in valid_tiers:
        return error_response(f"fee_tier must be one of: {', '.join(valid_tiers)}", 400)
    
    # Check application exists
    application = ds.get_application(application_id)
    if not application:
        return not_found_response("Application")
    
    # Build updates
    updates = {"fee_tier": fee_tier}
    
    # Handle custom tier fees
    if fee_tier == "custom":
        custom_platform = body.get("custom_platform_fee_percent")
        custom_connect = body.get("custom_connect_fee_percent")
        
        if custom_platform is not None:
            updates["custom_platform_fee_percent"] = custom_platform
        if custom_connect is not None:
            updates["custom_connect_fee_percent"] = custom_connect
    
    result = ds.update_application(application_id, updates)
    
    logger.info(f"Application {application_id} tier set to {fee_tier}")
    
    return success_response({
        "message": f"Fee tier updated to '{fee_tier}'",
        "application": result,
    })


# ============================================================================
# TENANT OWNER FUNCTIONS (for choosing stripe mode)
# ============================================================================

def set_stripe_mode(event: Dict[str, Any], application_id: str) -> Dict[str, Any]:
    """
    Set the Stripe mode for an application (owner only).
    PUT /admin/applications/{id}/stripe-mode
    
    Options:
    - 'platform': Use platform's Stripe account (higher fees)
    - 'connect': Use own Stripe account via Connect (lower fees)
    """
    if not application_id:
        return error_response("Application ID required", 400)
    
    user_id = get_user_id(event)
    
    # Check user is owner
    role = get_user_application_role(user_id, application_id)
    if role != "owner":
        return forbidden_response("Only the owner can change Stripe mode")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body", 400)
    
    stripe_mode = body.get("stripe_mode")
    valid_modes = ["platform", "connect"]
    
    if stripe_mode not in valid_modes:
        return error_response(f"stripe_mode must be one of: {', '.join(valid_modes)}", 400)
    
    # Get application with approval status
    application = ds.get_application(application_id)
    if not application:
        return not_found_response("Application")
    
    # Check if approved
    if application.get("approval_status") not in ("auto_approved", "approved"):
        return error_response(
            "Cannot change Stripe mode until application is approved for payments", 
            400
        )
    
    # If switching to connect mode, check if Connect account is set up
    if stripe_mode == "connect":
        if not application.get("stripe_account_id") or not application.get("stripe_onboarding_complete"):
            return error_response(
                "Please complete Stripe Connect onboarding before switching to Connect mode. "
                "Use POST /admin/stripe/connect to start onboarding.",
                400
            )
    
    # Update mode
    result = ds.update_application(application_id, {"stripe_mode": stripe_mode})
    
    logger.info(f"Application {application_id} stripe_mode set to {stripe_mode}")
    
    # Get fee info
    from contentpub_shared.fee_config import get_tier_info
    tier_info = get_tier_info(result.get("fee_tier", "bronze"))
    
    return success_response({
        "message": f"Stripe mode changed to '{stripe_mode}'",
        "application": result,
        "fee_info": tier_info,
    })
