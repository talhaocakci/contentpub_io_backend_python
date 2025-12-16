"""
User API Lambda Handler

Endpoints:
- GET /user/applications - Get user's applications with roles
- GET /user/purchases - Get user's purchase history
- GET /user/memberships - Get user's active memberships
- POST /user/memberships/{id}/cancel - Cancel a membership subscription
- GET /user/access/{content_id} - Check if user has access to content
- GET /user/progress - Get user's content progress
- PUT /user/progress/{content_id} - Update progress on content
"""

import json
import logging
from typing import Any, Dict
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.db import execute_query, execute_insert, execute_update
from shared.auth import get_user_from_event, get_user_id
from shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response,
    paginated_response, server_error_response
)
from shared.stripe_utils import cancel_subscription

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Main Lambda handler."""
    logger.info(f"Received event: {json.dumps(event)}")
    
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    http_method = event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("path") or event.get("rawPath", "")
    path_params = event.get("pathParameters") or {}
    
    try:
        # Route based on path
        if "/admin/applications" in path or "/user/applications" in path:
            return get_user_applications(event)
        
        elif "/user/purchases" in path:
            return get_user_purchases(event)
        
        elif "/user/memberships/" in path and path.endswith("/cancel") and http_method == "POST":
            return cancel_user_membership(event)
        
        elif "/user/memberships" in path:
            return get_user_memberships(event)
        
        elif "/user/access" in path:
            # New route: /user/access/{app-slug}/{content-id}
            app_slug = path_params.get("app-slug") or path_params.get("app_slug")
            content_id = path_params.get("content-id") or path_params.get("content_id") or path_params.get("id")
            if app_slug and content_id:
                return check_user_access(event, app_slug, content_id)
            elif not app_slug:
                return error_response("Application slug required", 400)
            return error_response("Content ID required", 400)
        
        elif "/user/progress" in path:
            content_id = path_params.get("content_id") or path_params.get("id")
            if http_method == "GET":
                if content_id:
                    return get_content_progress(event, content_id)
                return get_all_progress(event)
            elif http_method == "PUT" and content_id:
                return update_progress(event, content_id)
        
        elif http_method == "OPTIONS":
            return success_response()
        
        return error_response("Endpoint not found", 404)
    
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return server_error_response(str(e))


def get_user_applications(event: Dict[str, Any]) -> Dict[str, Any]:
    """Get all applications the user has access to with their roles."""
    user_id = get_user_id(event)
    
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
        WHERE ua.user_id = %s
          AND a.status = 'active'
        ORDER BY ua.created_at DESC
    """
    
    applications = execute_query(query, (user_id,))
    
    return success_response({
        "items": applications,
        "count": len(applications)
    })


def get_user_purchases(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Get user's purchase history.
    
    Query params:
    - membership_id: Filter by specific membership (optional)
    - page: Page number (default: 1)
    - page_size: Items per page (default: 20, max: 100)
    """
    user_id = get_user_id(event)
    query_params = event.get("queryStringParameters") or {}
    
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 20)), 100)
    offset = (page - 1) * page_size
    membership_id = query_params.get("membership_id")
    
    # Build WHERE clause
    where_clauses = ["p.user_id = %s"]
    params = [user_id]
    
    if membership_id:
        where_clauses.append("p.membership_id = %s")
        params.append(membership_id)
    
    where_clause = " AND ".join(where_clauses)
    
    # Get total count
    count_result = execute_query(
        f"SELECT COUNT(*) as total FROM purchases p WHERE {where_clause}",
        tuple(params),
        fetch_one=True
    )
    total = count_result["total"] if count_result else 0
    
    # Get purchases
    query = f"""
        SELECT 
            p.id, p.product_id, p.membership_id,
            p.amount, p.discount_amount, p.final_amount,
            p.status, p.created_at, p.expires_at,
            prod.name as product_name,
            prod.thumbnail_url as product_thumbnail,
            m.name as membership_name,
            c.code as coupon_code
        FROM purchases p
        LEFT JOIN products prod ON prod.id = p.product_id
        LEFT JOIN memberships m ON m.id = p.membership_id
        LEFT JOIN coupons c ON c.id = p.coupon_id
        WHERE {where_clause}
        ORDER BY p.created_at DESC
        LIMIT %s OFFSET %s
    """
    
    params.extend([page_size, offset])
    purchases = execute_query(query, tuple(params))
    
    return paginated_response(purchases, total, page, page_size)


def get_user_memberships(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Get user's active memberships with all products included in each membership.
    
    Returns only memberships purchased by the user (not direct product purchases).
    Each membership includes the complete list of products it grants access to.
    """
    user_id = get_user_id(event)
    
    # Query active membership purchases with all included products
    query = """
        SELECT 
            pur.id as purchase_id,
            pur.membership_id,
            pur.expires_at,
            pur.created_at as purchased_at,
            pur.status,
            pur.billing_period,
            m.name,
            m.slug,
            m.description,
            (
                SELECT json_agg(json_build_object(
                    'id', p.id,
                    'name', p.name,
                    'slug', p.slug,
                    'description', p.description,
                    'thumbnail_url', p.thumbnail_url,
                    'status', p.status
                ) ORDER BY p.name)
                FROM membership_products mp
                JOIN products p ON p.id = mp.product_id
                WHERE mp.membership_id = pur.membership_id
            ) as products
        FROM purchases pur
        JOIN memberships m ON m.id = pur.membership_id
        WHERE pur.user_id = %s
          AND pur.membership_id IS NOT NULL
          AND pur.status = 'completed'
          AND (pur.expires_at IS NULL OR pur.expires_at > NOW())
        ORDER BY pur.created_at DESC
    """
    
    results = execute_query(query, (user_id,))
    
    from datetime import datetime, timezone
    
    memberships = []
    
    for row in results:
        membership = {
            "id": str(row.get("membership_id")),
            "name": row.get("name"),
            "slug": row.get("slug"),
            "description": row.get("description"),
            "purchased_at": row.get("purchased_at").isoformat() if row.get("purchased_at") else None,
            "expires_at": row.get("expires_at").isoformat() if row.get("expires_at") else None,
            "billing_period": row.get("billing_period"),
            "products": row.get("products") or []
        }
        
        # Calculate days remaining for expiring memberships
        if row.get("expires_at"):
            now = datetime.now(timezone.utc)
            expires = row.get("expires_at")
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            
            days_remaining = (expires - now).days
            membership["days_remaining"] = max(0, days_remaining)
            
            # Set status based on expiration
            if days_remaining < 0:
                membership["status"] = "expired"
            elif days_remaining <= 7:
                membership["status"] = "expiring_soon"
            else:
                membership["status"] = "active"
        else:
            membership["days_remaining"] = None
            membership["status"] = "active"  # Lifetime access
        
        memberships.append(membership)
    
    return success_response({
        "memberships": memberships,
        "total": len(memberships)
    })


def check_user_access(event: Dict[str, Any], app_slug: str, content_id: str) -> Dict[str, Any]:
    """
    Check if user has access to specific content within an application.
    
    Access is granted via:
    1. Product purchase - user bought a product that offers this content
    2. Membership purchase - user bought a membership that includes a product offering this content
    
    Returns detailed response with has_access boolean and lists of granting products/memberships.
    """
    user_id = get_user_id(event)
    
    # Resolve app_slug -> application_id
    app = execute_query(
        "SELECT id FROM applications WHERE slug = %s AND status = 'active'",
        (app_slug,),
        fetch_one=True
    )
    if not app:
        return not_found_response("Application")
    
    application_id = app["id"]
    
    # Get content info (scoped by application)
    content = execute_query(
        "SELECT id, type, title FROM contents WHERE id = %s AND application_id = %s",
        (content_id, application_id),
        fetch_one=True
    )
    
    if not content:
        return not_found_response("Content")
    
    # Check 1: Product purchases granting access (via product_contents, scoped by application)
    granting_products = execute_query("""
        SELECT DISTINCT p.id, p.name, pur.expires_at
        FROM purchases pur
        JOIN product_contents pc ON pc.product_id = pur.product_id
        JOIN products p ON p.id = pur.product_id
        WHERE pur.user_id = %s 
          AND pc.content_id = %s 
          AND pur.application_id = %s
          AND pur.status = 'completed'
          AND pur.product_id IS NOT NULL
          AND (pur.expires_at IS NULL OR pur.expires_at > NOW())
    """, (user_id, content_id, application_id))
    
    # Check 2: Membership purchases granting access (via membership_products -> product_contents, scoped by application)
    granting_memberships = execute_query("""
        SELECT DISTINCT m.id, m.name, pur.expires_at
        FROM purchases pur
        JOIN membership_products mp ON mp.membership_id = pur.membership_id
        JOIN product_contents pc ON pc.product_id = mp.product_id
        JOIN memberships m ON m.id = pur.membership_id
        WHERE pur.user_id = %s
          AND pc.content_id = %s
          AND pur.application_id = %s
          AND pur.status = 'completed'
          AND pur.membership_id IS NOT NULL
          AND (pur.expires_at IS NULL OR pur.expires_at > NOW())
    """, (user_id, content_id, application_id))
    
    # Determine access
    has_access = len(granting_products) > 0 or len(granting_memberships) > 0
    
    # Format response with expiration info
    products_response = [
        {
            "id": str(p["id"]),
            "name": p["name"],
            "expires_at": p["expires_at"].isoformat() if p["expires_at"] else None
        }
        for p in granting_products
    ]
    
    memberships_response = [
        {
            "id": str(m["id"]),
            "name": m["name"],
            "expires_at": m["expires_at"].isoformat() if m["expires_at"] else None
        }
        for m in granting_memberships
    ]
    
    return success_response({
        "has_access": has_access,
        "content_id": content_id,
        "content_title": content["title"],
        "granting_products": products_response,
        "granting_memberships": memberships_response
    })


def get_all_progress(event: Dict[str, Any]) -> Dict[str, Any]:
    """Get all content progress for user."""
    user_id = get_user_id(event)
    query_params = event.get("queryStringParameters") or {}
    
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 50)), 100)
    offset = (page - 1) * page_size
    
    count_result = execute_query(
        "SELECT COUNT(*) as total FROM user_content_progress WHERE user_id = %s",
        (user_id,),
        fetch_one=True
    )
    total = count_result["total"] if count_result else 0
    
    query = """
        SELECT 
            ucp.content_id,
            ucp.progress_percent,
            ucp.completed,
            ucp.last_position,
            ucp.updated_at,
            c.type,
            c.title,
            c.thumbnail_url
        FROM user_content_progress ucp
        JOIN contents c ON c.id = ucp.content_id
        WHERE ucp.user_id = %s
        ORDER BY ucp.updated_at DESC
        LIMIT %s OFFSET %s
    """
    
    progress = execute_query(query, (user_id, page_size, offset))
    
    return paginated_response(progress, total, page, page_size)


def get_content_progress(event: Dict[str, Any], content_id: str) -> Dict[str, Any]:
    """Get progress for specific content."""
    user_id = get_user_id(event)
    
    query = """
        SELECT 
            ucp.content_id,
            ucp.progress_percent,
            ucp.completed,
            ucp.last_position,
            ucp.updated_at,
            c.type,
            c.title
        FROM user_content_progress ucp
        JOIN contents c ON c.id = ucp.content_id
        WHERE ucp.user_id = %s AND ucp.content_id = %s
    """
    
    progress = execute_query(query, (user_id, content_id), fetch_one=True)
    
    if not progress:
        # Return default progress
        content = execute_query(
            "SELECT id, type, title FROM contents WHERE id = %s",
            (content_id,),
            fetch_one=True
        )
        if not content:
            return not_found_response("Content")
        
        return success_response({
            "content_id": content_id,
            "type": content["type"],
            "title": content["title"],
            "progress_percent": 0,
            "completed": False,
            "last_position": None
        })
    
    return success_response(progress)


def update_progress(event: Dict[str, Any], content_id: str) -> Dict[str, Any]:
    """Update progress on content."""
    user_id = get_user_id(event)
    
    # Verify content exists
    content = execute_query(
        "SELECT id FROM contents WHERE id = %s",
        (content_id,),
        fetch_one=True
    )
    if not content:
        return not_found_response("Content")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    progress_percent = body.get("progress_percent", 0)
    completed = body.get("completed", False)
    last_position = body.get("last_position")
    
    # Validate
    if progress_percent < 0 or progress_percent > 100:
        return error_response("progress_percent must be between 0 and 100")
    
    # Upsert progress
    query = """
        INSERT INTO user_content_progress (user_id, content_id, progress_percent, completed, last_position)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (user_id, content_id) DO UPDATE SET
            progress_percent = EXCLUDED.progress_percent,
            completed = EXCLUDED.completed,
            last_position = EXCLUDED.last_position,
            updated_at = NOW()
        RETURNING content_id, progress_percent, completed, last_position, updated_at
    """
    
    progress = execute_insert(query, (
        user_id,
        content_id,
        progress_percent,
        completed,
        last_position
    ))
    
    return success_response(progress)


def cancel_user_membership(event: Dict[str, Any]) -> Dict[str, Any]:
    """Cancel a user's membership subscription at period end."""
    user_id = get_user_id(event)
    path_params = event.get("pathParameters") or {}
    membership_id = path_params.get("membership_id") or path_params.get("id")
    
    if not membership_id:
        return error_response("Membership ID required", 400)
    
    # Get the active subscription purchase for this membership
    query = """
        SELECT 
            p.id, 
            p.stripe_subscription_id, 
            p.stripe_account_id,
            p.expires_at,
            p.status
        FROM purchases p
        WHERE p.user_id = %s 
            AND p.membership_id = %s
            AND p.status IN ('completed', 'active')
            AND p.stripe_subscription_id IS NOT NULL
        ORDER BY p.created_at DESC
        LIMIT 1
    """
    
    purchase = execute_query(query, (user_id, membership_id), fetch_one=True)
    
    if not purchase:
        return not_found_response("No active subscription found for this membership")
    
    if not purchase.get("stripe_subscription_id"):
        return error_response("This membership has no recurring subscription (one-time purchase)", 400)
    
    try:
        # Cancel the Stripe subscription at period end
        subscription_data = cancel_subscription(
            subscription_id=purchase["stripe_subscription_id"],
            stripe_account_id=purchase["stripe_account_id"],
            cancel_at_period_end=True
        )
        
        # Update purchase status to cancel_pending
        update_query = """
            UPDATE purchases 
            SET status = 'cancel_pending', 
                cancelled_at = NOW()
            WHERE id = %s
            RETURNING id, membership_id, expires_at, cancelled_at, status
        """
        
        updated_purchase = execute_update(update_query, (purchase["id"],))
        
        logger.info(f"Cancelled subscription for membership {membership_id}, user {user_id}")
        
        return success_response({
            "message": "Subscription will be cancelled at period end",
            "membership_id": membership_id,
            "expires_at": updated_purchase["expires_at"].isoformat() if updated_purchase.get("expires_at") else None,
            "cancelled_at": updated_purchase["cancelled_at"].isoformat() if updated_purchase.get("cancelled_at") else None,
            "status": updated_purchase["status"]
        })
        
    except Exception as e:
        logger.error(f"Error cancelling subscription: {e}", exc_info=True)
        return server_error_response(f"Failed to cancel subscription: {str(e)}")

