"""
One-time Lambda to migrate data from RDS to DynamoDB.

This Lambda should be invoked manually once to perform the migration.
"""

import os
import json
import logging
from datetime import datetime
from typing import Dict, List, Any
from decimal import Decimal

import boto3
import psycopg2
from psycopg2.extras import RealDictCursor

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Initialize AWS clients
dynamodb = boto3.resource('dynamodb', region_name=os.environ.get('AWS_REGION', 'us-east-1'))
secretsmanager = boto3.client('secretsmanager', region_name=os.environ.get('AWS_REGION', 'us-east-1'))

# Configuration
TABLE_PREFIX = os.environ.get('DYNAMODB_TABLE_PREFIX', 'contentpub-dev-')
DB_SECRET_ARN = os.environ.get('DB_SECRET_ARN')


def handler(event, context):
    """Lambda handler for migration."""
    try:
        logger.info("=== Starting DynamoDB Migration ===")
        
        # Get RDS connection
        conn = get_rds_connection()
        
        # Run migrations
        stats = {
            'users': migrate_users(conn),
            'applications': migrate_applications(conn),
            'products': migrate_products(conn),
            'contents': migrate_contents(conn),
            'courses': migrate_courses(conn),
            'memberships': migrate_memberships(conn),
            'coupons': migrate_coupons(conn),
            'transactions': migrate_transactions(conn),
            'user_progress': migrate_user_progress(conn),
            'uploads': migrate_uploads(conn)
        }
        
        conn.close()
        
        logger.info("=== Migration Complete ===")
        logger.info(f"Stats: {json.dumps(stats)}")
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Migration completed successfully',
                'stats': stats
            })
        }
        
    except Exception as e:
        logger.error(f"Migration failed: {e}", exc_info=True)
        return {
            'statusCode': 500,
            'body': json.dumps({
                'error': str(e)
            })
        }


def get_rds_connection():
    """Get a connection to the RDS database - DIRECT connection, bypassing proxy."""
    response = secretsmanager.get_secret_value(SecretId=DB_SECRET_ARN)
    creds = json.loads(response['SecretString'])
    
    # Use direct Aurora endpoint, NOT the proxy
    host = creds.get('host')
    
    logger.info(f"Connecting DIRECTLY to Aurora: {host}")
    
    return psycopg2.connect(
        host=host,
        port=creds.get('port', 5432),
        database=creds.get('dbname'),
        user=creds.get('username'),
        password=creds.get('password'),
        connect_timeout=30
    )


def query_rds(conn, query: str, params=None) -> List[Dict[str, Any]]:
    """Execute a query on RDS and return results as list of dicts."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(query, params)
        results = cur.fetchall()
        return [dict(row) for row in results]


def convert_to_dynamodb_format(obj):
    """Convert Python objects to DynamoDB-compatible format."""
    if obj is None or obj == '':
        return None
    elif isinstance(obj, dict):
        return {k: convert_to_dynamodb_format(v) for k, v in obj.items() if v is not None and v != ''}
    elif isinstance(obj, list):
        return [convert_to_dynamodb_format(item) for item in obj if item is not None and item != '']
    elif isinstance(obj, datetime):
        return obj.isoformat()
    elif isinstance(obj, bool):
        return obj
    elif isinstance(obj, (int, float)):
        try:
            return Decimal(str(obj))
        except (ValueError, decimal.InvalidOperation):
            return obj
    elif isinstance(obj, str):
        return obj
    return obj


def batch_write_items(table_name: str, items: List[Dict[str, Any]]):
    """Write items to DynamoDB in batches of 25."""
    if not items:
        return
    
    table = dynamodb.Table(table_name)
    batch_size = 25
    
    for i in range(0, len(items), batch_size):
        batch = items[i:i + batch_size]
        with table.batch_writer() as writer:
            for item in batch:
                cleaned_item = convert_to_dynamodb_format(item)
                writer.put_item(Item=cleaned_item)
        
        logger.info(f"Wrote batch {i//batch_size + 1} ({len(batch)} items) to {table_name}")


def migrate_users(conn):
    """Migrate users with embedded applications, memberships, and contributor role."""
    logger.info("=== Migrating USERS ===")
    
    users = query_rds(conn, "SELECT * FROM users")
    logger.info(f"Found {len(users)} users")
    
    migrated_users = []
    
    for user in users:
        user_id = str(user['id'])
        
        # Get contributor role
        admin_result = query_rds(conn, "SELECT role FROM admins WHERE user_id = %s", (user_id,))
        contributor = admin_result[0]['role'] if admin_result else None
        
        # Get user applications
        user_apps = query_rds(conn, """
            SELECT application_id, role, created_at as joined_at
            FROM user_applications
            WHERE user_id = %s
        """, (user_id,))
        
        applications = {}
        for ua in user_apps:
            applications[str(ua['application_id'])] = {
                'role': ua['role'],
                'joined_at': ua['joined_at'].isoformat() if ua['joined_at'] else None
            }
        
        # Get user memberships with content access
        user_memberships = query_rds(conn, """
            SELECT um.*, m.application_id
            FROM user_memberships um
            JOIN memberships m ON m.id = um.membership_id
            WHERE um.user_id = %s
            ORDER BY um.created_at
        """, (user_id,))
        
        memberships = []
        for um in user_memberships:
            membership_id = str(um['membership_id'])
            
            # Get all content IDs for this membership
            content_ids = query_rds(conn, """
                SELECT DISTINCT pc.content_id
                FROM membership_products mp
                JOIN product_contents pc ON pc.product_id = mp.product_id
                WHERE mp.membership_id = %s
            """, (membership_id,))
            
            # Build content_access map
            content_access = {}
            for content_row in content_ids:
                content_id = str(content_row['content_id'])
                expiry = um['expires_at'].isoformat() if um.get('expires_at') else 'lifetime'
                content_access[content_id] = expiry
            
            memberships.append({
                'id': str(um['id']),
                'membership_id': membership_id,
                'application_id': str(um['application_id']),
                'price_id': str(um['price_id']) if um.get('price_id') else None,
                'status': um['status'],
                'starts_at': um['starts_at'].isoformat() if um.get('starts_at') else None,
                'expires_at': um['expires_at'].isoformat() if um.get('expires_at') else 'lifetime',
                'stripe_subscription_id': um.get('stripe_subscription_id'),
                'cancel_at_period_end': um.get('cancel_at_period_end', False),
                'trial_ends_at': um['trial_ends_at'].isoformat() if um.get('trial_ends_at') else None,
                'trial_used': um.get('trial_used', False),
                'created_at': um['created_at'].isoformat() if um.get('created_at') else None,
                'content_access': content_access
            })
        
        migrated_users.append({
            'id': user_id,
            'email': user['email'],
            'name': user.get('name'),
            'avatar_url': user.get('avatar_url'),
            'contributor': contributor,
            'applications': applications,
            'memberships': memberships,
            'created_at': user['created_at'].isoformat() if user.get('created_at') else None,
            'updated_at': user['updated_at'].isoformat() if user.get('updated_at') else None
        })
    
    batch_write_items(f"{TABLE_PREFIX}users", migrated_users)
    logger.info(f"✓ Migrated {len(migrated_users)} users")
    return len(migrated_users)


def migrate_applications(conn):
    """Migrate applications with embedded contributors."""
    logger.info("=== Migrating APPLICATIONS ===")
    
    applications = query_rds(conn, "SELECT * FROM applications")
    logger.info(f"Found {len(applications)} applications")
    
    migrated_apps = []
    
    for app in applications:
        app_id = str(app['id'])
        
        contributors_list = query_rds(conn, """
            SELECT user_id, role, created_at as joined_at
            FROM user_applications
            WHERE application_id = %s
        """, (app_id,))
        
        contributors = {}
        for c in contributors_list:
            contributors[str(c['user_id'])] = {
                'role': c['role'],
                'joined_at': c['joined_at'].isoformat() if c['joined_at'] else None
            }
        
        migrated_apps.append({
            'id': app_id,
            'name': app['name'],
            'slug': app['slug'],
            'description': app.get('description'),
            'logo_url': app.get('logo_url'),
            'domain': app.get('domain'),
            'settings': app.get('settings', {}),
            'status': app.get('status', 'active'),
            'contributors': contributors,
            'created_at': app['created_at'].isoformat() if app.get('created_at') else None,
            'updated_at': app['updated_at'].isoformat() if app.get('updated_at') else None
        })
    
    batch_write_items(f"{TABLE_PREFIX}applications", migrated_apps)
    logger.info(f"✓ Migrated {len(migrated_apps)} applications")
    return len(migrated_apps)


def migrate_products(conn):
    """Migrate products with embedded prices and contents."""
    logger.info("=== Migrating PRODUCTS ===")
    
    products = query_rds(conn, "SELECT * FROM products")
    logger.info(f"Found {len(products)} products")
    
    migrated_products = []
    
    for product in products:
        product_id = str(product['id'])
        
        # Get prices
        prices = query_rds(conn, "SELECT * FROM product_prices WHERE product_id = %s ORDER BY created_at", (product_id,))
        embedded_prices = [
            {
                'id': str(p['id']),
                'name': p.get('name'),
                'amount': float(p['amount']) if p.get('amount') else 0,
                'currency': p.get('currency', 'USD'),
                'billing_period': p.get('billing_period'),
                'is_default': p.get('is_default', False),
                'created_at': p['created_at'].isoformat() if p.get('created_at') else None
            }
            for p in prices
        ]
        
        # Get contents
        contents = query_rds(conn, "SELECT content_id, order_index FROM product_contents WHERE product_id = %s ORDER BY order_index", (product_id,))
        embedded_contents = [{'content_id': str(c['content_id']), 'order_index': c['order_index']} for c in contents]
        
        migrated_products.append({
            'id': product_id,
            'application_id': str(product['application_id']),
            'name': product['name'],
            'slug': product['slug'],
            'description': product.get('description'),
            'thumbnail_url': product.get('thumbnail_url'),
            'status': product.get('status', 'draft'),
            'prices': embedded_prices,
            'contents': embedded_contents,
            'created_at': product['created_at'].isoformat() if product.get('created_at') else None,
            'updated_at': product['updated_at'].isoformat() if product.get('updated_at') else None
        })
    
    batch_write_items(f"{TABLE_PREFIX}products", migrated_products)
    logger.info(f"✓ Migrated {len(migrated_products)} products")
    return len(migrated_products)


def migrate_contents(conn):
    """Migrate contents."""
    logger.info("=== Migrating CONTENTS ===")
    
    contents = query_rds(conn, "SELECT * FROM contents")
    logger.info(f"Found {len(contents)} contents")
    
    migrated_contents = [
        {
            'id': str(c['id']),
            'application_id': str(c['application_id']),
            'type': c['type'],
            'title': c['title'],
            'description': c.get('description'),
            'thumbnail_url': c.get('thumbnail_url'),
            'status': c.get('status', 'draft'),
            'metadata': c.get('metadata', {}),
            'created_at': c['created_at'].isoformat() if c.get('created_at') else None,
            'updated_at': c['updated_at'].isoformat() if c.get('updated_at') else None
        }
        for c in contents
    ]
    
    batch_write_items(f"{TABLE_PREFIX}contents", migrated_contents)
    logger.info(f"✓ Migrated {len(migrated_contents)} contents")
    return len(migrated_contents)


def migrate_courses(conn):
    """Migrate courses with embedded curriculum."""
    logger.info("=== Migrating COURSES ===")
    
    courses = query_rds(conn, "SELECT * FROM courses")
    logger.info(f"Found {len(courses)} courses")
    
    migrated_courses = []
    
    for course in courses:
        course_id = str(course['id'])
        
        curriculum = query_rds(conn, "SELECT content_id, order_index, section FROM course_curriculum WHERE course_id = %s ORDER BY order_index", (course_id,))
        embedded_curriculum = [
            {'content_id': str(item['content_id']), 'order_index': item['order_index'], 'section': item.get('section')}
            for item in curriculum
        ]
        
        migrated_courses.append({
            'id': course_id,
            'application_id': str(course['application_id']),
            'content_id': str(course['content_id']),
            'duration_minutes': course.get('duration_minutes', 0),
            'difficulty': course.get('difficulty'),
            'curriculum': embedded_curriculum,
            'created_at': course['created_at'].isoformat() if course.get('created_at') else None,
            'updated_at': course['updated_at'].isoformat() if course.get('updated_at') else None
        })
    
    batch_write_items(f"{TABLE_PREFIX}courses", migrated_courses)
    logger.info(f"✓ Migrated {len(migrated_courses)} courses")
    return len(migrated_courses)


def migrate_memberships(conn):
    """Migrate memberships with embedded prices and products."""
    logger.info("=== Migrating MEMBERSHIPS ===")
    
    memberships = query_rds(conn, "SELECT * FROM memberships")
    logger.info(f"Found {len(memberships)} memberships")
    
    migrated_memberships = []
    
    for membership in memberships:
        membership_id = str(membership['id'])
        
        prices = query_rds(conn, "SELECT * FROM membership_prices WHERE membership_id = %s ORDER BY created_at", (membership_id,))
        embedded_prices = [
            {
                'id': str(p['id']),
                'name': p.get('name'),
                'amount': float(p['amount']) if p.get('amount') else 0,
                'currency': p.get('currency', 'USD'),
                'billing_period': p.get('billing_period'),
                'is_default': p.get('is_default', False),
                'created_at': p['created_at'].isoformat() if p.get('created_at') else None
            }
            for p in prices
        ]
        
        products = query_rds(conn, "SELECT product_id, order_index FROM membership_products WHERE membership_id = %s ORDER BY order_index", (membership_id,))
        embedded_products = [{'product_id': str(p['product_id']), 'order_index': p['order_index']} for p in products]
        
        migrated_memberships.append({
            'id': membership_id,
            'application_id': str(membership['application_id']),
            'name': membership['name'],
            'slug': membership['slug'],
            'description': membership.get('description'),
            'status': membership.get('status', 'draft'),
            'prices': embedded_prices,
            'products': embedded_products,
            'created_at': membership['created_at'].isoformat() if membership.get('created_at') else None,
            'updated_at': membership['updated_at'].isoformat() if membership.get('updated_at') else None
        })
    
    batch_write_items(f"{TABLE_PREFIX}memberships", migrated_memberships)
    logger.info(f"✓ Migrated {len(migrated_memberships)} memberships")
    return len(migrated_memberships)


def migrate_coupons(conn):
    """Migrate coupons with embedded membership_ids."""
    logger.info("=== Migrating COUPONS ===")
    
    coupons = query_rds(conn, "SELECT * FROM coupons")
    logger.info(f"Found {len(coupons)} coupons")
    
    migrated_coupons = []
    
    for coupon in coupons:
        coupon_id = str(coupon['id'])
        
        memberships = query_rds(conn, "SELECT membership_id FROM coupon_memberships WHERE coupon_id = %s", (coupon_id,))
        membership_ids = [str(m['membership_id']) for m in memberships]
        
        migrated_coupons.append({
            'id': coupon_id,
            'application_id': str(coupon['application_id']),
            'code': coupon['code'],
            'discount_type': coupon['discount_type'],
            'discount_value': float(coupon['discount_value']) if coupon.get('discount_value') else 0,
            'max_uses': coupon.get('max_uses'),
            'current_uses': coupon.get('current_uses', 0),
            'valid_from': coupon['valid_from'].isoformat() if coupon.get('valid_from') else None,
            'valid_until': coupon['valid_until'].isoformat() if coupon.get('valid_until') else None,
            'membership_ids': membership_ids,
            'created_at': coupon['created_at'].isoformat() if coupon.get('created_at') else None,
            'updated_at': coupon['updated_at'].isoformat() if coupon.get('updated_at') else None
        })
    
    batch_write_items(f"{TABLE_PREFIX}coupons", migrated_coupons)
    logger.info(f"✓ Migrated {len(migrated_coupons)} coupons")
    return len(migrated_coupons)


def migrate_transactions(conn):
    """Migrate purchases to transactions with type field."""
    logger.info("=== Migrating TRANSACTIONS (formerly purchases) ===")
    
    purchases = query_rds(conn, "SELECT * FROM purchases")
    logger.info(f"Found {len(purchases)} purchases")
    
    migrated_transactions = [
        {
            'id': str(p['id']),
            'application_id': str(p['application_id']),
            'user_id': p['user_id'],
            'type': 'purchase',
            'product_id': str(p['product_id']) if p.get('product_id') else None,
            'membership_id': str(p['membership_id']) if p.get('membership_id') else None,
            'price_id': str(p['price_id']) if p.get('price_id') else None,
            'price_type': p.get('price_type'),
            'original_amount': float(p['original_amount']) if p.get('original_amount') else 0,
            'discount_amount': float(p['discount_amount']) if p.get('discount_amount') else 0,
            'amount_paid': float(p['amount_paid']) if p.get('amount_paid') else 0,
            'currency': p.get('currency', 'USD'),
            'status': p.get('status', 'pending'),
            'stripe_payment_intent_id': p.get('stripe_payment_intent_id'),
            'created_at': p['created_at'].isoformat() if p.get('created_at') else None,
            'updated_at': p['updated_at'].isoformat() if p.get('updated_at') else None
        }
        for p in purchases
    ]
    
    batch_write_items(f"{TABLE_PREFIX}transactions", migrated_transactions)
    logger.info(f"✓ Migrated {len(migrated_transactions)} transactions")
    return len(migrated_transactions)


def migrate_user_progress(conn):
    """Migrate user content progress."""
    logger.info("=== Migrating USER CONTENT PROGRESS ===")
    
    progress_items = query_rds(conn, "SELECT * FROM user_content_progress")
    logger.info(f"Found {len(progress_items)} progress items")
    
    migrated_progress = [
        {
            'user_id': p['user_id'],
            'content_id': str(p['content_id']),
            'progress_percent': p.get('progress_percent', 0),
            'completed': p.get('completed', False),
            'last_position': p.get('last_position'),
            'updated_at': p['updated_at'].isoformat() if p.get('updated_at') else None
        }
        for p in progress_items
    ]
    
    batch_write_items(f"{TABLE_PREFIX}user-content-progress", migrated_progress)
    logger.info(f"✓ Migrated {len(migrated_progress)} progress items")
    return len(migrated_progress)


def migrate_uploads(conn):
    """Migrate uploads."""
    logger.info("=== Migrating UPLOADS ===")
    
    uploads = query_rds(conn, "SELECT * FROM uploads")
    logger.info(f"Found {len(uploads)} uploads")
    
    migrated_uploads = [
        {
            'id': str(u['id']),
            'application_id': str(u['application_id']),
            'user_id': u['user_id'],
            'bucket': u['bucket'],
            's3_key': u['s3_key'],
            'filename': u['filename'],
            'content_type': u.get('content_type'),
            'file_size': u.get('file_size'),
            'upload_id': u.get('upload_id'),
            'status': u.get('status', 'pending'),
            'created_at': u['created_at'].isoformat() if u.get('created_at') else None,
            'updated_at': u['updated_at'].isoformat() if u.get('updated_at') else None
        }
        for u in uploads
    ]
    
    batch_write_items(f"{TABLE_PREFIX}uploads", migrated_uploads)
    logger.info(f"✓ Migrated {len(migrated_uploads)} uploads")
    return len(migrated_uploads)

