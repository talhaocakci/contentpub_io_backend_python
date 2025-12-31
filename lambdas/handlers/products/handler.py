"""
Products API Lambda Handler

Endpoints:
- GET /products - List all published products (filtered by application_id)
- GET /products/{id} - Get product with prices
- POST /admin/products - Create product (application admin only)
- PUT /admin/products/{id} - Update product (application admin only)
- DELETE /admin/products/{id} - Delete product (application admin only)

Requires x-application-id header for all requests.
"""

import json
import logging
import os
from typing import Any, Dict
import sys

from contentpub_shared.datastore import get_datastore
from contentpub_shared.auth import get_user_from_event
from contentpub_shared.application import (
    get_application_id, is_application_admin, 
    require_application, require_application_admin
)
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
    """Main Lambda handler - routes to appropriate function based on HTTP method."""
    logger.info(f"Received event: {json.dumps(event)}")
    
    http_method = event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("path") or event.get("rawPath", "")
    path_params = event.get("pathParameters") or {}
    
    try:
        # Route based on method and path
        if http_method == "GET":
            if path_params.get("id"):
                return get_product(event, path_params["id"])
            return list_products(event)
        
        elif http_method == "POST":
            return create_product(event)
        
        elif http_method == "PUT":
            if not path_params.get("id"):
                return error_response("Product ID required", 400)
            return update_product(event, path_params["id"])
        
        elif http_method == "DELETE":
            if not path_params.get("id"):
                return error_response("Product ID required", 400)
            return delete_product(event, path_params["id"])
        
        elif http_method == "OPTIONS":
            return success_response()
        
        else:
            return error_response(f"Method {http_method} not allowed", 405)
    
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return server_error_response(str(e))


def list_products(event: Dict[str, Any]) -> Dict[str, Any]:
    """List all published products with pagination, filtered by application_id."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    query_params = event.get("queryStringParameters") or {}
    
    # Pagination
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 20)), 100)
    offset = (page - 1) * page_size
    
    # Filters - always filter by application_id
    # Debug: Log authorizer info
    request_context = event.get("requestContext", {})
    authorizer = request_context.get("authorizer", {})
    logger.info(f"list_products: authorizer keys={list(authorizer.keys()) if authorizer else 'None'}")
    logger.info(f"list_products: authorizer content={json.dumps(authorizer) if authorizer else 'None'}")
    
    from contentpub_shared.auth import get_user_id
    user_id = get_user_id(event)
    logger.info(f"list_products: user_id={user_id}, application_id={application_id}")
    
    admin_user = is_application_admin(event, application_id)
    logger.info(f"list_products: is_application_admin={admin_user}")
    
    where_clauses = ["p.application_id = %s"]
    params = [application_id]
    
    # Build query based on user type
    if admin_user:
        # Admin: use status filter if provided, otherwise show all
        status = query_params.get("status")
        if status:
            where_clauses.append("p.status = %s")
            params.append(status)
    else:
        # Regular user: always filter by published
        where_clauses.append("p.status = %s")
        params.append("published")
    
    # Get products from DynamoDB
    all_products = ds.list_products_by_application(application_id)
    
    # Apply status filter
    if admin_user:
        status = query_params.get("status")
        if status:
            all_products = [p for p in all_products if p.get('status') == status]
    else:
        all_products = [p for p in all_products if p.get('status') == 'published']
    
    # Sort by created_at descending
    all_products.sort(key=lambda x: x.get('created_at', ''), reverse=True)
    
    total = len(all_products)
    
    # Paginate
    products = all_products[offset:offset + page_size]
    
    # Products already have embedded prices, just return them
    return paginated_response(products, total, page, page_size)


def get_product(event: Dict[str, Any], product_id: str) -> Dict[str, Any]:
    """Get a single product with all prices and contents from DynamoDB."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    # Get product from DynamoDB
    product = ds.get_product(product_id)
    
    if not product:
        return not_found_response("Product")
    
    return success_response(product)


def create_product(event: Dict[str, Any]) -> Dict[str, Any]:
    """Create a new product (application admin only)."""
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
    
    # Parse body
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
    
    # Check slug uniqueness within the application
    existing_products = ds.list_products_by_application(application_id)
    existing = next((p for p in existing_products if p.get("slug") == body["slug"]), None)
    if existing:
        return error_response("Product with this slug already exists in this application", 409)
    
    # Create product in DynamoDB with embedded prices
    import uuid
    from datetime import datetime, timezone
    
    product_id = str(uuid.uuid4())
    
    # Build prices array
    prices = []
    if body.get("prices"):
        for price in body["prices"]:
            prices.append({
                'id': str(uuid.uuid4()),
                'name': price.get("name", "Default"),
                'amount': float(price.get("amount", 0)),
                'currency': price.get("currency", "USD"),
                'billing_period': price.get("billing_period", "one_time"),
                'is_default': price.get("is_default", False)
            })
    
    # Build contents array if provided
    contents = []
    if body.get("content_ids"):
        for idx, content_id in enumerate(body["content_ids"]):
            contents.append({
                'content_id': content_id,
                'order_index': idx
            })
    
    product_data = {
        'id': product_id,
        'application_id': application_id,
        'name': body["name"],
        'slug': body["slug"],
        'description': body.get("description"),
        'thumbnail_url': body.get("thumbnail_url"),
        'status': body.get("status", "draft"),
        'prices': prices,
        'contents': contents,
        'created_at': datetime.now(timezone.utc).isoformat(),
        'updated_at': datetime.now(timezone.utc).isoformat()
    }
    
    product = ds.create_product(product_data)
    
    return created_response(product)


def update_product(event: Dict[str, Any], product_id: str) -> Dict[str, Any]:
    """Update a product (application admin only)."""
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
    
    # Check product exists within this application
    existing = ds.get_product(product_id)
    if not existing or existing.get('application_id') != application_id:
        return not_found_response("Product")
    
    # Parse body
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    # Build update query dynamically
    updates = []
    params = []
    
    if "name" in body:
        updates.append("name = %s")
        params.append(body["name"])
    if "slug" in body:
        # Check slug uniqueness within the application
        all_products = ds.list_products_by_application(application_id)
        slug_check = next((p for p in all_products if p['slug'] == body["slug"] and p['id'] != product_id), None)
        if slug_check:
            return error_response("Product with this slug already exists in this application", 409)
        updates.append("slug = %s")
        params.append(body["slug"])
    if "description" in body:
        updates.append("description = %s")
        params.append(body["description"])
    if "thumbnail_url" in body:
        updates.append("thumbnail_url = %s")
        params.append(body["thumbnail_url"])
    if "status" in body:
        updates.append("status = %s")
        params.append(body["status"])
    
    # Build updates dict for DynamoDB
    update_data = {}
    if "name" in body:
        update_data['name'] = body["name"]
    if "slug" in body:
        update_data['slug'] = body["slug"]
    if "description" in body:
        update_data['description'] = body["description"]
    if "thumbnail_url" in body:
        update_data['thumbnail_url'] = body["thumbnail_url"]
    if "status" in body:
        update_data['status'] = body["status"]
    
    # Sync product-content relations if content_ids provided
    if "content_ids" in body:
        contents = []
        for idx, content_id in enumerate(body["content_ids"]):
            contents.append({
                'content_id': content_id,
                'order_index': idx
            })
        update_data['contents'] = contents
    
    from datetime import datetime, timezone
    update_data['updated_at'] = datetime.now(timezone.utc).isoformat()
    
    # Update product in DynamoDB
    product = ds.update_product(product_id, update_data)
    
    return success_response(product)


def delete_product(event: Dict[str, Any], product_id: str) -> Dict[str, Any]:
    """Delete a product (application admin only)."""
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
    
    # Check product exists within this application
    existing = ds.get_product(product_id)
    if not existing or existing.get('application_id') != application_id:
        return not_found_response("Product")
    
    # Delete product from DynamoDB
    ds.delete_product(product_id)
    
    return success_response(message="Product deleted successfully")


# _sync_product_contents function removed - contents are now embedded in product object



