"""
Uploads API Lambda Handler - S3 Multipart Upload Support

Enables direct-to-S3 uploads for large files without going through the API.
The API only handles orchestration (initiate/complete/abort), while actual
file data is uploaded directly from the client to S3 using pre-signed URLs.

Endpoints:
- POST /uploads/initiate - Start multipart upload, returns uploadId + part URLs
- POST /uploads/{uploadId}/complete - Complete upload with part ETags
- DELETE /uploads/{uploadId} - Abort and cleanup failed upload
- GET /uploads - List user's uploads (admin: all in application)
- GET /uploads/{id} - Get upload details

=============================================================================
MULTIPART UPLOAD FLOW
=============================================================================

1. Client: POST /uploads/initiate
   {
     "bucket": "private",
     "filename": "video.mp4",
     "content_type": "video/mp4",
     "file_size": 524288000,  // 500MB
     "folder": "contents/uuid-here/videos",
     "entity_type": "content",  // optional
     "entity_id": "uuid-here"   // optional
   }

   Response:
   {
     "id": "db-record-uuid",
     "upload_id": "s3-multipart-upload-id",
     "bucket": "contentpub-storage-dev-private",
     "key": "contents/uuid-here/videos/video.mp4",
     "parts": [
       {"part_number": 1, "start": 0, "end": 10485760, "presigned_url": "https://..."},
       {"part_number": 2, "start": 10485760, "end": 20971520, "presigned_url": "https://..."},
       ...
     ]
   }

2. Client uploads each part directly to S3 using the pre-signed URLs
   - Collects ETag from each response header

3. Client: POST /uploads/{uploadId}/complete
   {
     "parts": [
       {"part_number": 1, "etag": "\"abc123...\""},
       {"part_number": 2, "etag": "\"def456...\""},
       ...
     ]
   }

   Response:
   {
     "success": true,
     "location": "https://bucket.s3.amazonaws.com/key",
     "url": "https://..." // Pre-signed URL to access the file
   }

=============================================================================
"""

import json
import logging
import os
import math
from typing import Any, Dict, List, Optional
from datetime import datetime
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import boto3
from botocore.exceptions import ClientError
from botocore.config import Config

from shared.db import execute_query, execute_insert, execute_update
from shared.auth import get_user_from_event, is_admin
from shared.application import get_application_id, is_application_admin, get_user_application_role
from shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response, forbidden_response,
    paginated_response, validation_error_response, server_error_response
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize S3 client with Signature Version 4
# This ensures proper pre-signed URL generation for multipart uploads
s3_config = Config(
    signature_version='s3v4',
    s3={'addressing_style': 'virtual'}
)
s3_client = boto3.client("s3", config=s3_config)

# Environment variables
PUBLIC_BUCKET = os.environ.get("PUBLIC_BUCKET", "")
PRIVATE_BUCKET = os.environ.get("PRIVATE_BUCKET", "")

# Upload configuration
DEFAULT_PART_SIZE = 10 * 1024 * 1024  # 10MB
MIN_PART_SIZE = 5 * 1024 * 1024  # 5MB (S3 minimum)
MAX_PARTS = 10000  # S3 maximum
PRESIGNED_URL_EXPIRY = 3600  # 1 hour for part uploads


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Main Lambda handler.
    
    Routes:
    - POST /uploads (or /uploads/initiate) → Initiate multipart upload
    - PUT /uploads/{id} (or POST /uploads/{id}/complete) → Complete upload
    - DELETE /uploads/{id} → Abort upload
    - GET /uploads → List uploads
    - GET /uploads/{id} → Get upload details
    """
    logger.info(f"Received event: {json.dumps(event)}")
    
    http_method = event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("path") or event.get("rawPath", "")
    path_params = event.get("pathParameters") or {}
    
    try:
        # Route requests
        if http_method == "OPTIONS":
            return success_response({})
        
        # POST /uploads/initiate OR POST /uploads (without ID) → Initiate
        if http_method == "POST":
            # Check for /initiate suffix or /complete suffix
            if path.endswith("/initiate"):
                return initiate_upload(event)
            elif "/complete" in path:
                # POST /uploads/{id}/complete
                upload_id = path_params.get("id") or _extract_upload_id_from_path(path)
                if not upload_id:
                    return error_response("Upload ID required", 400)
                return complete_upload(event, upload_id)
            else:
                # Standard POST /uploads → Initiate
                return initiate_upload(event)
        
        # PUT /uploads/{id} → Complete upload
        if http_method == "PUT":
            upload_id = path_params.get("id")
            if not upload_id:
                return error_response("Upload ID required for completion", 400)
            return complete_upload(event, upload_id)
        
        # DELETE /uploads/{id} → Abort upload
        if http_method == "DELETE":
            upload_id = path_params.get("id")
            if not upload_id:
                return error_response("Upload ID required", 400)
            return abort_upload(event, upload_id)
        
        # GET /uploads/{id} → Get single upload
        if http_method == "GET" and path_params.get("id"):
            return get_upload(event, path_params["id"])
        
        # GET /uploads → List uploads
        if http_method == "GET":
            return list_uploads(event)
        
        return error_response(f"Method {http_method} not allowed", 405)
    
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return server_error_response(str(e))


def _extract_upload_id_from_path(path: str) -> Optional[str]:
    """Extract upload ID from path like /uploads/{id}/complete"""
    parts = path.strip("/").split("/")
    for i, part in enumerate(parts):
        if part == "uploads" and i + 1 < len(parts):
            return parts[i + 1]
    return None


def _get_bucket_name(bucket_type: str) -> Optional[str]:
    """Get actual bucket name from type."""
    if bucket_type == "public":
        return PUBLIC_BUCKET
    elif bucket_type == "private":
        return PRIVATE_BUCKET
    return None


def _validate_application_access(user_id: str, application_id: str) -> tuple[bool, Optional[str], Optional[str]]:
    """
    Validate that user has access to the application.
    
    Returns: (has_access, error_message, role)
    """
    role = get_user_application_role(user_id, application_id)
    
    if not role:
        return False, f"You do not have access to application: {application_id}", None
    
    return True, None, role


def _check_upload_permission(event: Dict[str, Any], bucket_type: str, folder: str, application_id: str) -> tuple[bool, Optional[str]]:
    """
    Check if user has permission to upload to the specified location.
    
    Returns: (allowed, error_message)
    """
    user = get_user_from_event(event)
    if not user:
        return False, "Authentication required"
    
    user_id = user.get("sub")
    
    # Check application role
    role = get_user_application_role(user_id, application_id)
    
    # User must have a role in the application
    if not role:
        return False, f"You do not have access to application: {application_id}"
    
    # Admins and owners can upload anywhere
    if role in ("owner", "admin"):
        return True, None
    
    # Editors can upload to application folders
    if role == "editor":
        return True, None
    
    # Regular users can only upload to their own folder
    user_folder = f"users/{user_id}/"
    if folder.startswith(user_folder) or folder == f"users/{user_id}":
        return True, None
    
    return False, f"You can only upload to your personal folder: users/{user_id}/"


def _calculate_parts(file_size: int) -> tuple[int, List[Dict]]:
    """
    Calculate part sizes for multipart upload.
    
    Returns: (part_size, list of part info dicts)
    """
    # Start with default part size
    part_size = DEFAULT_PART_SIZE
    
    # Calculate number of parts
    num_parts = math.ceil(file_size / part_size)
    
    # If too many parts, increase part size
    if num_parts > MAX_PARTS:
        part_size = math.ceil(file_size / MAX_PARTS)
        # Round up to nearest MB
        part_size = math.ceil(part_size / (1024 * 1024)) * 1024 * 1024
        num_parts = math.ceil(file_size / part_size)
    
    # Generate part info
    parts = []
    for i in range(num_parts):
        start = i * part_size
        end = min((i + 1) * part_size, file_size)
        parts.append({
            "part_number": i + 1,
            "start": start,
            "end": end,
            "size": end - start
        })
    
    return part_size, parts


def initiate_upload(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Initiate a multipart upload.
    
    Creates an S3 multipart upload and returns pre-signed URLs for each part.
    """
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    # Require authentication
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    user_id = user.get("sub")
    
    
    # Validate user has access to this application
    has_access, error_msg, _ = _validate_application_access(user_id, application_id)
    if not has_access:
        return forbidden_response(error_msg)
    
    # Parse request body
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body", 400)
    
    # Validate required fields
    errors = []
    if not body.get("filename"):
        errors.append("filename is required")
    if not body.get("bucket"):
        errors.append("bucket is required (public or private)")
    if not body.get("file_size"):
        errors.append("file_size is required")
    
    if errors:
        return validation_error_response(errors)
    
    filename = body["filename"]
    bucket_type = body["bucket"]
    file_size = int(body["file_size"])
    content_type = body.get("content_type", "application/octet-stream")
    folder = body.get("folder", "").strip("/")
    entity_type = body.get("entity_type")
    entity_id = body.get("entity_id")
    metadata = body.get("metadata", {})
    
    # Get actual bucket name
    bucket_name = _get_bucket_name(bucket_type)
    if not bucket_name:
        return error_response("bucket must be 'public' or 'private'", 400)
    
    # Check permissions
    allowed, error_msg = _check_upload_permission(event, bucket_type, folder, application_id)
    if not allowed:
        return forbidden_response(error_msg)
    
    # Build S3 key with application_id as root folder for multi-tenancy
    # Structure: /{application_id}/{folder}/{filename}
    if folder:
        s3_key = f"{application_id}/{folder}/{filename}"
    else:
        s3_key = f"{application_id}/{filename}"
    
    # Calculate parts
    part_size, parts_info = _calculate_parts(file_size)
    
    try:
        # Create multipart upload in S3
        response = s3_client.create_multipart_upload(
            Bucket=bucket_name,
            Key=s3_key,
            ContentType=content_type,
            Metadata={
                "application_id": application_id,
                "user_id": user_id,
                "original_filename": filename
            }
        )
        s3_upload_id = response["UploadId"]
        
        # Generate pre-signed URLs for each part
        # IMPORTANT: For upload_part, clients should NOT send Content-Type header.
        # The Content-Type is already set during CreateMultipartUpload and will be
        # applied to the final object. Sending Content-Type with upload_part will
        # cause signature mismatch errors.
        for part in parts_info:
            presigned_url = s3_client.generate_presigned_url(
                ClientMethod="upload_part",
                Params={
                    "Bucket": bucket_name,
                    "Key": s3_key,
                    "UploadId": s3_upload_id,
                    "PartNumber": part["part_number"]
                },
                ExpiresIn=PRESIGNED_URL_EXPIRY
            )
            part["presigned_url"] = presigned_url
        
        # Record in database
        db_record = execute_insert(
            """
            INSERT INTO uploads (
                application_id, user_id, bucket, s3_key, filename,
                content_type, file_size, upload_id, status,
                entity_type, entity_id, metadata
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, application_id, user_id, bucket, s3_key, filename,
                      content_type, file_size, upload_id, status,
                      entity_type, entity_id, metadata, created_at
            """,
            (
                application_id, user_id, bucket_type, s3_key, filename,
                content_type, file_size, s3_upload_id, "uploading",
                entity_type, entity_id, json.dumps(metadata)
            )
        )
        
        return created_response({
            "id": str(db_record["id"]),
            "upload_id": s3_upload_id,
            "bucket": bucket_name,
            "bucket_type": bucket_type,
            "key": s3_key,
            "content_type": content_type,
            "file_size": file_size,
            "part_size": part_size,
            "num_parts": len(parts_info),
            "parts": parts_info,
            "expires_in": PRESIGNED_URL_EXPIRY,
            # IMPORTANT: Clients must NOT send Content-Type header when uploading parts!
            # The presigned URL signature does not include Content-Type.
            # Use fetch with no Content-Type header or explicitly set to undefined.
            "upload_instructions": {
                "method": "PUT",
                "headers": {
                    "Content-Type": None  # Do NOT send Content-Type header
                },
                "note": "Do NOT include Content-Type header when uploading parts. The signature will fail if you do."
            }
        })
    
    except ClientError as e:
        logger.error(f"S3 error creating multipart upload: {e}")
        return server_error_response(f"Failed to create upload: {str(e)}")


def complete_upload(event: Dict[str, Any], upload_id: str) -> Dict[str, Any]:
    """
    Complete a multipart upload.
    
    Requires the ETags from all uploaded parts.
    """
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    # Require authentication
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    user_id = user.get("sub")
    
    
    # Validate user has access to this application
    has_access, error_msg, _ = _validate_application_access(user_id, application_id)
    if not has_access:
        return forbidden_response(error_msg)
    
    # Get upload record from database
    upload = execute_query(
        """
        SELECT id, application_id, user_id, bucket, s3_key, filename, upload_id, status
        FROM uploads
        WHERE id = %s AND application_id = %s
        """,
        (upload_id, application_id),
        fetch_one=True
    )
    
    if not upload:
        return not_found_response("Upload")
    
    # Check ownership or admin
    if upload["user_id"] != user_id and not is_application_admin(event, application_id):
        return forbidden_response("You can only complete your own uploads")
    
    if upload["status"] == "completed":
        return error_response("Upload already completed", 400)
    
    if upload["status"] not in ("pending", "uploading"):
        return error_response(f"Cannot complete upload in status: {upload['status']}", 400)
    
    # Parse request body
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body", 400)
    
    parts = body.get("parts", [])
    if not parts:
        return validation_error_response(["parts array is required with ETags"])
    
    # Get bucket name
    bucket_name = _get_bucket_name(upload["bucket"])
    
    try:
        # Format parts for S3
        s3_parts = [
            {
                "PartNumber": p["part_number"],
                "ETag": p["etag"]
            }
            for p in sorted(parts, key=lambda x: x["part_number"])
        ]
        
        # Complete multipart upload
        response = s3_client.complete_multipart_upload(
            Bucket=bucket_name,
            Key=upload["s3_key"],
            UploadId=upload["upload_id"],
            MultipartUpload={"Parts": s3_parts}
        )
        
        location = response.get("Location", f"s3://{bucket_name}/{upload['s3_key']}")
        
        # Update database record
        execute_update(
            """
            UPDATE uploads
            SET status = 'completed', completed_at = NOW(), updated_at = NOW()
            WHERE id = %s
            RETURNING id
            """,
            (upload_id,)
        )
        
        # Generate access URL
        # For public bucket: return direct URL
        # For private bucket: return S3 URI only (pre-signed URLs generated on-demand)
        if upload["bucket"] == "public":
            access_url = f"https://{bucket_name}.s3.amazonaws.com/{upload['s3_key']}"
        else:
            # Private files: don't return pre-signed URL here
            # Users must request access via GET /uploads/{id} endpoint
            access_url = None
        
        response_data = {
            "success": True,
            "id": str(upload["id"]),
            "filename": upload["filename"],
            "location": location,
            "bucket": bucket_name,
            "bucket_type": upload["bucket"],
            "key": upload["s3_key"]
        }
        
        # Only include URL for public files
        if access_url:
            response_data["url"] = access_url
        else:
            # For private files, indicate how to get access
            response_data["access"] = "Use GET /uploads/{id} to request access URL"
        
        return success_response(response_data)
    
    except ClientError as e:
        logger.error(f"S3 error completing multipart upload: {e}")
        
        # Update status to failed
        execute_update(
            "UPDATE uploads SET status = 'failed', updated_at = NOW() WHERE id = %s",
            (upload_id,)
        )
        
        return server_error_response(f"Failed to complete upload: {str(e)}")


def abort_upload(event: Dict[str, Any], upload_id: str) -> Dict[str, Any]:
    """
    Abort a multipart upload and cleanup.
    """
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    # Require authentication
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    user_id = user.get("sub")
    
    
    # Validate user has access to this application
    has_access, error_msg, _ = _validate_application_access(user_id, application_id)
    if not has_access:
        return forbidden_response(error_msg)
    
    # Get upload record
    upload = execute_query(
        """
        SELECT id, application_id, user_id, bucket, s3_key, upload_id, status
        FROM uploads
        WHERE id = %s AND application_id = %s
        """,
        (upload_id, application_id),
        fetch_one=True
    )
    
    if not upload:
        return not_found_response("Upload")
    
    # Check ownership or admin
    if upload["user_id"] != user_id and not is_application_admin(event, application_id):
        return forbidden_response("You can only abort your own uploads")
    
    if upload["status"] == "completed":
        return error_response("Cannot abort completed upload", 400)
    
    bucket_name = _get_bucket_name(upload["bucket"])
    
    try:
        # Abort multipart upload in S3
        if upload["upload_id"]:
            s3_client.abort_multipart_upload(
                Bucket=bucket_name,
                Key=upload["s3_key"],
                UploadId=upload["upload_id"]
            )
        
        # Update database record
        execute_update(
            "UPDATE uploads SET status = 'aborted', updated_at = NOW() WHERE id = %s",
            (upload_id,)
        )
        
        return success_response({
            "success": True,
            "message": "Upload aborted successfully"
        })
    
    except ClientError as e:
        logger.error(f"S3 error aborting multipart upload: {e}")
        # Still mark as aborted in DB
        execute_update(
            "UPDATE uploads SET status = 'aborted', updated_at = NOW() WHERE id = %s",
            (upload_id,)
        )
        return success_response({
            "success": True,
            "message": "Upload aborted (S3 cleanup may have failed)"
        })


def get_upload(event: Dict[str, Any], upload_id: str) -> Dict[str, Any]:
    """
    Get details of a specific upload.
    
    For private files:
    - Only owner/admin/editor can get pre-signed access URLs
    - Regular users cannot access private files
    
    For public files:
    - Anyone with application access can get the URL
    """
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    # Require authentication
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    user_id = user.get("sub")
    
    
    # Validate user has access to this application and get their role
    has_access, error_msg, user_role = _validate_application_access(user_id, application_id)
    if not has_access:
        return forbidden_response(error_msg)
    
    # Check if user has elevated permissions (can access private files)
    can_access_private = user_role in ("owner", "admin", "editor")
    
    # Get upload record
    query = """
        SELECT id, application_id, user_id, bucket, s3_key, filename,
               content_type, file_size, status, entity_type, entity_id,
               metadata, created_at, completed_at
        FROM uploads
        WHERE id = %s AND application_id = %s
    """
    upload = execute_query(query, (upload_id, application_id), fetch_one=True)
    
    if not upload:
        return not_found_response("Upload")
    
    # Build response
    result = dict(upload)
    
    # Handle access URL based on bucket type and user role
    if upload["status"] == "completed":
        bucket_name = _get_bucket_name(upload["bucket"])
        
        if upload["bucket"] == "public":
            # Public files: anyone with app access can get the URL
            result["url"] = f"https://{bucket_name}.s3.amazonaws.com/{upload['s3_key']}"
        
        elif upload["bucket"] == "private":
            # Private files: only owner/admin/editor can get pre-signed URL
            if can_access_private:
                result["url"] = s3_client.generate_presigned_url(
                    ClientMethod="get_object",
                    Params={"Bucket": bucket_name, "Key": upload["s3_key"]},
                    ExpiresIn=3600
                )
                result["url_expires_in"] = 3600
            else:
                # Regular users cannot access private files
                return forbidden_response(
                    "You do not have permission to access this private file. "
                    "Only owners, admins, and editors can access private uploads."
                )
    
    return success_response(result)


def list_uploads(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    List uploads for the current user or application (admin/editor).
    
    Note: This endpoint returns metadata only, not access URLs.
    Use GET /uploads/{id} to get a pre-signed access URL for a specific file.
    
    Access rules:
    - owner/admin: can see all uploads in the application
    - editor: can see all uploads in the application
    - viewer/user: can only see their own uploads
    """
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    # Require authentication
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    user_id = user.get("sub")
    
    
    # Validate user has access to this application and get their role
    has_access, error_msg, user_role = _validate_application_access(user_id, application_id)
    if not has_access:
        return forbidden_response(error_msg)
    
    # Check if user has elevated permissions
    can_view_all = user_role in ("owner", "admin", "editor")
    
    query_params = event.get("queryStringParameters") or {}
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 20)), 100)
    offset = (page - 1) * page_size
    
    # Build filters
    where_clauses = ["application_id = %s"]
    params = [application_id]
    
    # Non-elevated users can only see their own uploads
    if not can_view_all:
        where_clauses.append("user_id = %s")
        params.append(user_id)
    
    # Optional status filter
    status = query_params.get("status")
    if status:
        where_clauses.append("status = %s")
        params.append(status)
    
    # Optional entity filter
    entity_type = query_params.get("entity_type")
    entity_id = query_params.get("entity_id")
    if entity_type:
        where_clauses.append("entity_type = %s")
        params.append(entity_type)
    if entity_id:
        where_clauses.append("entity_id = %s")
        params.append(entity_id)
    
    where_sql = " AND ".join(where_clauses)
    
    # Get total count
    count_result = execute_query(
        f"SELECT COUNT(*) as total FROM uploads WHERE {where_sql}",
        tuple(params),
        fetch_one=True
    )
    total = count_result["total"] if count_result else 0
    
    # Get uploads
    query = f"""
        SELECT id, application_id, user_id, bucket, s3_key, filename,
               content_type, file_size, status, entity_type, entity_id,
               created_at, completed_at
        FROM uploads
        WHERE {where_sql}
        ORDER BY created_at DESC
        LIMIT %s OFFSET %s
    """
    
    uploads = execute_query(query, tuple(params) + (page_size, offset))
    
    # Add URLs for PUBLIC completed uploads only
    # Private files require calling GET /uploads/{id} for access
    for upload in uploads:
        if upload["status"] == "completed" and upload["bucket"] == "public":
            bucket_name = _get_bucket_name(upload["bucket"])
            upload["url"] = f"https://{bucket_name}.s3.amazonaws.com/{upload['s3_key']}"
        elif upload["status"] == "completed" and upload["bucket"] == "private":
            # Indicate that access URL must be requested separately
            upload["access"] = "GET /uploads/{id}"
    
    return paginated_response(uploads, total, page, page_size)

