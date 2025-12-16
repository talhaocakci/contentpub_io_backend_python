"""
DynamoDB-backed content access cache.
Maps user_id -> {content_id: expiry_date}
"""
import logging
import os
from datetime import datetime, timezone, timedelta
from typing import Dict, Optional
import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()

# Global DynamoDB resource (reused across Lambda invocations)
_dynamodb = None
_table = None


def get_dynamodb_table():
    """Get DynamoDB table resource (singleton pattern for Lambda reuse)."""
    global _dynamodb, _table
    
    if _table is None:
        table_name = os.environ.get("USER_CONTENT_ACCESS_TABLE")
        if not table_name:
            raise ValueError("USER_CONTENT_ACCESS_TABLE environment variable not set")
        
        _dynamodb = boto3.resource('dynamodb')
        _table = _dynamodb.Table(table_name)
        logger.info(f"DynamoDB table initialized: {table_name}")
    
    return _table


def update_user_content_access(user_id: str, content_access_map: Dict[str, str]) -> bool:
    """
    Update user's content access map in DynamoDB.
    
    Args:
        user_id: User UUID
        content_access_map: Dict of {content_id: expiry_date_str or "lifetime"}
    
    Returns:
        True if update succeeded
    """
    try:
        table = get_dynamodb_table()
        
        # Calculate TTL (use furthest expiry + 90 days, or 1 year for lifetime)
        ttl = _calculate_ttl(content_access_map)
        
        item = {
            'user_id': user_id,
            'content_access': content_access_map,
            'updated_at': datetime.now(timezone.utc).isoformat(),
            'ttl': ttl
        }
        
        table.put_item(Item=item)
        
        logger.info(f"Updated content access for user {user_id}: {len(content_access_map)} contents")
        return True
        
    except ClientError as e:
        logger.error(f"DynamoDB PUT error: {e}")
        return False


def get_user_content_access(user_id: str) -> Optional[Dict[str, str]]:
    """
    Get user's content access map from DynamoDB.
    
    Returns:
        Dict of {content_id: expiry_date_str or "lifetime"}, or None if not found
    """
    try:
        table = get_dynamodb_table()
        
        response = table.get_item(
            Key={'user_id': user_id},
            ProjectionExpression='content_access',
            ConsistentRead=False  # Eventually consistent is fine for this use case
        )
        
        if 'Item' in response:
            content_access = response['Item'].get('content_access', {})
            logger.info(f"Retrieved content access for user {user_id}: {len(content_access)} contents")
            return content_access
        
        logger.info(f"No content access found for user {user_id}")
        return None
        
    except ClientError as e:
        logger.error(f"DynamoDB GET error: {e}")
        return None


def check_content_access(user_id: str, content_id: str) -> bool:
    """
    Check if user has valid access to a specific content.
    
    Returns:
        True if user has current access to the content
    """
    content_access = get_user_content_access(user_id)
    
    if not content_access:
        logger.info(f"User {user_id} has no content access entries")
        return False
    
    expiry_str = content_access.get(content_id)
    
    if not expiry_str:
        logger.info(f"User {user_id} does not have access to content {content_id}")
        return False
    
    # Check if lifetime access
    if expiry_str == "lifetime":
        logger.info(f"User {user_id} has lifetime access to content {content_id}")
        return True
    
    # Check if not expired
    try:
        expiry_date = datetime.fromisoformat(expiry_str.replace('Z', '+00:00'))
        now = datetime.now(timezone.utc)
        
        if expiry_date > now:
            days_remaining = (expiry_date - now).days
            logger.info(f"User {user_id} has access to content {content_id} (expires in {days_remaining} days)")
            return True
        else:
            logger.info(f"User {user_id}'s access to content {content_id} has expired")
            return False
            
    except (ValueError, AttributeError) as e:
        logger.error(f"Invalid expiry date format for content {content_id}: {expiry_str} - {e}")
        return False


def delete_user_content_access(user_id: str) -> bool:
    """
    Delete user's content access entry.
    Useful when user has no active memberships.
    """
    try:
        table = get_dynamodb_table()
        table.delete_item(Key={'user_id': user_id})
        logger.info(f"Deleted content access for user {user_id}")
        return True
    except ClientError as e:
        logger.error(f"DynamoDB DELETE error: {e}")
        return False


def _calculate_ttl(content_access_map: Dict[str, str]) -> int:
    """
    Calculate TTL timestamp for DynamoDB.
    
    Returns Unix timestamp = furthest expiry + 90 days, or 1 year from now for lifetime.
    """
    max_expiry = None
    has_lifetime = False
    
    for expiry_str in content_access_map.values():
        if expiry_str == "lifetime":
            has_lifetime = True
            continue
        
        try:
            expiry_date = datetime.fromisoformat(expiry_str.replace('Z', '+00:00'))
            if not max_expiry or expiry_date > max_expiry:
                max_expiry = expiry_date
        except (ValueError, AttributeError):
            continue
    
    if has_lifetime:
        # Lifetime access: TTL = 1 year from now
        ttl_date = datetime.now(timezone.utc) + timedelta(days=365)
    elif max_expiry:
        # TTL = furthest expiry + 90 days grace period
        ttl_date = max_expiry + timedelta(days=90)
    else:
        # Fallback: 30 days from now
        ttl_date = datetime.now(timezone.utc) + timedelta(days=30)
    
    return int(ttl_date.timestamp())

