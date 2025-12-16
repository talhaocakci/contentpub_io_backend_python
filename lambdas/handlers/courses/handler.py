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
from typing import Any, Dict
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.db import execute_query, execute_insert, execute_update, execute_delete
from shared.auth import get_user_from_event, is_admin
from shared.application import get_application_id, is_application_admin
from shared.response import (
    success_response, created_response, error_response,
    not_found_response, unauthorized_response, forbidden_response,
    paginated_response, validation_error_response, server_error_response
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
            if path_params.get("id"):
                return get_course(event, path_params["id"])
            return list_courses(event)
        
        elif http_method == "POST":
            return create_course(event)
        
        elif http_method == "PUT":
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
    
    # Build filter - always filter by application_id
    where_clauses = ["c.type = 'course'", "c.application_id = %s"]
    params = [application_id]
    
    # Status filtering based on user type
    if admin_user:
        # Admin: use status filter if provided, otherwise show all
        status = query_params.get("status")
        if status:
            where_clauses.append("c.status = %s")
            params.append(status)
    else:
        # Regular user: always filter by published
        where_clauses.append("c.status = %s")
        params.append("published")
    
    if difficulty:
        where_clauses.append("co.difficulty = %s")
        params.append(difficulty)
    
    where_clause = "WHERE " + " AND ".join(where_clauses)
    
    # Get total count
    count_query = f"""
        SELECT COUNT(*) as total 
        FROM contents c
        JOIN courses co ON co.content_id = c.id
        {where_clause}
    """
    count_result = execute_query(count_query, tuple(params), fetch_one=True)
    total = count_result["total"] if count_result else 0
    
    # Get courses
    query = f"""
        SELECT 
            co.id as course_id,
            c.id as content_id,
            c.title,
            c.description,
            c.thumbnail_url,
            c.application_id,
            c.status,
            co.duration_minutes,
            co.difficulty,
            c.created_at,
            c.updated_at,
            (
                SELECT COUNT(*) 
                FROM course_curriculum cc 
                WHERE cc.course_id = co.id
            ) as curriculum_count
        FROM contents c
        JOIN courses co ON co.content_id = c.id
        {where_clause}
        ORDER BY c.created_at DESC
        LIMIT %s OFFSET %s
    """
    params.extend([page_size, offset])
    
    courses = execute_query(query, tuple(params))
    
    return paginated_response(courses, total, page, page_size)


def get_course(event: Dict[str, Any], course_id: str) -> Dict[str, Any]:
    """Get a course with full curriculum."""
    # Require application_id header
    application_id = get_application_id(event)
    if not application_id:
        return error_response("Missing required header: x-application-id", 400)
    
    # Get course details
    query = """
        SELECT 
            co.id as course_id,
            c.id as content_id,
            c.title,
            c.description,
            c.thumbnail_url,
            c.application_id,
            c.metadata,
            co.duration_minutes,
            co.difficulty,
            c.created_at,
            c.updated_at
        FROM courses co
        JOIN contents c ON c.id = co.content_id
        WHERE co.id = %s AND c.application_id = %s
    """
    
    course = execute_query(query, (course_id, application_id), fetch_one=True)
    
    if not course:
        # Try finding by content_id
        query = """
            SELECT 
                co.id as course_id,
                c.id as content_id,
                c.title,
                c.description,
                c.thumbnail_url,
                c.application_id,
                c.metadata,
                co.duration_minutes,
                co.difficulty,
                c.created_at,
                c.updated_at
            FROM courses co
            JOIN contents c ON c.id = co.content_id
            WHERE co.content_id = %s AND c.application_id = %s
        """
        course = execute_query(query, (course_id, application_id), fetch_one=True)
        
        if not course:
            return not_found_response("Course")
    
    # Get curriculum grouped by section
    curriculum_query = """
        SELECT 
            cc.id,
            cc.section_title,
            cc.order_index,
            cc.is_preview,
            c.id as content_id,
            c.type,
            c.title,
            c.description,
            c.thumbnail_url,
            c.metadata
        FROM course_curriculum cc
        JOIN contents c ON c.id = cc.content_id
        WHERE cc.course_id = %s
        ORDER BY cc.order_index
    """
    
    curriculum_items = execute_query(curriculum_query, (course["course_id"],))
    
    # Group by section
    sections = {}
    for item in curriculum_items:
        section = item["section_title"] or "Default"
        if section not in sections:
            sections[section] = []
        sections[section].append({
            "id": item["id"],
            "content_id": item["content_id"],
            "type": item["type"],
            "title": item["title"],
            "description": item["description"],
            "thumbnail_url": item["thumbnail_url"],
            "is_preview": item["is_preview"],
            "order_index": item["order_index"],
            "metadata": item["metadata"]
        })
    
    course["curriculum"] = [
        {"section": section, "items": items}
        for section, items in sections.items()
    ]
    course["total_items"] = len(curriculum_items)
    
    return success_response(course)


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
    
    # Create content entry first with application_id
    content_query = """
        INSERT INTO contents (application_id, type, title, description, thumbnail_url, product_id, metadata, status)
        VALUES (%s, 'course', %s, %s, %s, %s, %s, %s)
        RETURNING id
    """
    
    content = execute_insert(content_query, (
        application_id,
        body["title"],
        body.get("description"),
        body.get("thumbnail_url"),
        body.get("product_id"),
        json.dumps(body.get("metadata", {})),
        body.get("status", "draft")
    ))
    
    # Create course entry with application_id
    course_query = """
        INSERT INTO courses (application_id, content_id, duration_minutes, difficulty)
        VALUES (%s, %s, %s, %s)
        RETURNING id, content_id, duration_minutes, difficulty, created_at
    """
    
    course = execute_insert(course_query, (
        application_id,
        content["id"],
        body.get("duration_minutes", 0),
        body.get("difficulty", "beginner")
    ))
    
    course["title"] = body["title"]
    course["description"] = body.get("description")
    course["status"] = body.get("status", "draft")
    course["application_id"] = application_id
    
    return created_response(course)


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
    
    # Check course exists within this application
    existing = execute_query(
        "SELECT id, content_id FROM courses WHERE id = %s AND application_id = %s",
        (course_id, application_id),
        fetch_one=True
    )
    if not existing:
        return not_found_response("Course")
    
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return error_response("Invalid JSON body")
    
    # Update course fields
    course_updates = []
    course_params = []
    
    if "duration_minutes" in body:
        course_updates.append("duration_minutes = %s")
        course_params.append(body["duration_minutes"])
    if "difficulty" in body:
        course_updates.append("difficulty = %s")
        course_params.append(body["difficulty"])
    
    if course_updates:
        course_params.append(course_id)
        execute_update(f"""
            UPDATE courses SET {", ".join(course_updates)}
            WHERE id = %s
        """, tuple(course_params), returning=False)
    
    # Update content fields
    content_updates = []
    content_params = []
    
    if "title" in body:
        content_updates.append("title = %s")
        content_params.append(body["title"])
    if "description" in body:
        content_updates.append("description = %s")
        content_params.append(body["description"])
    if "thumbnail_url" in body:
        content_updates.append("thumbnail_url = %s")
        content_params.append(body["thumbnail_url"])
    
    if content_updates:
        content_params.append(existing["content_id"])
        execute_update(f"""
            UPDATE contents SET {", ".join(content_updates)}
            WHERE id = %s
        """, tuple(content_params), returning=False)
    
    # Return updated course
    return get_course(event, course_id)
