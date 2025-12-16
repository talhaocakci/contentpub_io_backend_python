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
from typing import Any, Dict
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.db import execute_query, execute_insert, execute_update, execute_delete
from shared.auth import get_user_from_event, get_user_id, get_user_email
from shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response, forbidden_response,
    validation_error_response, server_error_response
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)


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
    application = execute_query(
        """
        SELECT 
            id,
            name,
            slug,
            description,
            logo_url,
            status
        FROM applications
        WHERE slug = %s AND status = 'active'
        """,
        (slug,),
        fetch_one=True
    )
    
    if not application:
        return not_found_response("Application")
    
    return success_response(application)


def get_user_application_role(user_id: str, application_id: str) -> str:
    """Get user's role for an application."""
    result = execute_query(
        """
        SELECT role FROM user_applications 
        WHERE user_id = %s::uuid AND application_id = %s::uuid
        """,
        (user_id, application_id),
        fetch_one=True
    )
    return result["role"] if result else None


def list_user_applications(event: Dict[str, Any]) -> Dict[str, Any]:
    """List all applications the user has access to."""
    
    logger.info(f"gonna start get_user_id")
    
    user_id = get_user_id(event)

    logger.info(f"gonna start get_user_application_list" )

    
    query = """
        SELECT 
            a.id,
            a.name,
            a.slug,
            a.description,
            a.logo_url,
            a.domain,
            a.status,
            ua.role,
            ua.created_at as joined_at
        FROM user_applications ua
        JOIN applications a ON a.id = ua.application_id
        WHERE ua.user_id = %s::uuid
          AND a.status != 'suspended'
        ORDER BY ua.created_at DESC
    """
    
    applications = execute_query(query, (user_id,))

    logger.info(f"completed get_user_application_list" )
    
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
    
    query = """
        SELECT 
            a.id,
            a.name,
            a.slug,
            a.description,
            a.logo_url,
            a.domain,
            a.settings,
            a.status,
            a.created_at,
            a.updated_at,
            (
                SELECT COUNT(*)::int FROM user_applications ua 
                WHERE ua.application_id = a.id
            ) as member_count,
            (
                SELECT COUNT(*)::int FROM products p 
                WHERE p.application_id = a.id
            ) as product_count,
            (
                SELECT COUNT(*)::int FROM memberships m 
                WHERE m.application_id = a.id
            ) as membership_count
        FROM applications a
        WHERE a.id = %s
    """
    
    application = execute_query(query, (application_id,), fetch_one=True)
    
    if not application:
        return not_found_response("Application")
    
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
    existing = execute_query(
        "SELECT id FROM applications WHERE slug = %s",
        (slug,),
        fetch_one=True
    )
    if existing:
        return error_response("Application with this slug already exists", 409)
    
    # Ensure user exists in users table (use Cognito sub as user id)
    user_check = execute_query(
        "SELECT id FROM users WHERE id = %s::uuid",
        (user_id,),
        fetch_one=True
    )
    if not user_check:
        # Create user record with Cognito sub as id
        execute_insert(
            """
            INSERT INTO users (id, email, name)
            VALUES (%s::uuid, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (user_id, user_email, body.get("owner_name", "App Owner")),
            returning=False
        )
    
    # Create application
    app_query = """
        INSERT INTO applications (name, slug, description, logo_url, domain, settings, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id, name, slug, description, logo_url, domain, status, created_at
    """
    
    application = execute_insert(app_query, (
        body["name"],
        slug,
        body.get("description"),
        body.get("logo_url"),
        body.get("domain"),
        json.dumps(body.get("settings", {})),
        body.get("status", "active")
    ))
    
    # Add user as owner of the new application
    execute_insert(
        """
        INSERT INTO user_applications (user_id, application_id, role)
        VALUES (%s::uuid, %s, 'owner')
        """,
        (user_id, application["id"]),
        returning=False
    )
    
    logger.info(f"Created application {application['id']} with user {user_id} as owner")
    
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
    existing = execute_query(
        "SELECT id, slug FROM applications WHERE id = %s",
        (application_id,),
        fetch_one=True
    )
    if not existing:
        return not_found_response("Application")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    # Build update query
    updates = []
    params = []
    
    if "name" in body:
        updates.append("name = %s")
        params.append(body["name"])
    
    if "slug" in body:
        slug = body["slug"].lower()
        if not slug.replace("-", "").isalnum():
            return error_response("slug must contain only letters, numbers, and hyphens", 400)
        
        # Check slug uniqueness
        slug_check = execute_query(
            "SELECT id FROM applications WHERE slug = %s AND id != %s",
            (slug, application_id),
            fetch_one=True
        )
        if slug_check:
            return error_response("Application with this slug already exists", 409)
        
        updates.append("slug = %s")
        params.append(slug)
    
    if "description" in body:
        updates.append("description = %s")
        params.append(body["description"])
    
    if "logo_url" in body:
        updates.append("logo_url = %s")
        params.append(body["logo_url"])
    
    if "domain" in body:
        updates.append("domain = %s")
        params.append(body["domain"])
    
    if "settings" in body:
        updates.append("settings = %s")
        params.append(json.dumps(body["settings"]))
    
    if "status" in body:
        if body["status"] not in ["active", "inactive"]:
            return error_response("status must be 'active' or 'inactive'", 400)
        updates.append("status = %s")
        params.append(body["status"])
    
    if not updates:
        return error_response("No fields to update")
    
    params.append(application_id)
    
    query = f"""
        UPDATE applications
        SET {", ".join(updates)}, updated_at = NOW()
        WHERE id = %s
        RETURNING id, name, slug, description, logo_url, domain, settings, status, created_at, updated_at
    """
    
    application = execute_update(query, tuple(params))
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
    existing = execute_query(
        "SELECT id, name FROM applications WHERE id = %s",
        (application_id,),
        fetch_one=True
    )
    if not existing:
        return not_found_response("Application")
    
    # Delete application (cascades to user_applications and all entities)
    execute_delete("DELETE FROM applications WHERE id = %s", (application_id,))
    
    return success_response(message=f"Application '{existing['name']}' deleted successfully")


# ============================================================================
# PLATFORM ADMIN FUNCTIONS (for approving/rejecting tenant applications)
# ============================================================================

def is_platform_admin(event: Dict[str, Any]) -> bool:
    """
    Check if the current user is a platform admin.
    Platform admins can approve/reject applications and set tiers.
    """
    from shared.auth import is_admin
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
    application = execute_query(
        "SELECT id, name, approval_status FROM applications WHERE id = %s",
        (application_id,),
        fetch_one=True
    )
    if not application:
        return not_found_response("Application")
    
    # Update approval status
    result = execute_update(
        """
        UPDATE applications
        SET approval_status = 'approved',
            approved_at = NOW(),
            approved_by = %s::uuid,
            rejection_reason = NULL,
            updated_at = NOW()
        WHERE id = %s
        RETURNING id, name, approval_status, approved_at
        """,
        (user_id, application_id)
    )
    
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
    application = execute_query(
        "SELECT id, name FROM applications WHERE id = %s",
        (application_id,),
        fetch_one=True
    )
    if not application:
        return not_found_response("Application")
    
    # Update approval status
    result = execute_update(
        """
        UPDATE applications
        SET approval_status = 'rejected',
            rejection_reason = %s,
            stripe_mode = 'none',
            updated_at = NOW()
        WHERE id = %s
        RETURNING id, name, approval_status, rejection_reason
        """,
        (reason, application_id)
    )
    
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
    application = execute_query(
        "SELECT id, name FROM applications WHERE id = %s",
        (application_id,),
        fetch_one=True
    )
    if not application:
        return not_found_response("Application")
    
    # Build update
    updates = ["fee_tier = %s"]
    params = [fee_tier]
    
    # Handle custom tier fees
    if fee_tier == "custom":
        custom_platform = body.get("custom_platform_fee_percent")
        custom_connect = body.get("custom_connect_fee_percent")
        
        if custom_platform is not None:
            updates.append("custom_platform_fee_percent = %s")
            params.append(custom_platform)
        if custom_connect is not None:
            updates.append("custom_connect_fee_percent = %s")
            params.append(custom_connect)
    
    params.append(application_id)
    
    result = execute_update(
        f"""
        UPDATE applications
        SET {", ".join(updates)}, updated_at = NOW()
        WHERE id = %s
        RETURNING id, name, fee_tier, custom_platform_fee_percent, custom_connect_fee_percent
        """,
        tuple(params)
    )
    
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
    application = execute_query(
        """
        SELECT id, name, approval_status, stripe_account_id, stripe_onboarding_complete
        FROM applications WHERE id = %s
        """,
        (application_id,),
        fetch_one=True
    )
    if not application:
        return not_found_response("Application")
    
    # Check if approved
    if application["approval_status"] not in ("auto_approved", "approved"):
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
    result = execute_update(
        """
        UPDATE applications
        SET stripe_mode = %s, updated_at = NOW()
        WHERE id = %s
        RETURNING id, name, stripe_mode, fee_tier, approval_status
        """,
        (stripe_mode, application_id)
    )
    
    logger.info(f"Application {application_id} stripe_mode set to {stripe_mode}")
    
    # Get fee info
    from shared.fee_config import get_tier_info
    tier_info = get_tier_info(result.get("fee_tier", "bronze"))
    
    return success_response({
        "message": f"Stripe mode changed to '{stripe_mode}'",
        "application": result,
        "fee_info": tier_info,
    })

