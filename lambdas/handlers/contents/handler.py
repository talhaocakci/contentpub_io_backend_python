"""
Contents API Lambda Handler

Endpoints:
- GET /contents - List contents (filtered by application_id)
- GET /contents/{id} - Get content details
- GET /contents/{id}/offerings - Get memberships offering this content (with products and prices)
- POST /admin/contents - Create content (application admin only)
- PUT /admin/contents/{id} - Update content (application admin only)

Requires x-application-id header for all requests.
"""

import json
import logging
from typing import Any, Dict, List
import sys
import os
from uuid import uuid4

from contentpub_shared.datastore import get_datastore
from contentpub_shared.auth import get_user_from_event, is_admin
from contentpub_shared.application import get_application_id, is_application_admin
from contentpub_shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response, forbidden_response,
    paginated_response, validation_error_response, server_error_response
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize datastore
ds = get_datastore()


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Main Lambda handler."""
    logger.info(f"Received event: {json.dumps(event)}")
    
    http_method = event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path_params = event.get("pathParameters") or {}
    
    # Check for sub-resource paths (e.g., /contents/{id}/offerings)
    path = event.get("path", "") or event.get("rawPath", "")
    
    try:
        if http_method == "GET":
            if path_params.get("id"):
                # Check if this is /contents/{id}/offerings
                if "/offerings" in path:
                    return get_content_offerings(event, path_params["id"])
                return get_content(event, path_params["id"])
            return list_contents(event)
        
        elif http_method == "POST":
            return create_content(event)
        
        elif http_method == "PUT":
            if not path_params.get("id"):
                return error_response("Content ID required", 400)
            return update_content(event, path_params["id"])
        
        elif http_method == "OPTIONS":
            return success_response()
        
        else:
            return error_response(f"Method {http_method} not allowed", 405)
    
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return server_error_response(str(e))


def list_contents(event: Dict[str, Any]) -> Dict[str, Any]:
    """List contents with pagination and filters, filtered by application_id and status based on user role."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    query_params = event.get("queryStringParameters") or {}
    
    # Debug: Log authorizer info
    from contentpub_shared.auth import get_user_id
    user_id = get_user_id(event)
    logger.info(f"list_contents: user_id={user_id}, application_id={application_id}")
    
    # Check if user is an admin for THIS application (not global admin)
    admin_user = is_application_admin(event, application_id)
    logger.info(f"list_contents: is_application_admin={admin_user}")
    
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 20)), 100)
    offset = (page - 1) * page_size
    content_type = query_params.get("type")
    product_id = query_params.get("product_id")
    
    # Build datastore filters
    filters = {}
    if not admin_user:
        filters["status"] = "published"
    else:
        status = query_params.get("status")
        if status:
            filters["status"] = status
    if content_type:
        filters["type"] = content_type
    
    contents, total = ds.list_contents(application_id, filters=filters, limit=page_size, offset=offset)
    
    # If filtering by product_id, do it client-side using product.contents
    if product_id:
        target_product = ds.get_product(product_id)
        if not target_product:
            return paginated_response([], 0, page, page_size)
        allowed_content_ids = {str(c.get("content_id")) for c in target_product.get("contents", [])}
        contents = [c for c in contents if str(c.get("id")) in allowed_content_ids]
        total = len(contents)
    
    return paginated_response(contents, total, page, page_size)


def get_content(event: Dict[str, Any], content_id: str) -> Dict[str, Any]:
    """Get content details including product_ids.
    
    x-application-id header is optional:
    - If provided: scope query by application_id (current behavior)
    - If not provided: fetch by content ID only, use content's application_id for other checks
    """
    application_id = get_application_id(event)  # May be None
    
    content = ds.get_content(content_id)
    if not content:
        return not_found_response("Content")
    
    if application_id and content.get("application_id") != application_id:
        return not_found_response("Content")
    
    # Determine application_id from content if header missing
    application_id = application_id or content.get("application_id")
    
    # Compute product_ids by scanning products that include this content
    product_ids: List[str] = []
    if application_id:
        products = ds.list_products_by_application(application_id)
        for p in products:
            for c in p.get("contents", []):
                if str(c.get("content_id")) == str(content_id):
                    product_ids.append(str(p.get("id")))
                    break
    content["product_ids"] = product_ids
    
    return success_response(content)


def _filter_sensitive_fields(content: Dict[str, Any]) -> Dict[str, Any]:
    """
    Filter out sensitive fields from content when accessed without application header.
    Currently a placeholder - returns all fields.
    
    Potential sensitive fields to filter:
    - metadata (may contain file URLs, etc.)
    - product_ids
    - application_id
    """
    # Placeholder: currently not filtering any fields
    # To enable filtering, uncomment and modify:
    # sensitive_fields = ["metadata"]
    # return {k: v for k, v in content.items() if k not in sensitive_fields}
    return content


def get_content_offerings(event: Dict[str, Any], content_id: str) -> Dict[str, Any]:
    """Get all memberships that offer this content, with their products and prices.
    
    Returns memberships with:
    - stripe_product_id: Stripe product ID for the membership
    - prices: list of prices with stripe_price_id
    - products: list of products (content bundles) that include this content
    
    x-application-id header is optional:
    - If provided: scope by application_id
    - If not provided: use content's application_id from database
    """
    application_id = get_application_id(event)  # May be None
    
    content = ds.get_content(content_id)
    if not content:
        return not_found_response("Content")
    
    if application_id and content.get("application_id") != application_id:
        return not_found_response("Content")
    
    application_id = application_id or content.get("application_id")
    
    # Build lookup of products that include this content
    products = ds.list_products_by_application(application_id) if application_id else []
    products_with_content = []
    product_ids_with_content = set()
    for p in products:
        for c in p.get("contents", []):
            if str(c.get("content_id")) == str(content_id):
                products_with_content.append(p)
                product_ids_with_content.add(str(p.get("id")))
                break
    
    # Get memberships and filter to those referencing the products above
    memberships = ds.list_memberships_by_application(application_id) if application_id else []
    filtered_memberships = []
    for m in memberships:
        product_ids = [str(pid) for pid in m.get("products", [])]
        matching_products = [p for p in products_with_content if str(p.get("id")) in product_ids]
        if matching_products and m.get("status") == "published":
            m_copy = dict(m)
            m_copy["products"] = matching_products
            filtered_memberships.append(m_copy)
    
    return success_response({
        "memberships": filtered_memberships
    })


def create_content(event: Dict[str, Any]) -> Dict[str, Any]:
    """Create content (application admin only)."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    # Check application admin
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    if not is_application_admin(event, application_id):
        return forbidden_response(f"Admin privileges required for application: {application_id}")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    errors = []
    if not body.get("title"):
        errors.append("title is required")
    if not body.get("type"):
        errors.append("type is required")
    
    valid_types = ["file", "url", "text", "video", "audio"]
    if body.get("type") and body["type"] not in valid_types:
        errors.append(f"type must be one of: {', '.join(valid_types)}")
    
    if errors:
        return validation_error_response(errors)
    
    # Get product_ids from request body
    product_ids = body.get("product_ids", [])
    
    content_payload = {
        "id": str(uuid4()),
        "application_id": application_id,
        "type": body["type"],
        "title": body["title"],
        "description": body.get("description"),
        "thumbnail_url": body.get("thumbnail_url"),
        "metadata": body.get("metadata", {}),
        "status": body.get("status", "draft")
    }
    
    content = ds.create_content(content_payload)
    
    # Handle product_ids - update product.contents embeddings
    _sync_product_contents(application_id, content["id"], product_ids)
        content["product_ids"] = product_ids
    
    return created_response(content)


def update_content(event: Dict[str, Any], content_id: str) -> Dict[str, Any]:
    """Update content (application admin only)."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    # Check application admin
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    if not is_application_admin(event, application_id):
        return forbidden_response(f"Admin privileges required for application: {application_id}")
    
    existing = ds.get_content(content_id)
    if not existing:
        return not_found_response("Content")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    updates: Dict[str, Any] = {}
    
    if "title" in body:
        updates["title"] = body["title"]
    if "description" in body:
        updates["description"] = body["description"]
    if "thumbnail_url" in body:
        updates["thumbnail_url"] = body["thumbnail_url"]
    if "metadata" in body:
        updates["metadata"] = body["metadata"]
    if "status" in body:
        updates["status"] = body["status"]
    
    # Handle product_ids separately
    product_ids = body.get("product_ids")
    
    if not updates and product_ids is None:
        return error_response("No fields to update")
    
    content = ds.update_content(content_id, updates) if updates else existing
    
    # Handle product_ids - update embeddings
    if product_ids is not None:
        _sync_product_contents(application_id, content_id, product_ids)
        content["product_ids"] = product_ids
    else:
        # Derive current product_ids from products list
        products = ds.list_products_by_application(application_id)
        content["product_ids"] = [
            str(p.get("id")) for p in products
            if any(str(c.get("content_id")) == str(content_id) for c in p.get("contents", []))
        ]
    
    return success_response(content)


def _sync_product_contents(application_id: str, content_id: str, product_ids: list) -> None:
    """
    Sync product->contents embedding in DynamoDB.
    For each product in the application:
      - If in product_ids, ensure content_id is present with correct order.
      - If not, remove the content reference.
    """
    products = ds.list_products_by_application(application_id)
    desired_order = {str(pid): idx for idx, pid in enumerate(product_ids or [])}
    
    for product in products:
        pid = str(product.get("id"))
        contents = product.get("contents", []) or []
        contents_map = {str(c.get("content_id")): c for c in contents}
        
        if pid in desired_order:
            # Ensure presence and order_index
            if str(content_id) not in contents_map:
                contents.append({"content_id": content_id, "order_index": desired_order[pid]})
            else:
                contents_map[str(content_id)]["order_index"] = desired_order[pid]
        else:
            # Remove content from products not selected
            contents = [c for c in contents if str(c.get("content_id")) != str(content_id)]
        
        # Re-sort by order_index
        contents = sorted(contents, key=lambda x: x.get("order_index", 0))
        ds.update_product(pid, {"contents": contents})
