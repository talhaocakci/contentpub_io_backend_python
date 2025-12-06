"""
Example Lambda Handler

This is a sample Lambda function that demonstrates the basic structure
and best practices for AWS Lambda handlers in Python.
"""

import json
import logging
import os
from typing import Any

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)


def handler(event: dict, context: Any) -> dict:
    """
    Main Lambda handler function.

    Args:
        event: The event data passed to the Lambda function.
               For API Gateway, this includes HTTP request details.
        context: Lambda context object containing runtime information.

    Returns:
        dict: API Gateway compatible response with statusCode, headers, and body.
    """
    logger.info("Received event: %s", json.dumps(event))

    # Get environment variables
    environment = os.environ.get("ENVIRONMENT", "dev")
    project = os.environ.get("PROJECT", "contentpub")

    try:
        # Extract request information (for API Gateway events)
        http_method = event.get("httpMethod", event.get("requestContext", {}).get("http", {}).get("method", "GET"))
        path = event.get("path", event.get("rawPath", "/"))
        query_params = event.get("queryStringParameters") or {}
        body = event.get("body")

        # Parse body if it's a JSON string
        if body and isinstance(body, str):
            try:
                body = json.loads(body)
            except json.JSONDecodeError:
                pass

        # Example response data
        response_data = {
            "message": "Hello from ContentPub Lambda!",
            "environment": environment,
            "project": project,
            "request": {
                "method": http_method,
                "path": path,
                "queryParams": query_params,
            },
            "lambdaContext": {
                "functionName": context.function_name,
                "functionVersion": context.function_version,
                "memoryLimit": context.memory_limit_in_mb,
                "remainingTime": context.get_remaining_time_in_millis(),
            },
        }

        return _create_response(200, response_data)

    except Exception as e:
        logger.error("Error processing request: %s", str(e), exc_info=True)
        return _create_response(500, {"error": "Internal server error", "message": str(e)})


def _create_response(status_code: int, body: dict, headers: dict = None) -> dict:
    """
    Create an API Gateway compatible response.

    Args:
        status_code: HTTP status code.
        body: Response body (will be JSON serialized).
        headers: Optional additional headers.

    Returns:
        dict: API Gateway response format.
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

