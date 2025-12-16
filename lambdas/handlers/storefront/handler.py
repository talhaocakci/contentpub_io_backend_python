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
from typing import Any, Dict
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.db import execute_query
from shared.response import (
    success_response, error_response, not_found_response, server_error_response
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)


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
    
    # Get application by slug
    application = execute_query(
        """
        SELECT 
            id,
            name,
            slug,
            description,
            logo_url,
            domain as website_url
        FROM applications
        WHERE slug = %s AND status = 'active'
        """,
        (slug,),
        fetch_one=True
    )
    
    if not application:
        return not_found_response("Application")
    
    application_id = application["id"]
    
    # Get published products with their prices
    products = execute_query(
        """
        SELECT 
            p.id,
            p.name,
            p.slug,
            p.description,
            p.thumbnail_url,
            COALESCE(
                (
                    SELECT json_agg(
                        json_build_object(
                            'id', pp.id,
                            'amount', pp.amount,
                            'currency', pp.currency,
                            'billing_period', pp.billing_period,
                            'is_default', pp.is_default
                        )
                        ORDER BY pp.is_default DESC, pp.amount ASC
                    )
                    FROM product_prices pp
                    WHERE pp.product_id = p.id
                ),
                '[]'::json
            ) as prices
        FROM products p
        WHERE p.application_id = %s AND p.status = 'published'
        ORDER BY p.created_at DESC
        """,
        (application_id,)
    )
    
    # Get published memberships with their prices
    memberships = execute_query(
        """
        SELECT 
            m.id,
            m.name,
            m.slug,
            m.description,
            COALESCE(
                (
                    SELECT json_agg(
                        json_build_object(
                            'id', mp.id,
                            'amount', mp.amount,
                            'currency', mp.currency,
                            'billing_period', mp.billing_period,
                            'is_default', mp.is_default
                        )
                        ORDER BY mp.is_default DESC, mp.amount ASC
                    )
                    FROM membership_prices mp
                    WHERE mp.membership_id = m.id
                ),
                '[]'::json
            ) as prices
        FROM memberships m
        WHERE m.application_id = %s AND m.status = 'published'
        ORDER BY m.created_at DESC
        """,
        (application_id,)
    )
    
    return success_response({
        "application": application,
        "memberships": memberships,
        "products": products
    })

