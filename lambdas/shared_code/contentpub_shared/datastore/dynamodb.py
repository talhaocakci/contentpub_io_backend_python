"""
DynamoDB datastore implementation.

Implements the optimized schema with:
- Embedded prices in products/memberships
- Embedded contents in products
- Embedded curriculum in courses
- Embedded memberships in users
- Embedded applications in users
- Embedded contributors in applications
- Embedded content_access in user memberships
"""

import os
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from decimal import Decimal
import json

import boto3
from boto3.dynamodb.conditions import Key, Attr

from .base import DatastoreBase

logger = logging.getLogger()


def decimal_to_float(obj):
    """Convert Decimal objects to float for JSON serialization."""
    if isinstance(obj, Decimal):
        return float(obj)
    elif isinstance(obj, dict):
        return {k: decimal_to_float(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [decimal_to_float(item) for item in obj]
    return obj


def clean_empty_values(obj):
    """Remove None and empty string values from dict."""
    if isinstance(obj, dict):
        return {k: clean_empty_values(v) for k, v in obj.items() if v not in [None, '', []]}
    elif isinstance(obj, list):
        return [clean_empty_values(item) for item in obj if item not in [None, '']]
    return obj


class DynamoDBDatastore(DatastoreBase):
    """DynamoDB implementation of the datastore interface."""
    
    def __init__(self):
        self.dynamodb = boto3.resource('dynamodb', region_name=os.environ.get('AWS_REGION', 'us-east-1'))
        self.table_prefix = os.environ.get('DYNAMODB_TABLE_PREFIX', 'contentpub-')
        
        # Initialize table references
        self.users_table = self.dynamodb.Table(f"{self.table_prefix}users")
        self.applications_table = self.dynamodb.Table(f"{self.table_prefix}applications")
        self.products_table = self.dynamodb.Table(f"{self.table_prefix}products")
        self.contents_table = self.dynamodb.Table(f"{self.table_prefix}contents")
        self.courses_table = self.dynamodb.Table(f"{self.table_prefix}courses")
        self.memberships_table = self.dynamodb.Table(f"{self.table_prefix}memberships")
        self.coupons_table = self.dynamodb.Table(f"{self.table_prefix}coupons")
        self.transactions_table = self.dynamodb.Table(f"{self.table_prefix}transactions")
        self.user_progress_table = self.dynamodb.Table(f"{self.table_prefix}user-content-progress")
        self.uploads_table = self.dynamodb.Table(f"{self.table_prefix}uploads")
        
        logger.info(f"Initialized DynamoDB datastore with prefix: {self.table_prefix}")
    
    # ============================================================================
    # USERS
    # ============================================================================
    
    def get_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        """Get user with embedded applications and memberships."""
        response = self.users_table.get_item(Key={'id': user_id})
        item = response.get('Item')
        return decimal_to_float(item) if item else None
    
    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        """Get user by email using GSI."""
        response = self.users_table.query(
            IndexName='email-index',
            KeyConditionExpression=Key('email').eq(email),
            Limit=1
        )
        items = response.get('Items', [])
        return decimal_to_float(items[0]) if items else None
    
    def create_user(self, user_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new user with embedded structures."""
        item = {
            'id': user_data['id'],
            'email': user_data['email'],
            'name': user_data.get('name'),
            'avatar_url': user_data.get('avatar_url'),
            'contributor': user_data.get('contributor'),  # Platform role (admin, editor, null)
            'applications': user_data.get('applications', {}),  # {app_id: {role, joined_at}}
            'memberships': user_data.get('memberships', []),  # Array with embedded content_access
            'created_at': user_data.get('created_at', datetime.utcnow().isoformat()),
            'updated_at': datetime.utcnow().isoformat()
        }
        
        item = clean_empty_values(item)
        self.users_table.put_item(Item=item)
        return item
    
    def update_user(self, user_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update user fields."""
        updates['updated_at'] = datetime.utcnow().isoformat()
        
        update_expression = "SET " + ", ".join([f"#{k} = :{k}" for k in updates.keys()])
        expression_attribute_names = {f"#{k}": k for k in updates.keys()}
        expression_attribute_values = {f":{k}": v for k, v in updates.items()}
        
        response = self.users_table.update_item(
            Key={'id': user_id},
            UpdateExpression=update_expression,
            ExpressionAttributeNames=expression_attribute_names,
            ExpressionAttributeValues=expression_attribute_values,
            ReturnValues='ALL_NEW'
        )
        
        return decimal_to_float(response.get('Attributes', {}))
    
    def add_user_application(self, user_id: str, application_id: str, role: str) -> bool:
        """Add application to user.applications and user to application.contributors."""
        joined_at = datetime.utcnow().isoformat()
        
        # Update user
        self.users_table.update_item(
            Key={'id': user_id},
            UpdateExpression='SET applications.#app_id = :role_data, updated_at = :now',
            ExpressionAttributeNames={'#app_id': application_id},
            ExpressionAttributeValues={
                ':role_data': {'role': role, 'joined_at': joined_at},
                ':now': datetime.utcnow().isoformat()
            }
        )
        
        # Update application
        self.applications_table.update_item(
            Key={'id': application_id},
            UpdateExpression='SET contributors.#user_id = :contrib_data, updated_at = :now',
            ExpressionAttributeNames={'#user_id': user_id},
            ExpressionAttributeValues={
                ':contrib_data': {'role': role, 'joined_at': joined_at},
                ':now': datetime.utcnow().isoformat()
            }
        )
        
        return True
    
    def remove_user_application(self, user_id: str, application_id: str) -> bool:
        """Remove application from user and user from application contributors."""
        # Remove from user
        self.users_table.update_item(
            Key={'id': user_id},
            UpdateExpression='REMOVE applications.#app_id SET updated_at = :now',
            ExpressionAttributeNames={'#app_id': application_id},
            ExpressionAttributeValues={':now': datetime.utcnow().isoformat()}
        )
        
        # Remove from application
        self.applications_table.update_item(
            Key={'id': application_id},
            UpdateExpression='REMOVE contributors.#user_id SET updated_at = :now',
            ExpressionAttributeNames={'#user_id': user_id},
            ExpressionAttributeValues={':now': datetime.utcnow().isoformat()}
        )
        
        return True
    
    def update_user_memberships(self, user_id: str, memberships: List[Dict[str, Any]]) -> bool:
        """Replace user's entire memberships array."""
        self.users_table.update_item(
            Key={'id': user_id},
            UpdateExpression='SET memberships = :memberships, updated_at = :now',
            ExpressionAttributeValues={
                ':memberships': memberships,
                ':now': datetime.utcnow().isoformat()
            }
        )
        return True
    
    # ============================================================================
    # APPLICATIONS
    # ============================================================================
    
    def get_application(self, application_id: str) -> Optional[Dict[str, Any]]:
        """Get application with embedded contributors."""
        response = self.applications_table.get_item(Key={'id': application_id})
        item = response.get('Item')
        return decimal_to_float(item) if item else None
    
    def get_application_by_slug(self, slug: str) -> Optional[Dict[str, Any]]:
        """Get application by slug using GSI."""
        response = self.applications_table.query(
            IndexName='slug-index',
            KeyConditionExpression=Key('slug').eq(slug),
            Limit=1
        )
        items = response.get('Items', [])
        return decimal_to_float(items[0]) if items else None
    
    def list_applications(self, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """List all applications."""
        scan_kwargs = {}
        
        if filters and filters.get('status'):
            scan_kwargs['FilterExpression'] = Attr('status').eq(filters['status'])
        
        response = self.applications_table.scan(**scan_kwargs)
        items = response.get('Items', [])
        
        return decimal_to_float(items)
    
    def create_application(self, app_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new application."""
        item = {
            'id': app_data['id'],
            'name': app_data['name'],
            'slug': app_data['slug'],
            'description': app_data.get('description'),
            'logo_url': app_data.get('logo_url'),
            'domain': app_data.get('domain'),
            'settings': app_data.get('settings', {}),
            'status': app_data.get('status', 'active'),
            'contributors': app_data.get('contributors', {}),  # {user_id: {role, joined_at}}
            'created_at': app_data.get('created_at', datetime.utcnow().isoformat()),
            'updated_at': datetime.utcnow().isoformat()
        }
        
        item = clean_empty_values(item)
        self.applications_table.put_item(Item=item)
        return item
    
    def update_application(self, application_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update application fields."""
        updates['updated_at'] = datetime.utcnow().isoformat()
        
        update_expression = "SET " + ", ".join([f"#{k} = :{k}" for k in updates.keys()])
        expression_attribute_names = {f"#{k}": k for k in updates.keys()}
        expression_attribute_values = {f":{k}": v for k, v in updates.items()}
        
        response = self.applications_table.update_item(
            Key={'id': application_id},
            UpdateExpression=update_expression,
            ExpressionAttributeNames=expression_attribute_names,
            ExpressionAttributeValues=expression_attribute_values,
            ReturnValues='ALL_NEW'
        )
        
        return decimal_to_float(response.get('Attributes', {}))
    
    def delete_application(self, application_id: str) -> bool:
        """Delete an application."""
        self.applications_table.delete_item(Key={'id': application_id})
        return True
    
    # ============================================================================
    # PRODUCTS
    # ============================================================================
    
    def get_product(self, product_id: str) -> Optional[Dict[str, Any]]:
        """Get product with embedded prices and contents."""
        response = self.products_table.get_item(Key={'id': product_id})
        item = response.get('Item')
        return decimal_to_float(item) if item else None
    
    def list_products(self, application_id: str, filters: Optional[Dict[str, Any]] = None,
                     limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        """List products for an application."""
        query_kwargs = {
            'IndexName': 'application_id-index',
            'KeyConditionExpression': Key('application_id').eq(application_id),
            'Limit': limit
        }
        
        if filters and filters.get('status'):
            query_kwargs['FilterExpression'] = Attr('status').eq(filters['status'])
        
        # DynamoDB doesn't support offset natively, need to use LastEvaluatedKey
        # For simplicity, we'll fetch all and slice (not optimal for large datasets)
        response = self.products_table.query(**query_kwargs)
        items = response.get('Items', [])
        
        # Count total (requires separate query without limit)
        count_response = self.products_table.query(
            IndexName='application_id-index',
            KeyConditionExpression=Key('application_id').eq(application_id),
            Select='COUNT'
        )
        total = count_response.get('Count', 0)
        
        return decimal_to_float(items), total
    
    def create_product(self, product_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new product with embedded prices and contents."""
        item = {
            'id': product_data['id'],
            'application_id': product_data['application_id'],
            'name': product_data['name'],
            'slug': product_data['slug'],
            'description': product_data.get('description'),
            'thumbnail_url': product_data.get('thumbnail_url'),
            'status': product_data.get('status', 'draft'),
            'prices': product_data.get('prices', []),  # Embedded prices
            'contents': product_data.get('contents', []),  # Embedded [{content_id, order_index}]
            'created_at': product_data.get('created_at', datetime.utcnow().isoformat()),
            'updated_at': datetime.utcnow().isoformat()
        }
        
        item = clean_empty_values(item)
        self.products_table.put_item(Item=item)
        return item
    
    def update_product(self, product_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update product fields. Prices and contents are replaced entirely."""
        updates['updated_at'] = datetime.utcnow().isoformat()
        
        update_expression = "SET " + ", ".join([f"#{k} = :{k}" for k in updates.keys()])
        expression_attribute_names = {f"#{k}": k for k in updates.keys()}
        expression_attribute_values = {f":{k}": v for k, v in updates.items()}
        
        response = self.products_table.update_item(
            Key={'id': product_id},
            UpdateExpression=update_expression,
            ExpressionAttributeNames=expression_attribute_names,
            ExpressionAttributeValues=expression_attribute_values,
            ReturnValues='ALL_NEW'
        )
        
        return decimal_to_float(response.get('Attributes', {}))
    
    def delete_product(self, product_id: str) -> bool:
        """Delete a product."""
        self.products_table.delete_item(Key={'id': product_id})
        return True
    
    def list_products_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        """List all products for an application."""
        response = self.products_table.query(
            IndexName='application_id-index',
            KeyConditionExpression=Key('application_id').eq(application_id)
        )
        return decimal_to_float(response.get('Items', []))
    
    # ============================================================================
    # CONTENTS
    # ============================================================================
    
    def get_content(self, content_id: str) -> Optional[Dict[str, Any]]:
        """Get content by ID."""
        response = self.contents_table.get_item(Key={'id': content_id})
        item = response.get('Item')
        return decimal_to_float(item) if item else None
    
    def list_contents(self, application_id: str, filters: Optional[Dict[str, Any]] = None,
                     limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        """List contents for an application."""
        query_kwargs = {
            'IndexName': 'application_id-index',
            'KeyConditionExpression': Key('application_id').eq(application_id),
            'Limit': limit
        }
        
        if filters and filters.get('status'):
            query_kwargs['FilterExpression'] = Attr('status').eq(filters['status'])
        
        response = self.contents_table.query(**query_kwargs)
        items = response.get('Items', [])
        
        count_response = self.contents_table.query(
            IndexName='application_id-index',
            KeyConditionExpression=Key('application_id').eq(application_id),
            Select='COUNT'
        )
        total = count_response.get('Count', 0)
        
        return decimal_to_float(items), total
    
    def create_content(self, content_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new content item."""
        item = {
            'id': content_data['id'],
            'application_id': content_data['application_id'],
            'type': content_data['type'],
            'title': content_data['title'],
            'description': content_data.get('description'),
            'thumbnail_url': content_data.get('thumbnail_url'),
            'status': content_data.get('status', 'draft'),
            'metadata': content_data.get('metadata', {}),
            'created_at': content_data.get('created_at', datetime.utcnow().isoformat()),
            'updated_at': datetime.utcnow().isoformat()
        }
        
        item = clean_empty_values(item)
        self.contents_table.put_item(Item=item)
        return item
    
    def update_content(self, content_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update content fields."""
        updates['updated_at'] = datetime.utcnow().isoformat()
        
        update_expression = "SET " + ", ".join([f"#{k} = :{k}" for k in updates.keys()])
        expression_attribute_names = {f"#{k}": k for k in updates.keys()}
        expression_attribute_values = {f":{k}": v for k, v in updates.items()}
        
        response = self.contents_table.update_item(
            Key={'id': content_id},
            UpdateExpression=update_expression,
            ExpressionAttributeNames=expression_attribute_names,
            ExpressionAttributeValues=expression_attribute_values,
            ReturnValues='ALL_NEW'
        )
        
        return decimal_to_float(response.get('Attributes', {}))
    
    def delete_content(self, content_id: str) -> bool:
        """Delete a content item."""
        self.contents_table.delete_item(Key={'id': content_id})
        return True
    
    def list_contents_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        """List all contents for an application."""
        response = self.contents_table.query(
            IndexName='application_id-index',
            KeyConditionExpression=Key('application_id').eq(application_id)
        )
        return decimal_to_float(response.get('Items', []))
    
    # ============================================================================
    # COURSES
    # ============================================================================
    
    def get_course(self, course_id: str) -> Optional[Dict[str, Any]]:
        """Get course with embedded curriculum."""
        response = self.courses_table.get_item(Key={'id': course_id})
        item = response.get('Item')
        return decimal_to_float(item) if item else None
    
    def list_courses(self, application_id: str, filters: Optional[Dict[str, Any]] = None,
                    limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        """List courses for an application."""
        query_kwargs = {
            'IndexName': 'application_id-index',
            'KeyConditionExpression': Key('application_id').eq(application_id),
            'Limit': limit
        }
        
        response = self.courses_table.query(**query_kwargs)
        items = response.get('Items', [])
        
        count_response = self.courses_table.query(
            IndexName='application_id-index',
            KeyConditionExpression=Key('application_id').eq(application_id),
            Select='COUNT'
        )
        total = count_response.get('Count', 0)
        
        return decimal_to_float(items), total
    
    def create_course(self, course_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new course with embedded curriculum."""
        item = {
            'id': course_data['id'],
            'application_id': course_data['application_id'],
            'content_id': course_data['content_id'],
            'duration_minutes': course_data.get('duration_minutes', 0),
            'difficulty': course_data.get('difficulty'),
            'curriculum': course_data.get('curriculum', []),  # Embedded [{content_id, order_index, section}]
            'created_at': course_data.get('created_at', datetime.utcnow().isoformat()),
            'updated_at': datetime.utcnow().isoformat()
        }
        
        item = clean_empty_values(item)
        self.courses_table.put_item(Item=item)
        return item
    
    def update_course(self, course_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update course fields. Curriculum is replaced entirely."""
        updates['updated_at'] = datetime.utcnow().isoformat()
        
        update_expression = "SET " + ", ".join([f"#{k} = :{k}" for k in updates.keys()])
        expression_attribute_names = {f"#{k}": k for k in updates.keys()}
        expression_attribute_values = {f":{k}": v for k, v in updates.items()}
        
        response = self.courses_table.update_item(
            Key={'id': course_id},
            UpdateExpression=update_expression,
            ExpressionAttributeNames=expression_attribute_names,
            ExpressionAttributeValues=expression_attribute_values,
            ReturnValues='ALL_NEW'
        )
        
        return decimal_to_float(response.get('Attributes', {}))
    
    def delete_course(self, course_id: str) -> bool:
        """Delete a course."""
        self.courses_table.delete_item(Key={'id': course_id})
        return True
    
    def list_courses_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        """List all courses for an application."""
        response = self.courses_table.query(
            IndexName='application_id-index',
            KeyConditionExpression=Key('application_id').eq(application_id)
        )
        return decimal_to_float(response.get('Items', []))
    
    # ============================================================================
    # MEMBERSHIPS
    # ============================================================================
    
    def get_membership(self, membership_id: str) -> Optional[Dict[str, Any]]:
        """Get membership with embedded prices and products."""
        response = self.memberships_table.get_item(Key={'id': membership_id})
        item = response.get('Item')
        return decimal_to_float(item) if item else None
    
    def list_memberships(self, application_id: str, filters: Optional[Dict[str, Any]] = None,
                        limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        """List memberships for an application."""
        query_kwargs = {
            'IndexName': 'application_id-index',
            'KeyConditionExpression': Key('application_id').eq(application_id),
            'Limit': limit
        }
        
        if filters and filters.get('status'):
            query_kwargs['FilterExpression'] = Attr('status').eq(filters['status'])
        
        response = self.memberships_table.query(**query_kwargs)
        items = response.get('Items', [])
        
        count_response = self.memberships_table.query(
            IndexName='application_id-index',
            KeyConditionExpression=Key('application_id').eq(application_id),
            Select='COUNT'
        )
        total = count_response.get('Count', 0)
        
        return decimal_to_float(items), total
    
    def create_membership(self, membership_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new membership with embedded prices and products."""
        item = {
            'id': membership_data['id'],
            'application_id': membership_data['application_id'],
            'name': membership_data['name'],
            'slug': membership_data['slug'],
            'description': membership_data.get('description'),
            'status': membership_data.get('status', 'draft'),
            'prices': membership_data.get('prices', []),  # Embedded prices
            'products': membership_data.get('products', []),  # Embedded [{product_id, order_index}]
            'created_at': membership_data.get('created_at', datetime.utcnow().isoformat()),
            'updated_at': datetime.utcnow().isoformat()
        }
        
        item = clean_empty_values(item)
        self.memberships_table.put_item(Item=item)
        return item
    
    def update_membership(self, membership_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update membership fields. Prices and products are replaced entirely."""
        updates['updated_at'] = datetime.utcnow().isoformat()
        
        update_expression = "SET " + ", ".join([f"#{k} = :{k}" for k in updates.keys()])
        expression_attribute_names = {f"#{k}": k for k in updates.keys()}
        expression_attribute_values = {f":{k}": v for k, v in updates.items()}
        
        response = self.memberships_table.update_item(
            Key={'id': membership_id},
            UpdateExpression=update_expression,
            ExpressionAttributeNames=expression_attribute_names,
            ExpressionAttributeValues=expression_attribute_values,
            ReturnValues='ALL_NEW'
        )
        
        return decimal_to_float(response.get('Attributes', {}))
    
    def delete_membership(self, membership_id: str) -> bool:
        """Delete a membership."""
        self.memberships_table.delete_item(Key={'id': membership_id})
        return True
    
    def list_memberships_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        """List all memberships for an application."""
        response = self.memberships_table.query(
            IndexName='application_id-index',
            KeyConditionExpression=Key('application_id').eq(application_id)
        )
        return decimal_to_float(response.get('Items', []))
    
    # ============================================================================
    # COUPONS
    # ============================================================================
    
    def get_coupon(self, coupon_id: str) -> Optional[Dict[str, Any]]:
        """Get coupon by ID."""
        response = self.coupons_table.get_item(Key={'id': coupon_id})
        item = response.get('Item')
        return decimal_to_float(item) if item else None
    
    def get_coupon_by_code(self, application_id: str, code: str) -> Optional[Dict[str, Any]]:
        """Get coupon by code within an application using GSI."""
        response = self.coupons_table.query(
            IndexName='application_id-code-index',
            KeyConditionExpression=Key('application_id').eq(application_id) & Key('code').eq(code),
            Limit=1
        )
        items = response.get('Items', [])
        return decimal_to_float(items[0]) if items else None
    
    def get_coupon_by_code(self, code: str, application_id: str) -> Optional[Dict[str, Any]]:
        """Get coupon by code for a specific application."""
        response = self.coupons_table.query(
            IndexName='application_id-index',
            KeyConditionExpression=Key('application_id').eq(application_id),
            FilterExpression='code = :code',
            ExpressionAttributeValues={':code': code}
        )
        items = response.get('Items', [])
        return decimal_to_float(items[0]) if items else None
    
    def list_coupons(self, application_id: str, filters: Optional[Dict[str, Any]] = None,
                    limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        """List coupons for an application."""
        query_kwargs = {
            'IndexName': 'application_id-index',
            'KeyConditionExpression': Key('application_id').eq(application_id),
            'Limit': limit
        }
        
        response = self.coupons_table.query(**query_kwargs)
        items = response.get('Items', [])
        
        count_response = self.coupons_table.query(
            IndexName='application_id-index',
            KeyConditionExpression=Key('application_id').eq(application_id),
            Select='COUNT'
        )
        total = count_response.get('Count', 0)
        
        return decimal_to_float(items), total
    
    def create_coupon(self, coupon_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new coupon."""
        item = {
            'id': coupon_data['id'],
            'application_id': coupon_data['application_id'],
            'code': coupon_data['code'],
            'discount_type': coupon_data['discount_type'],
            'discount_value': coupon_data['discount_value'],
            'max_uses': coupon_data.get('max_uses'),
            'current_uses': coupon_data.get('current_uses', 0),
            'valid_from': coupon_data.get('valid_from'),
            'valid_until': coupon_data.get('valid_until'),
            'membership_ids': coupon_data.get('membership_ids', []),
            'created_at': coupon_data.get('created_at', datetime.utcnow().isoformat()),
            'updated_at': datetime.utcnow().isoformat()
        }
        
        item = clean_empty_values(item)
        self.coupons_table.put_item(Item=item)
        return item
    
    def update_coupon(self, coupon_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update coupon fields."""
        updates['updated_at'] = datetime.utcnow().isoformat()
        
        update_expression = "SET " + ", ".join([f"#{k} = :{k}" for k in updates.keys()])
        expression_attribute_names = {f"#{k}": k for k in updates.keys()}
        expression_attribute_values = {f":{k}": v for k, v in updates.items()}
        
        response = self.coupons_table.update_item(
            Key={'id': coupon_id},
            UpdateExpression=update_expression,
            ExpressionAttributeNames=expression_attribute_names,
            ExpressionAttributeValues=expression_attribute_values,
            ReturnValues='ALL_NEW'
        )
        
        return decimal_to_float(response.get('Attributes', {}))
    
    def delete_coupon(self, coupon_id: str) -> bool:
        """Delete a coupon."""
        self.coupons_table.delete_item(Key={'id': coupon_id})
        return True
    
    # ============================================================================
    # TRANSACTIONS (formerly purchases)
    # ============================================================================
    
    def get_transaction(self, transaction_id: str) -> Optional[Dict[str, Any]]:
        """Get transaction by ID."""
        response = self.transactions_table.get_item(Key={'id': transaction_id})
        item = response.get('Item')
        return decimal_to_float(item) if item else None
    
    def list_transactions(self, filters: Optional[Dict[str, Any]] = None,
                         limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        """List transactions with filters."""
        if filters and filters.get('user_id'):
            # Query by user_id using GSI
            response = self.transactions_table.query(
                IndexName='user_id-index',
                KeyConditionExpression=Key('user_id').eq(filters['user_id']),
                Limit=limit
            )
        elif filters and filters.get('application_id'):
            # Query by application_id using GSI
            response = self.transactions_table.query(
                IndexName='application_id-index',
                KeyConditionExpression=Key('application_id').eq(filters['application_id']),
                Limit=limit
            )
        else:
            # Scan all transactions
            response = self.transactions_table.scan(Limit=limit)
        
        items = response.get('Items', [])
        total = response.get('Count', 0)
        
        return decimal_to_float(items), total
    
    def list_transactions_by_user(self, user_id: str) -> List[Dict[str, Any]]:
        """List all transactions for a specific user."""
        response = self.transactions_table.query(
            IndexName='user_id-index',
            KeyConditionExpression=Key('user_id').eq(user_id)
        )
        items = response.get('Items', [])
        return decimal_to_float(items)
    
    def list_transactions_by_application(self, application_id: str) -> List[Dict[str, Any]]:
        """List all transactions for a specific application."""
        response = self.transactions_table.query(
            IndexName='application_id-index',
            KeyConditionExpression=Key('application_id').eq(application_id)
        )
        items = response.get('Items', [])
        return decimal_to_float(items)
    
    def create_transaction(self, transaction_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new transaction."""
        item = {
            'id': transaction_data['id'],
            'application_id': transaction_data['application_id'],
            'user_id': transaction_data['user_id'],
            'type': transaction_data.get('type', 'purchase'),  # purchase, refund, cancellation
            'product_id': transaction_data.get('product_id'),
            'membership_id': transaction_data.get('membership_id'),
            'price_id': transaction_data.get('price_id'),
            'price_type': transaction_data.get('price_type'),
            'original_amount': transaction_data['original_amount'],
            'discount_amount': transaction_data.get('discount_amount', 0),
            'amount_paid': transaction_data['amount_paid'],
            'currency': transaction_data.get('currency', 'USD'),
            'status': transaction_data.get('status', 'pending'),
            'stripe_payment_intent_id': transaction_data.get('stripe_payment_intent_id'),
            'created_at': transaction_data.get('created_at', datetime.utcnow().isoformat()),
            'updated_at': datetime.utcnow().isoformat()
        }
        
        item = clean_empty_values(item)
        self.transactions_table.put_item(Item=item)
        return item
    
    def update_transaction(self, transaction_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update transaction fields."""
        updates['updated_at'] = datetime.utcnow().isoformat()
        
        update_expression = "SET " + ", ".join([f"#{k} = :{k}" for k in updates.keys()])
        expression_attribute_names = {f"#{k}": k for k in updates.keys()}
        expression_attribute_values = {f":{k}": v for k, v in updates.items()}
        
        response = self.transactions_table.update_item(
            Key={'id': transaction_id},
            UpdateExpression=update_expression,
            ExpressionAttributeNames=expression_attribute_names,
            ExpressionAttributeValues=expression_attribute_values,
            ReturnValues='ALL_NEW'
        )
        
        return decimal_to_float(response.get('Attributes', {}))
    
    # ============================================================================
    # USER CONTENT PROGRESS
    # ============================================================================
    
    def get_user_progress(self, user_id: str, content_id: str) -> Optional[Dict[str, Any]]:
        """Get user's progress on a content item."""
        response = self.user_progress_table.get_item(
            Key={'user_id': user_id, 'content_id': content_id}
        )
        item = response.get('Item')
        return decimal_to_float(item) if item else None
    
    def list_user_progress(self, user_id: str) -> List[Dict[str, Any]]:
        """Get all progress entries for a user."""
        response = self.user_progress_table.query(
            KeyConditionExpression=Key('user_id').eq(user_id)
        )
        items = response.get('Items', [])
        return decimal_to_float(items)
    
    def update_user_progress(self, user_id: str, content_id: str,
                            progress_data: Dict[str, Any]) -> Dict[str, Any]:
        """Update or create user's progress on content."""
        item = {
            'user_id': user_id,
            'content_id': content_id,
            'progress_percent': progress_data.get('progress_percent', 0),
            'completed': progress_data.get('completed', False),
            'last_position': progress_data.get('last_position'),
            'updated_at': datetime.utcnow().isoformat()
        }
        
        item = clean_empty_values(item)
        self.user_progress_table.put_item(Item=item)
        return item
    
    # ============================================================================
    # UPLOADS
    # ============================================================================
    
    def get_upload(self, upload_id: str) -> Optional[Dict[str, Any]]:
        """Get upload by ID."""
        response = self.uploads_table.get_item(Key={'id': upload_id})
        item = response.get('Item')
        return decimal_to_float(item) if item else None
    
    def list_uploads(self, filters: Optional[Dict[str, Any]] = None,
                    limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        """List uploads with filters."""
        if filters and filters.get('application_id'):
            response = self.uploads_table.query(
                IndexName='application_id-index',
                KeyConditionExpression=Key('application_id').eq(filters['application_id']),
                Limit=limit
            )
        elif filters and filters.get('user_id'):
            response = self.uploads_table.query(
                IndexName='user_id-index',
                KeyConditionExpression=Key('user_id').eq(filters['user_id']),
                Limit=limit
            )
        else:
            response = self.uploads_table.scan(Limit=limit)
        
        items = response.get('Items', [])
        total = response.get('Count', 0)
        
        return decimal_to_float(items), total
    
    def create_upload(self, upload_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new upload record."""
        item = {
            'id': upload_data['id'],
            'application_id': upload_data['application_id'],
            'user_id': upload_data['user_id'],
            'bucket': upload_data['bucket'],
            's3_key': upload_data['s3_key'],
            'filename': upload_data['filename'],
            'content_type': upload_data.get('content_type'),
            'file_size': upload_data.get('file_size'),
            'upload_id': upload_data.get('upload_id'),
            'status': upload_data.get('status', 'pending'),
            'created_at': upload_data.get('created_at', datetime.utcnow().isoformat()),
            'updated_at': datetime.utcnow().isoformat()
        }
        
        item = clean_empty_values(item)
        self.uploads_table.put_item(Item=item)
        return item
    
    def update_upload(self, upload_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update upload fields."""
        updates['updated_at'] = datetime.utcnow().isoformat()
        
        update_expression = "SET " + ", ".join([f"#{k} = :{k}" for k in updates.keys()])
        expression_attribute_names = {f"#{k}": k for k in updates.keys()}
        expression_attribute_values = {f":{k}": v for k, v in updates.items()}
        
        response = self.uploads_table.update_item(
            Key={'id': upload_id},
            UpdateExpression=update_expression,
            ExpressionAttributeNames=expression_attribute_names,
            ExpressionAttributeValues=expression_attribute_values,
            ReturnValues='ALL_NEW'
        )
        
        return decimal_to_float(response.get('Attributes', {}))
    
    def delete_upload(self, upload_id: str) -> bool:
        """Delete an upload record."""
        self.uploads_table.delete_item(Key={'id': upload_id})
        return True

