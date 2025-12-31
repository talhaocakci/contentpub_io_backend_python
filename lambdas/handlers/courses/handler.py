"""
Courses API Lambda Handler

Endpoints:
- GET /courses - List all published courses (filtered by application_id)
- GET /courses/{id} - Get course with curriculum
- POST /admin/courses - Create course (application admin only)
- PUT /admin/courses/{id} - Update course (application admin only)

Requires x-application-id header for all requests.
"""

import json
import logging
from typing import Any, Dict, List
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
    path = event.get("path") or event.get("rawPath", "")
    
    try:
        if http_method == "GET":
            if path_params.get("id"):
                return get_course(event, path_params["id"])
            return list_courses(event)
        
        elif http_method == "POST":
            # Admin curriculum reorder endpoint
            if "curriculum/reorder" in path and path_params.get("id"):
                return reorder_curriculum(event, path_params["id"])
            return create_course(event)
        
        elif http_method in ("PUT", "PATCH"):
            # Replace entire curriculum (section-grouped format)
            if "/curriculum" in path and not path_params.get("itemId") and path_params.get("id"):
                return replace_curriculum(event, path_params["id"])
            # Update single curriculum item without changing order
            if "curriculum" in path and path_params.get("itemId") and path_params.get("id"):
                return update_curriculum_item(event, path_params["id"], path_params["itemId"])
            if not path_params.get("id"):
                return error_response("Course ID required", 400)
            return update_course(event, path_params["id"])
        
        elif http_method == "OPTIONS":
            return success_response()
        
        else:
            return error_response(f"Method {http_method} not allowed", 405)
    
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return server_error_response(str(e))


def list_courses(event: Dict[str, Any]) -> Dict[str, Any]:
    """List courses with pagination, filtered by application_id and status based on user role."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    query_params = event.get("queryStringParameters") or {}
    admin_user = is_admin(event)
    
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 20)), 100)
    offset = (page - 1) * page_size
    difficulty = query_params.get("difficulty")
    
    filters = {}
    if not admin_user:
        filters["status"] = "published"
    else:
        status = query_params.get("status")
        if status:
            filters["status"] = status
    if difficulty:
        filters["difficulty"] = difficulty
    
    courses, total = ds.list_courses(application_id, filters=filters, limit=page_size, offset=offset)
    
    # Enrich with content fields
    contents = ds.list_contents_by_application(application_id)
    content_map = {c["id"]: c for c in contents}
    enriched: List[Dict[str, Any]] = []
    for course in courses:
        content = content_map.get(course.get("content_id"))
        if not content:
            continue
        enriched.append({
            "course_id": course.get("id"),
            "content_id": content.get("id"),
            "title": content.get("title"),
            "description": content.get("description"),
            "thumbnail_url": content.get("thumbnail_url"),
            "application_id": content.get("application_id"),
            "status": content.get("status"),
            "duration_minutes": course.get("duration_minutes"),
            "difficulty": course.get("difficulty"),
            "created_at": content.get("created_at"),
            "updated_at": content.get("updated_at"),
            "curriculum_count": len(course.get("curriculum", []))
        })
    
    return paginated_response(enriched, total, page, page_size)


def get_course(event: Dict[str, Any], course_id: str) -> Dict[str, Any]:
    """Get a course with full curriculum."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    query_params = event.get("queryStringParameters") or {}
    page = int(query_params.get("page", 1))
    page_size = min(int(query_params.get("page_size", 50)), 200)
    offset = (page - 1) * page_size
    
    course = ds.get_course(course_id)
    if not course:
        # Try locate by content_id within application
        courses = ds.list_courses_by_application(application_id)
        course = next((c for c in courses if c.get("content_id") == course_id), None)
        if not course:
            return not_found_response("Course")
    
    # Ensure application match
    content = ds.get_content(course.get("content_id"))
    if not content or content.get("application_id") != application_id:
        return not_found_response("Course")
    
    # Build curriculum grouped by section (already embedded)
    curriculum_items = sorted(course.get("curriculum", []) or [], key=lambda x: x.get("order_index", 0))
    
    total_items = len(curriculum_items)
    page_items = curriculum_items[offset:offset + page_size]
    
    sections = {}
    for item in page_items:
        section = item.get("section") or "Default"
        sections.setdefault(section, []).append({
            "id": item.get("id"),
            "content_id": item.get("content_id"),
            "type": item.get("type"),
            "title": item.get("title"),
            "description": item.get("description"),
            "thumbnail_url": item.get("thumbnail_url"),
            "is_preview": item.get("is_preview", False),
            "order_index": item.get("order_index", 0),
            "files": item.get("files", []),
            "metadata": item.get("metadata", {})
        })
    
    course_resp = {
        "course_id": course.get("id"),
        "content_id": content.get("id"),
        "title": content.get("title"),
        "description": content.get("description"),
        "thumbnail_url": content.get("thumbnail_url"),
        "application_id": content.get("application_id"),
        "metadata": content.get("metadata"),
        "duration_minutes": course.get("duration_minutes"),
        "difficulty": course.get("difficulty"),
        "created_at": content.get("created_at"),
        "updated_at": content.get("updated_at"),
        "curriculum": [
        {"section": section, "items": items}
        for section, items in sections.items()
        ],
        "total_items": total_items,
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total_items": total_items,
            "total_pages": (total_items + page_size - 1) // page_size if page_size else 0,
            "has_next": page * page_size < total_items,
            "has_prev": page > 1
        }
    }
    
    return success_response(course_resp)


def create_course(event: Dict[str, Any]) -> Dict[str, Any]:
    """Create a new course (application admin only)."""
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
    
    # Validate
    errors = []
    if not body.get("title"):
        errors.append("title is required")
    
    if errors:
        return validation_error_response(errors)
    
    curriculum_input = body.get("curriculum", []) or []
    normalized_curriculum = normalize_curriculum(curriculum_input)
    
    content_payload = {
        "id": str(uuid4()),
        "application_id": application_id,
        "type": "course",
        "title": body["title"],
        "description": body.get("description"),
        "thumbnail_url": body.get("thumbnail_url"),
        "metadata": body.get("metadata", {}),
        "status": body.get("status", "draft")
    }
    content = ds.create_content(content_payload)
    
    course_payload = {
        "id": str(uuid4()),
        "application_id": application_id,
        "content_id": content["id"],
        "duration_minutes": body.get("duration_minutes", 0),
        "difficulty": body.get("difficulty", "beginner"),
        "curriculum": normalized_curriculum
    }
    course = ds.create_course(course_payload)
    
    response = {
        "course_id": course["id"],
        "content_id": content["id"],
        "title": content["title"],
        "description": content.get("description"),
        "thumbnail_url": content.get("thumbnail_url"),
        "status": content.get("status"),
        "application_id": application_id,
        "duration_minutes": course.get("duration_minutes"),
        "difficulty": course.get("difficulty"),
        "curriculum": course.get("curriculum", []),
        "created_at": content.get("created_at")
    }
    
    return created_response(response)


def update_course(event: Dict[str, Any], course_id: str) -> Dict[str, Any]:
    """Update a course (application admin only)."""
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
    
    existing = ds.get_course(course_id)
    if not existing:
        return not_found_response("Course")
    content = ds.get_content(existing.get("content_id"))
    if not content or content.get("application_id") != application_id:
        return not_found_response("Course")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    course_updates: Dict[str, Any] = {}
    content_updates: Dict[str, Any] = {}
    
    if "duration_minutes" in body:
        course_updates["duration_minutes"] = body["duration_minutes"]
    if "difficulty" in body:
        course_updates["difficulty"] = body["difficulty"]
    if "curriculum" in body:
        course_updates["curriculum"] = normalize_curriculum(body.get("curriculum") or [], preserve_ids=True)
    
    if "title" in body:
        content_updates["title"] = body["title"]
    if "description" in body:
        content_updates["description"] = body["description"]
    if "thumbnail_url" in body:
        content_updates["thumbnail_url"] = body["thumbnail_url"]
    if "metadata" in body:
        content_updates["metadata"] = body["metadata"]
    if "status" in body:
        content_updates["status"] = body["status"]
    
    if course_updates:
        ds.update_course(course_id, course_updates)
    if content_updates:
        ds.update_content(existing["content_id"], content_updates)
    
    return get_course(event, course_id)


def replace_curriculum(event: Dict[str, Any], course_id: str) -> Dict[str, Any]:
    """Replace entire course curriculum with section-grouped format."""
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    if not is_application_admin(event, application_id):
        return forbidden_response(f"Admin privileges required for application: {application_id}")
    
    existing = ds.get_course(course_id)
    if not existing:
        return not_found_response("Course")
    content = ds.get_content(existing.get("content_id"))
    if not content or content.get("application_id") != application_id:
        return not_found_response("Course")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    # Expect: {"curriculum": [{"section": "...", "items": [...]}]}
    curriculum_sections = body.get("curriculum", [])
    if not isinstance(curriculum_sections, list):
        return validation_error_response(["curriculum must be an array of sections"])
    
    # Flatten sections into a single list of items
    flat_items = []
    order_index = 0
    for section_obj in curriculum_sections:
        section_name = section_obj.get("section", "Default")
        items = section_obj.get("items", [])
        for item in items:
            # Preserve existing ID if present, otherwise generate new
            item_id = item.get("id") or str(uuid4())
            flat_items.append({
                "id": item_id,
                "order_index": order_index,
                "section": section_name,
                "title": item.get("title"),
                "description": item.get("description"),
                "type": item.get("type"),
                "is_preview": item.get("is_preview", False),
                "content_id": item.get("content_id"),
                "thumbnail_url": item.get("thumbnail_url"),
                "files": item.get("files", []),
                "metadata": item.get("metadata", {})
            })
            order_index += 1
    
    ds.update_course(course_id, {"curriculum": flat_items})
    return get_course(event, course_id)


def update_curriculum_item(event: Dict[str, Any], course_id: str, item_id: str) -> Dict[str, Any]:
    """Update a single curriculum item without changing order."""
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    if not is_application_admin(event, application_id):
        return forbidden_response(f"Admin privileges required for application: {application_id}")
    
    course = ds.get_course(course_id)
    if not course:
        return not_found_response("Course")
    content = ds.get_content(course.get("content_id"))
    if not content or content.get("application_id") != application_id:
        return not_found_response("Course")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    items = course.get("curriculum", []) or []
    found = False
    for item in items:
        if str(item.get("id")) == str(item_id):
            if "title" in body:
                item["title"] = body["title"]
            if "description" in body:
                item["description"] = body["description"]
            if "files" in body:
                item["files"] = body.get("files") or []
            if "metadata" in body:
                item["metadata"] = body.get("metadata") or {}
            # order_index intentionally not changed here
            found = True
            break
    
    if not found:
        return not_found_response("Curriculum item")
    
    ds.update_course(course_id, {"curriculum": items})
    return get_course(event, course_id)


def reorder_curriculum(event: Dict[str, Any], course_id: str) -> Dict[str, Any]:
    """Reorder curriculum items using provided list of item IDs."""
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    user = get_user_from_event(event)
    if not user:
        return unauthorized_response()
    
    if not is_application_admin(event, application_id):
        return forbidden_response(f"Admin privileges required for application: {application_id}")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    item_ids = body.get("item_ids") or body.get("order") or []
    if not isinstance(item_ids, list) or not item_ids:
        return validation_error_response(["item_ids is required and must be a non-empty list"])
    
    course = ds.get_course(course_id)
    if not course:
        return not_found_response("Course")
    content = ds.get_content(course.get("content_id"))
    if not content or content.get("application_id") != application_id:
        return not_found_response("Course")
    
    items = course.get("curriculum", []) or []
    item_map = {str(it.get("id")): it for it in items}
    if any(str(i) not in item_map for i in item_ids):
        return validation_error_response(["All item_ids must exist in curriculum"])
    
    reordered = []
    for idx, iid in enumerate(item_ids):
        item = item_map[str(iid)]
        item["order_index"] = idx
        reordered.append(item)
    
    ds.update_course(course_id, {"curriculum": reordered})
    return get_course(event, course_id)


def normalize_curriculum(curriculum: List[Dict[str, Any]], preserve_ids: bool = False) -> List[Dict[str, Any]]:
    """Normalize curriculum items: ensure id, order_index, defaults."""
    normalized = []
    for idx, item in enumerate(curriculum):
        if not isinstance(item, dict):
            continue
        cid = item.get("id") if preserve_ids else item.get("id") or str(uuid4())
        order_index = item.get("order_index")
        if order_index is None:
            order_index = idx
        normalized.append({
            "id": cid,
            "order_index": order_index,
            "title": item.get("title"),
            "description": item.get("description"),
            "files": item.get("files") or [],
            "metadata": item.get("metadata", {}),
            "type": item.get("type"),
            "content_id": item.get("content_id"),
            "thumbnail_url": item.get("thumbnail_url"),
            "is_preview": item.get("is_preview", False),
            "section": item.get("section"),
        })
    normalized.sort(key=lambda x: x.get("order_index", 0))
    return normalized
