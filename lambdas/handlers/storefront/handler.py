"""
Storefront API Lambda Handler

Public endpoint to get application storefront data including:
- Application details
- Published products with prices
- Published memberships with prices

Endpoints:
- GET /storefront/{slug} - Get storefront data by application slug
"""

import json
import logging
from typing import Any, Dict, List
import sys
import os

from contentpub_shared.datastore import get_datastore
from contentpub_shared.response import (
    success_response, error_response, not_found_response, server_error_response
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
    
    try:
        if http_method == "GET":
            slug = path_params.get("slug") or path_params.get("id")
            if not slug:
                return error_response("Application slug is required", 400)
            return get_storefront(slug)
        
        elif http_method == "OPTIONS":
            return success_response()
        
        else:
            return error_response(f"Method {http_method} not allowed", 405)
    
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return server_error_response(str(e))


def get_storefront(slug: str) -> Dict[str, Any]:
    """Get storefront data for an application by slug."""
    
    application = ds.get_application_by_slug(slug)
    
    if not application:
        return not_found_response("Application")
    if application.get("status") not in ("active", "published", "enabled", None):
        return not_found_response("Application")
    
    application_id = application["id"]
    
    # Get published products with their embedded prices
    products_all = ds.list_products_by_application(application_id)
    products = [p for p in products_all if p.get("status") == "published"]
    
    # Get published memberships with embedded prices/products
    memberships_all = ds.list_memberships_by_application(application_id)
    memberships = [m for m in memberships_all if m.get("status") == "published"]
    
    # Add trial info to membership prices
    for membership in memberships:
        prices = membership.get("prices") or []
        for price in prices:
            trial_days = price.get("trial_period_days", 0)
            price["has_trial"] = trial_days > 0
            if trial_days > 0:
                price["trial_text"] = f"{trial_days}-day free trial"
            else:
                price["trial_text"] = None
    
    return success_response({
        "application": application,
        "memberships": memberships,
        "products": products
    })

