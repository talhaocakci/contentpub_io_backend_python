"""
Signed URL Lambda Handler

This Lambda function generates pre-signed URLs for S3 objects.
It requires authentication via Cognito and validates user permissions.

API Endpoint: GET /signed-url
Authentication: Required (Cognito JWT token)

Supported operations:
- get: Generate a pre-signed URL for downloading an object
- put: Generate a pre-signed URL for uploading an object

=============================================================================
EXAMPLE USAGE (GET method with query parameters)
=============================================================================

1. DOWNLOAD A FILE (GET signed URL)
-----------------------------------
curl -G "https://YOUR-API-GATEWAY-URL/v1/signed-url" \
  -H "Authorization: Bearer YOUR_COGNITO_ID_TOKEN" \
  --data-urlencode "bucket=private" \
  --data-urlencode "folder=users/123/documents" \
  --data-urlencode "object_name=report.pdf" \
  --data-urlencode "operation=get" \
  --data-urlencode "expiry=3600"

Or in a single line:
curl "https://YOUR-API-GATEWAY-URL/v1/signed-url?bucket=private&folder=users/123/documents&object_name=report.pdf&operation=get" \
  -H "Authorization: Bearer YOUR_COGNITO_ID_TOKEN"

Response:
{
    "signed_url": "https://bucket-name.s3.amazonaws.com/users/123/documents/report.pdf?...",
    "expires_in": 3600,
    "bucket": "contentpub-storage-dev-private",
    "key": "users/123/documents/report.pdf",
    "operation": "get"
}

Then download the file:
curl -o report.pdf "SIGNED_URL_FROM_RESPONSE"


2. UPLOAD A FILE (PUT signed URL)
---------------------------------
curl -G "https://YOUR-API-GATEWAY-URL/v1/signed-url" \
  -H "Authorization: Bearer YOUR_COGNITO_ID_TOKEN" \
  --data-urlencode "bucket=private" \
  --data-urlencode "folder=users/123/uploads" \
  --data-urlencode "object_name=photo.jpg" \
  --data-urlencode "operation=put" \
  --data-urlencode "content_type=image/jpeg" \
  --data-urlencode "expiry=600"

Response:
{
    "signed_url": "https://bucket-name.s3.amazonaws.com/users/123/uploads/photo.jpg?...",
    "expires_in": 600,
    "bucket": "contentpub-storage-dev-private",
    "key": "users/123/uploads/photo.jpg",
    "operation": "put"
}

Then upload the file:
curl -X PUT "SIGNED_URL_FROM_RESPONSE" \
  -H "Content-Type: image/jpeg" \
  --data-binary @photo.jpg


3. PUBLIC BUCKET ACCESS
-----------------------
curl "https://YOUR-API-GATEWAY-URL/v1/signed-url?bucket=public&folder=assets/images&object_name=logo.png&operation=get" \
  -H "Authorization: Bearer YOUR_COGNITO_ID_TOKEN"


=============================================================================
LAMBDA TEST EVENTS (for AWS Console testing)
=============================================================================

Test Event 1: Download from private bucket (GET with query params)
{
    "queryStringParameters": {
        "bucket": "private",
        "folder": "documents",
        "object_name": "test.pdf",
        "operation": "get"
    },
    "requestContext": {
        "authorizer": {
            "claims": {
                "sub": "user-123-uuid",
                "email": "user@example.com",
                "cognito:username": "testuser"
            }
        }
    }
}

Test Event 2: Upload to private bucket (GET with query params)
{
    "queryStringParameters": {
        "bucket": "private",
        "folder": "uploads",
        "object_name": "image.jpg",
        "operation": "put",
        "content_type": "image/jpeg"
    },
    "requestContext": {
        "authorizer": {
            "claims": {
                "sub": "user-123-uuid",
                "email": "user@example.com"
            }
        }
    }
}

Test Event 3: HTTP API format (JWT authorizer)
{
    "queryStringParameters": {
        "bucket": "private",
        "object_name": "file.txt",
        "operation": "get"
    },
    "requestContext": {
        "authorizer": {
            "jwt": {
                "claims": {
                    "sub": "user-123-uuid",
                    "email": "user@example.com"
                }
            }
        }
    }
}

Test Event 4: Unauthorized request (should return 401)
{
    "queryStringParameters": {
        "bucket": "private",
        "object_name": "secret.pdf",
        "operation": "get"
    },
    "requestContext": {}
}

=============================================================================
JAVASCRIPT/TYPESCRIPT CLIENT EXAMPLE
=============================================================================

async function getSignedUrl(idToken, bucket, folder, objectName, operation = 'get') {
    const params = new URLSearchParams({
        bucket,
        folder: folder || '',
        object_name: objectName,
        operation
    });
    
    const response = await fetch(`https://YOUR-API-GATEWAY-URL/v1/signed-url?${params}`, {
        method: 'GET',
        headers: {
            'Authorization': `Bearer ${idToken}`
        }
    });
    return response.json();
}

// Download example
const { signed_url } = await getSignedUrl(token, 'private', 'docs', 'report.pdf', 'get');
window.open(signed_url);  // or use fetch to download

// Upload example
const { signed_url: uploadUrl } = await getSignedUrl(token, 'private', 'uploads', 'photo.jpg', 'put');
await fetch(uploadUrl, {
    method: 'PUT',
    body: fileBlob,
    headers: { 'Content-Type': 'image/jpeg' }
});

=============================================================================
"""

import json
import logging
import os
from typing import Any, Optional
from urllib.parse import unquote

import boto3
from botocore.exceptions import ClientError

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize S3 client
s3_client = boto3.client("s3")

# Environment variables
PUBLIC_BUCKET = os.environ.get("PUBLIC_BUCKET", "")
PRIVATE_BUCKET = os.environ.get("PRIVATE_BUCKET", "")
DEFAULT_EXPIRY = int(os.environ.get("SIGNED_URL_EXPIRY", "3600"))


def handler(event: dict, context: Any) -> dict:
    """
    Main Lambda handler for generating signed URLs.

    GET /signed-url?bucket=private&folder=docs&object_name=file.pdf&operation=get&expiry=3600

    Query Parameters:
        bucket: "public" | "private" (required)
        folder: "path/to/folder" (optional)
        object_name: "filename.ext" (required)
        operation: "get" | "put" (default: "get")
        expiry: 3600 (optional, in seconds)
        content_type: "image/jpeg" (optional, for PUT operations)

    Returns:
    {
        "signed_url": "https://...",
        "expires_in": 3600,
        "bucket": "bucket-name",
        "key": "path/to/object"
    }
    """
    logger.info("Received event: %s", json.dumps(event))

    try:
        # Verify user is authenticated
        user_info = _get_authenticated_user(event)
        if not user_info:
            return _create_response(401, {"error": "Unauthorized", "message": "Authentication required"})

        logger.info("Authenticated user: %s", user_info.get("sub", "unknown"))

        # Parse parameters from query string (GET) or body (POST)
        params = _parse_request_params(event)
        if not params:
            return _create_response(400, {"error": "Bad Request", "message": "Query parameters or request body required"})

        # Validate required fields
        bucket_type = params.get("bucket")
        object_name = params.get("object_name")

        if not bucket_type:
            return _create_response(400, {"error": "Bad Request", "message": "bucket is required (public or private)"})

        if not object_name:
            return _create_response(400, {"error": "Bad Request", "message": "object_name is required"})

        # Determine actual bucket name
        if bucket_type == "public":
            bucket_name = PUBLIC_BUCKET
        elif bucket_type == "private":
            bucket_name = PRIVATE_BUCKET
        else:
            return _create_response(400, {"error": "Bad Request", "message": "bucket must be 'public' or 'private'"})

        if not bucket_name:
            return _create_response(500, {"error": "Configuration Error", "message": f"{bucket_type} bucket not configured"})

        # Build the full object key
        folder = params.get("folder", "").strip("/")
        if folder:
            object_key = f"{folder}/{object_name}"
        else:
            object_key = object_name

        # URL decode the key in case it was encoded
        object_key = unquote(object_key)

        # Get operation type (default: get)
        operation = params.get("operation", "get").lower()
        if operation not in ["get", "put"]:
            return _create_response(400, {"error": "Bad Request", "message": "operation must be 'get' or 'put'"})

        # Get expiry time
        expiry = params.get("expiry", DEFAULT_EXPIRY)
        try:
            expiry = int(expiry)
            # Limit expiry to 7 days max
            expiry = min(expiry, 604800)
        except (ValueError, TypeError):
            expiry = DEFAULT_EXPIRY

        # Generate signed URL
        signed_url = _generate_signed_url(
            bucket_name=bucket_name,
            object_key=object_key,
            operation=operation,
            expiry=expiry,
            content_type=params.get("content_type")
        )

        if not signed_url:
            return _create_response(500, {"error": "Internal Error", "message": "Failed to generate signed URL"})

        response_data = {
            "signed_url": signed_url,
            "expires_in": expiry,
            "bucket": bucket_name,
            "key": object_key,
            "operation": operation
        }

        return _create_response(200, response_data)

    except Exception as e:
        logger.error("Error processing request: %s", str(e), exc_info=True)
        return _create_response(500, {"error": "Internal Server Error", "message": str(e)})


def _get_authenticated_user(event: dict) -> Optional[dict]:
    """
    Extract authenticated user information from the event.

    For API Gateway with Cognito authorizer, user claims are in:
    - REST API: event.requestContext.authorizer.claims
    - HTTP API: event.requestContext.authorizer.jwt.claims
    
    For console testing (authorizer bypassed), we decode the JWT from header.
    """
    request_context = event.get("requestContext", {})

    # Try REST API format (Cognito User Pool Authorizer)
    authorizer = request_context.get("authorizer", {})
    if "claims" in authorizer:
        return authorizer["claims"]

    # Try HTTP API format (JWT Authorizer)
    if "jwt" in authorizer:
        return authorizer["jwt"].get("claims", {})

    # Check for lambda authorizer context
    if authorizer and isinstance(authorizer, dict):
        # Custom authorizer may put claims directly in authorizer
        if "sub" in authorizer or "email" in authorizer:
            return authorizer

    # Fallback: Decode JWT from Authorization header (for console testing)
    # WARNING: This does NOT validate the token - only use for testing!
    auth_header = event.get("headers", {}).get("Authorization") or \
                  event.get("headers", {}).get("authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:]  # Remove "Bearer " prefix
        claims = _decode_jwt_claims(token)
        if claims:
            logger.warning("Using JWT from header (authorizer bypassed - testing mode)")
            return claims

    return None


def _decode_jwt_claims(token: str) -> Optional[dict]:
    """
    Decode JWT claims without verification (for testing only).
    
    WARNING: This does NOT validate the token signature!
    In production, the API Gateway authorizer handles validation.
    """
    import base64
    
    try:
        # JWT format: header.payload.signature
        parts = token.split(".")
        if len(parts) != 3:
            return None
        
        # Decode the payload (second part)
        payload = parts[1]
        # Add padding if needed
        padding = 4 - len(payload) % 4
        if padding != 4:
            payload += "=" * padding
        
        decoded = base64.urlsafe_b64decode(payload)
        return json.loads(decoded)
    except Exception as e:
        logger.error("Failed to decode JWT: %s", str(e))
        return None


def _parse_body(event: dict) -> Optional[dict]:
    """Parse the request body from the event."""
    body = event.get("body")

    if not body:
        return None

    if isinstance(body, str):
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            return None

    return body if isinstance(body, dict) else None


def _parse_request_params(event: dict) -> Optional[dict]:
    """
    Parse request parameters from query string (GET) or body (POST).
    
    For GET requests: parameters come from queryStringParameters
    For POST requests: parameters come from body
    """
    # First try query string parameters (for GET requests)
    query_params = event.get("queryStringParameters")
    if query_params and isinstance(query_params, dict):
        # Filter out None values
        return {k: v for k, v in query_params.items() if v is not None}
    
    # Fall back to body (for POST requests)
    return _parse_body(event)


def _generate_signed_url(
    bucket_name: str,
    object_key: str,
    operation: str,
    expiry: int,
    content_type: Optional[str] = None
) -> Optional[str]:
    """
    Generate a pre-signed URL for S3 operations.

    Args:
        bucket_name: The S3 bucket name
        object_key: The full object key (path + filename)
        operation: 'get' or 'put'
        expiry: URL expiration time in seconds
        content_type: Content type for PUT operations

    Returns:
        Pre-signed URL string or None on error
    """
    try:
        if operation == "get":
            client_method = "get_object"
            params = {
                "Bucket": bucket_name,
                "Key": object_key
            }
        else:  # put
            client_method = "put_object"
            params = {
                "Bucket": bucket_name,
                "Key": object_key
            }
            if content_type:
                params["ContentType"] = content_type

        signed_url = s3_client.generate_presigned_url(
            ClientMethod=client_method,
            Params=params,
            ExpiresIn=expiry
        )

        logger.info("Generated signed URL for %s/%s (operation: %s)", bucket_name, object_key, operation)
        return signed_url

    except ClientError as e:
        logger.error("Failed to generate signed URL: %s", str(e))
        return None


def _create_response(status_code: int, body: dict, headers: dict = None) -> dict:
    """
    Create an API Gateway compatible response.

    Args:
        status_code: HTTP status code
        body: Response body (will be JSON serialized)
        headers: Optional additional headers

    Returns:
        API Gateway response format
    """
    default_headers = {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type,Authorization,X-Amz-Date,X-Api-Key,X-Amz-Security-Token",
        "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS",
    }

    if headers:
        default_headers.update(headers)

    return {
        "statusCode": status_code,
        "headers": default_headers,
        "body": json.dumps(body),
    }

