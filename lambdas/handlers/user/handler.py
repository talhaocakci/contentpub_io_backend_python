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

from contentpub_shared.datastore import get_datastore
from contentpub_shared.auth import get_user_from_event, get_user_id
from contentpub_shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response,
    paginated_response, server_error_response
)
from contentpub_shared.stripe_utils import cancel_subscription
from contentpub_shared.application import get_user_application_role

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize datastore
ds = get_datastore()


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
    """Get all applications the user has access to with their roles from users.applications."""
    user_id = get_user_id(event)
    
    # Get user's applications from embedded data
    user = ds.get_user(user_id)
    if not user:
        return success_response({"items": [], "count": 0})
    
    applications_dict = user.get('applications', {})
    applications = []
    
    # Enrich with application details
    for app_id, app_role_data in applications_dict.items():
        app = ds.get_application(app_id)
        if app and app.get('status') == 'active':
            applications.append({
                'id': app['id'],
                'name': app.get('name'),
                'slug': app.get('slug'),
                'description': app.get('description'),
                'logo_url': app.get('logo_url'),
                'domain': app.get('domain'),
                'status': app.get('status'),
                'role': app_role_data.get('role'),
                'joined_at': app_role_data.get('joined_at')
            })
    
    # Sort by joined_at descending
    applications.sort(key=lambda x: x.get('joined_at', ''), reverse=True)
    
    return success_response({
        "items": applications,
        "count": len(applications)
    })


def get_user_purchases(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Get user's purchase history from DynamoDB.
    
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
    
    # Get all user's transactions from DynamoDB
    all_purchases = ds.list_transactions_by_user(user_id)
    
    # Filter for purchases only (not refunds/cancellations)
    purchases = [p for p in all_purchases if p.get('type') == 'purchase']
    
    # Apply membership filter if specified
    if membership_id:
        purchases = [p for p in purchases if p.get('membership_id') == membership_id]
    
    # Sort by created_at descending
    purchases.sort(key=lambda x: x.get('created_at', ''), reverse=True)
    
    total = len(purchases)
    
    # Paginate
    paginated_purchases = purchases[offset:offset + page_size]
    
    # Enrich with product/membership names
    for p in paginated_purchases:
        if p.get('product_id'):
            product = ds.get_product(p['product_id'])
            if product:
                p['product_name'] = product.get('name')
                p['product_thumbnail'] = product.get('thumbnail_url')
        if p.get('membership_id'):
            membership = ds.get_membership(p['membership_id'])
            if membership:
                p['membership_name'] = membership.get('name')
        if p.get('coupon_id'):
            coupon = ds.get_coupon(p['coupon_id'])
            if coupon:
                p['coupon_code'] = coupon.get('code')
    
    return paginated_response(paginated_purchases, total, page, page_size)


def get_user_memberships(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Get user's active memberships with all products included in each membership.
    
    Returns only memberships purchased by the user (not direct product purchases).
    Each membership includes the complete list of products it grants access to.
    """
    user_id = get_user_id(event)
    
    # Get user with embedded memberships
    user = ds.get_user(user_id)
    if not user:
        return error_response("User not found", 404)
    
    # Get memberships from user object
    user_memberships = user.get('memberships', [])
    
    from datetime import datetime, timezone
    
    # Filter active memberships and enrich with membership details
    result_memberships = []
    for um in user_memberships:
        # Skip inactive or expired memberships
        if um.get('status') not in ['active', 'cancel_pending']:
            continue
            
        # Check expiration
        expires_at = um.get('expires_at')
        if expires_at and expires_at != 'lifetime':
            try:
                if isinstance(expires_at, str):
                    expires_dt = datetime.fromisoformat(expires_at.replace('Z', '+00:00'))
                else:
                    expires_dt = expires_at
                if expires_dt < datetime.now(timezone.utc):
                    continue
            except:
                pass
        
        # Get full membership details
        membership = ds.get_membership(um['membership_id'])
        if not membership:
            continue
        
        # Check if currently in trial period
        trial_ends_at = um.get("trial_ends_at")
        is_in_trial = False
        if trial_ends_at:
            try:
                if isinstance(trial_ends_at, str):
                    trial_dt = datetime.fromisoformat(trial_ends_at.replace('Z', '+00:00'))
                else:
                    trial_dt = trial_ends_at
                is_in_trial = trial_dt > datetime.now(timezone.utc)
            except:
                pass
        
        result = {
            "id": str(membership['id']),
            "name": membership.get('name'),
            "slug": membership.get('slug'),
            "description": membership.get('description'),
            "purchased_at": um.get('starts_at'),
            "expires_at": um.get('expires_at'),
            "status": um.get('status'),
            "trial_ends_at": trial_ends_at,
            "is_in_trial": is_in_trial,
            "products": membership.get('products', []),
            "user_membership": {
                "id": str(um.get('id')),
                "user_id": str(user_id),
                "membership_id": str(um['membership_id']),
                "status": um.get('status'),
                "starts_at": um.get('starts_at'),
                "expires_at": um.get('expires_at'),
                "trial_ends_at": trial_ends_at,
                "trial_used": um.get('trial_used', False)
            }
        }
        
        # Calculate days remaining for expiring memberships
        if expires_at and expires_at != 'lifetime':
            try:
                if isinstance(expires_at, str):
                    expires_dt = datetime.fromisoformat(expires_at.replace('Z', '+00:00'))
                else:
                    expires_dt = expires_at
                days_remaining = (expires_dt - datetime.now(timezone.utc)).days
                result["days_remaining"] = max(0, days_remaining)
            
            # Add expiring_soon indicator if within 7 days
                if days_remaining <= 7 and um.get("status") == "active":
                    result["expiring_soon"] = True
            except:
                result["days_remaining"] = None
        else:
            result["days_remaining"] = None
        
        result_memberships.append(result)
    
    return success_response({
        "memberships": result_memberships,
        "total": len(result_memberships)
    })


def check_user_access(event: Dict[str, Any], app_slug: str, content_id: str) -> Dict[str, Any]:
    """
    Check if user has access to specific content within an application.
    
    Access is granted via:
    1. User is owner/admin of the application
    2. Product purchase - user bought a product that offers this content
    3. Membership purchase - user bought a membership that includes a product offering this content
    
    Returns detailed response with has_access boolean and lists of granting products/memberships.
    """
    user_id = get_user_id(event)
    
    # Resolve app_slug -> application_id using DynamoDB
    app = ds.get_application_by_slug(app_slug)
    if not app or app.get('status') != 'active':
        return not_found_response("Application")
    
    application_id = app["id"]
    
    # Get content info from DynamoDB
    content = ds.get_content(content_id)
    if not content or content.get('application_id') != application_id:
        return not_found_response("Content")
    
    # Check if user is owner/admin of the application (automatic access)
    user_role = get_user_application_role(user_id, application_id)
    if user_role in ('owner', 'admin'):
        return success_response({
            "has_access": True,
            "content_id": content_id,
            "content_title": content["title"],
            "access_reason": "application_admin",
            "role": user_role,
            "granting_products": [],
            "granting_memberships": []
        })
    
    # Check access via user's memberships (embedded in user object)
    user = ds.get_user(user_id)
    granting_products = []
    granting_memberships = []
    has_access = False
    
    if user and user.get('memberships'):
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        
        for um in user.get('memberships', []):
            if um.get('status') not in ['active', 'cancel_pending']:
                continue
            
            # Check expiration
            expires_at = um.get('expires_at')
            if expires_at and expires_at != 'lifetime':
                try:
                    expires_dt = datetime.fromisoformat(expires_at.replace('Z', '+00:00'))
                    if expires_dt < now:
                        continue
                except:
                    continue
            
            # Check if this membership grants access to the content
            content_access = um.get('content_access', {})
            if content_id in content_access:
                has_access = True
                membership = ds.get_membership(um['membership_id'])
                if membership:
                    granting_memberships.append({
                        'id': membership['id'],
                        'name': membership.get('name'),
                        'expires_at': expires_at
                    })
    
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
    
    # Get all progress for user from DynamoDB
    all_progress = ds.list_user_progress(user_id)
    
    # Sort by updated_at descending
    all_progress.sort(key=lambda x: x.get('updated_at', ''), reverse=True)
    
    total = len(all_progress)
    
    # Paginate
    progress_items = all_progress[offset:offset + page_size]
    
    # Enrich with content details
    for item in progress_items:
        content = ds.get_content(item['content_id'])
        if content:
            item['type'] = content.get('type')
            item['title'] = content.get('title')
            item['thumbnail_url'] = content.get('thumbnail_url')
    
    return paginated_response(progress_items, total, page, page_size)


def get_content_progress(event: Dict[str, Any], content_id: str) -> Dict[str, Any]:
    """Get progress for specific content from DynamoDB."""
    user_id = get_user_id(event)
    
    # Get progress from DynamoDB
    progress = ds.get_user_progress(user_id, content_id)
    
    if not progress:
        # Return default progress
        content = ds.get_content(content_id)
        if not content:
            return not_found_response("Content")
        
        return success_response({
            "content_id": content_id,
            "type": content.get("type"),
            "title": content.get("title"),
            "progress_percent": 0,
            "completed": False,
            "last_position": None
        })
    
    # Enrich with content details
    content = ds.get_content(content_id)
    if content:
        progress['type'] = content.get('type')
        progress['title'] = content.get('title')
    
    return success_response(progress)


def update_progress(event: Dict[str, Any], content_id: str) -> Dict[str, Any]:
    """Update progress on content."""
    user_id = get_user_id(event)
    
    # Verify content exists
    content = ds.get_content(content_id)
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
    
    # Update progress in DynamoDB
    from datetime import datetime, timezone
    progress_data = {
        'progress_percent': progress_percent,
        'completed': completed,
        'last_position': last_position
    }
    
    progress = ds.update_user_progress(user_id, content_id, progress_data)
    
    return success_response(progress)


def cancel_user_membership(event: Dict[str, Any]) -> Dict[str, Any]:
    """Cancel a user's membership subscription. Immediate if in trial, at period end otherwise."""
    user_id = get_user_id(event)
    path_params = event.get("pathParameters") or {}
    membership_id = path_params.get("membership_id") or path_params.get("id")
    
    if not membership_id:
        return error_response("Membership ID required", 400)
    
    # Get user's memberships from embedded data
    user = ds.get_user(user_id)
    if not user:
        return not_found_response("User not found")
    
    # Find the specific membership
    user_membership = None
    user_membership_idx = None
    for idx, um in enumerate(user.get('memberships', [])):
        if um.get('membership_id') == membership_id and um.get('status') in ['active', 'cancel_pending']:
            user_membership = um
            user_membership_idx = idx
            break
    
    if not user_membership:
        return not_found_response("No active subscription found for this membership")
    
    if not user_membership.get("stripe_subscription_id"):
        return error_response("This membership has no recurring subscription (one-time purchase)", 400)
    
    # Get application for stripe_account_id
    membership = ds.get_membership(membership_id)
    if not membership:
        return not_found_response("Membership not found")
    
    application = ds.get_application(membership['application_id'])
    stripe_account_id = application.get('stripe_account_id') if application else None
    
    # Check if currently in trial period
    from datetime import datetime, timezone
    trial_ends_at = user_membership.get("trial_ends_at")
    is_in_trial = False
    if trial_ends_at:
        try:
            if isinstance(trial_ends_at, str):
                trial_ends_dt = datetime.fromisoformat(trial_ends_at.replace('Z', '+00:00'))
            else:
                trial_ends_dt = trial_ends_at
                if trial_ends_dt.tzinfo is None:
                    trial_ends_dt = trial_ends_dt.replace(tzinfo=timezone.utc)
            is_in_trial = trial_ends_dt > datetime.now(timezone.utc)
        except:
            pass
    
    try:
        import stripe
        stripe.api_key = os.environ.get("STRIPE_SECRET_KEY", "")
        
        if is_in_trial:
            # IMMEDIATE cancellation for trial - delete subscription
            logger.info(f"User is in trial period, deleting subscription immediately: {user_membership['stripe_subscription_id']}")
            
            if stripe_account_id:
                stripe.Subscription.delete(
                    user_membership["stripe_subscription_id"],
                    stripe_account=stripe_account_id
                )
            else:
                stripe.Subscription.delete(user_membership["stripe_subscription_id"])
            
            # Update membership status in users table
            user_membership['status'] = 'cancelled'
            user_membership['cancelled_at'] = datetime.now(timezone.utc).isoformat()
            user_membership['expires_at'] = datetime.now(timezone.utc).isoformat()
            user_membership['updated_at'] = datetime.now(timezone.utc).isoformat()
            
            # Update the memberships list in user
            memberships = user.get('memberships', [])
            if user_membership_idx is not None:
                memberships[user_membership_idx] = user_membership
            
            # Update user in DynamoDB
            ds.update_user(user_id, {'memberships': memberships})
            
            logger.info(f"Immediately cancelled trial subscription for membership {membership_id}, user {user_id}")
            
            return success_response({
                "message": "Trial subscription cancelled immediately",
                "membership_id": membership_id,
                "expires_at": user_membership["expires_at"],
                "status": user_membership["status"],
                "cancelled_immediately": True
            })
        else:
            # Regular cancellation - at period end
            subscription_data = cancel_subscription(
                subscription_id=user_membership["stripe_subscription_id"],
                stripe_account_id=stripe_account_id,
                cancel_at_period_end=True
            )
            
            # Update membership status to cancel_pending in users table
            user_membership['status'] = 'cancel_pending'
            user_membership['cancelled_at'] = datetime.now(timezone.utc).isoformat()
            user_membership['updated_at'] = datetime.now(timezone.utc).isoformat()
            
            # Update the memberships list in user
            memberships = user.get('memberships', [])
            if user_membership_idx is not None:
                memberships[user_membership_idx] = user_membership
            
            # Update user in DynamoDB
            ds.update_user(user_id, {'memberships': memberships})
            
            logger.info(f"Cancelled subscription for membership {membership_id}, user {user_id}")
            
            return success_response({
                "message": "Subscription will be cancelled at period end",
                "membership_id": membership_id,
                "expires_at": user_membership["expires_at"],
                "status": user_membership["status"],
                "cancelled_immediately": False
            })
        
    except Exception as e:
        logger.error(f"Error cancelling subscription: {e}", exc_info=True)
        return server_error_response(f"Failed to cancel subscription: {str(e)}")

