"""
Response utilities for Lambda functions.
Provides consistent API response formatting.
"""

import json
from datetime import datetime, date
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID


class JSONEncoder(json.JSONEncoder):
    """
    Custom JSON encoder that handles common Python types.
    """
    def default(self, obj):
        if isinstance(obj, (datetime, date)):
            return obj.isoformat()
        if isinstance(obj, Decimal):
            return float(obj)
        if isinstance(obj, UUID):
            return str(obj)
        return super().default(obj)


def _create_response(
    status_code: int,
    body: Dict[str, Any],
    headers: Optional[Dict[str, str]] = None
) -> Dict[str, Any]:
    """
    Create an API Gateway compatible response.
    """
    default_headers = {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type,Authorization,X-Amz-Date,X-Api-Key,X-Amz-Security-Token,X-Application-Id,X-Content-Id",
        "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS",
    }
    
    if headers:
        default_headers.update(headers)
    
    return {
        "statusCode": status_code,
        "headers": default_headers,
        "body": json.dumps(body, cls=JSONEncoder),
    }


def success_response(
    data: Any = None,
    message: str = None,
    status_code: int = 200
) -> Dict[str, Any]:
    """
    Create a success response.
    
    Args:
        data: Response data (dict, list, or any serializable value)
        message: Optional success message
        status_code: HTTP status code (default 200)
    """
    body = {"success": True}
    
    if data is not None:
        body["data"] = data
    
    if message:
        body["message"] = message
    
    return _create_response(status_code, body)


def created_response(data: Any = None, message: str = "Created successfully") -> Dict[str, Any]:
    """Create a 201 Created response."""
    return success_response(data, message, 201)


def error_response(
    message: str,
    status_code: int = 400,
    errors: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    Create an error response.
    
    Args:
        message: Error message
        status_code: HTTP status code (default 400)
        errors: Optional list of specific errors
    """
    body = {
        "success": False,
        "error": message
    }
    
    if errors:
        body["errors"] = errors
    
    return _create_response(status_code, body)


def not_found_response(resource: str = "Resource") -> Dict[str, Any]:
    """Create a 404 Not Found response."""
    return error_response(f"{resource} not found", 404)


def unauthorized_response(message: str = "Unauthorized") -> Dict[str, Any]:
    """Create a 401 Unauthorized response."""
    return error_response(message, 401)


def forbidden_response(message: str = "Forbidden") -> Dict[str, Any]:
    """Create a 403 Forbidden response."""
    return error_response(message, 403)


def validation_error_response(errors: List[str]) -> Dict[str, Any]:
    """Create a 400 Validation Error response."""
    return error_response("Validation failed", 400, errors)


def server_error_response(message: str = "Internal server error") -> Dict[str, Any]:
    """Create a 500 Internal Server Error response."""
    return error_response(message, 500)


def paginated_response(
    data: List[Any],
    total: int,
    page: int = 1,
    page_size: int = 20
) -> Dict[str, Any]:
    """
    Create a paginated response.
    
    Args:
        data: List of items for current page
        total: Total number of items
        page: Current page number
        page_size: Number of items per page
    """
    total_pages = (total + page_size - 1) // page_size if page_size > 0 else 0
    
    return success_response({
        "items": data,
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total_items": total,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_prev": page > 1
        }
    })

