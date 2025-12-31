#!/usr/bin/env python3
"""
Migrate data from RDS PostgreSQL to DynamoDB.

This script reads all data from the existing RDS database and transforms it
according to the optimized DynamoDB schema with embedded relations.
"""

import os
import sys
import json
import logging
from datetime import datetime
from typing import Dict, List, Any
from decimal import Decimal

# Add the shared_code to the path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../lambdas/shared_code'))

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

def get_db_credentials() -> Dict[str, Any]:
    """Get database credentials from Secrets Manager."""
    if not DB_SECRET_ARN:
        raise ValueError("DB_SECRET_ARN environment variable not set")
    
    response = secretsmanager.get_secret_value(SecretId=DB_SECRET_ARN)
    return json.loads(response['SecretString'])


def get_rds_connection():
    """Get a connection to the RDS database."""
    creds = get_db_credentials()
    return psycopg2.connect(
        host=creds.get('host'),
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
    if isinstance(obj, dict):
        return {k: convert_to_dynamodb_format(v) for k, v in obj.items() if v is not None}
    elif isinstance(obj, list):
        return [convert_to_dynamodb_format(item) for item in obj]
    elif isinstance(obj, datetime):
        return obj.isoformat()
    elif isinstance(obj, (int, float)):
        return Decimal(str(obj))
    elif obj is None:
        return None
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
    
    # Get all users
    users = query_rds(conn, "SELECT * FROM users")
    logger.info(f"Found {len(users)} users")
    
    migrated_users = []
    
    for user in users:
        user_id = str(user['id'])
        
        # Get contributor role (admin/editor)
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
            SELECT 
                um.*,
                m.application_id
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
                # Use expires_at from user_membership, or 'lifetime' if null
                expiry = um['expires_at'].isoformat() if um['expires_at'] else 'lifetime'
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
        
        # Build DynamoDB user item
        migrated_user = {
            'id': user_id,
            'email': user['email'],
            'name': user.get('name'),
            'avatar_url': user.get('avatar_url'),
            'contributor': contributor,
            'applications': applications,
            'memberships': memberships,
            'created_at': user['created_at'].isoformat() if user.get('created_at') else None,
            'updated_at': user['updated_at'].isoformat() if user.get('updated_at') else None
        }
        
        migrated_users.append(migrated_user)
    
    batch_write_items(f"{TABLE_PREFIX}users", migrated_users)
    logger.info(f"✓ Migrated {len(migrated_users)} users")


def migrate_applications(conn):
    """Migrate applications with embedded contributors."""
    logger.info("=== Migrating APPLICATIONS ===")
    
    applications = query_rds(conn, "SELECT * FROM applications")
    logger.info(f"Found {len(applications)} applications")
    
    migrated_apps = []
    
    for app in applications:
        app_id = str(app['id'])
        
        # Get contributors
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
        
        migrated_app = {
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
        }
        
        migrated_apps.append(migrated_app)
    
    batch_write_items(f"{TABLE_PREFIX}applications", migrated_apps)
    logger.info(f"✓ Migrated {len(migrated_apps)} applications")


def migrate_products(conn):
    """Migrate products with embedded prices and contents."""
    logger.info("=== Migrating PRODUCTS ===")
    
    products = query_rds(conn, "SELECT * FROM products")
    logger.info(f"Found {len(products)} products")
    
    migrated_products = []
    
    for product in products:
        product_id = str(product['id'])
        
        # Get prices
        prices = query_rds(conn, """
            SELECT * FROM product_prices
            WHERE product_id = %s
            ORDER BY created_at
        """, (product_id,))
        
        embedded_prices = []
        for price in prices:
            embedded_prices.append({
                'id': str(price['id']),
                'type': price['type'],
                'amount': float(price['amount']) if price.get('amount') else 0,
                'currency': price.get('currency', 'USD'),
                'interval': price.get('interval'),
                'interval_count': price.get('interval_count'),
                'trial_days': price.get('trial_days'),
                'stripe_price_id': price.get('stripe_price_id'),
                'status': price.get('status', 'active'),
                'created_at': price['created_at'].isoformat() if price.get('created_at') else None
            })
        
        # Get contents
        contents = query_rds(conn, """
            SELECT content_id, order_index
            FROM product_contents
            WHERE product_id = %s
            ORDER BY order_index
        """, (product_id,))
        
        embedded_contents = []
        for content in contents:
            embedded_contents.append({
                'content_id': str(content['content_id']),
                'order_index': content['order_index']
            })
        
        migrated_product = {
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
        }
        
        migrated_products.append(migrated_product)
    
    batch_write_items(f"{TABLE_PREFIX}products", migrated_products)
    logger.info(f"✓ Migrated {len(migrated_products)} products")


def migrate_contents(conn):
    """Migrate contents."""
    logger.info("=== Migrating CONTENTS ===")
    
    contents = query_rds(conn, "SELECT * FROM contents")
    logger.info(f"Found {len(contents)} contents")
    
    migrated_contents = []
    
    for content in contents:
        migrated_content = {
            'id': str(content['id']),
            'application_id': str(content['application_id']),
            'type': content['type'],
            'title': content['title'],
            'description': content.get('description'),
            'thumbnail_url': content.get('thumbnail_url'),
            'status': content.get('status', 'draft'),
            'metadata': content.get('metadata', {}),
            'created_at': content['created_at'].isoformat() if content.get('created_at') else None,
            'updated_at': content['updated_at'].isoformat() if content.get('updated_at') else None
        }
        
        migrated_contents.append(migrated_content)
    
    batch_write_items(f"{TABLE_PREFIX}contents", migrated_contents)
    logger.info(f"✓ Migrated {len(migrated_contents)} contents")


def migrate_courses(conn):
    """Migrate courses with embedded curriculum."""
    logger.info("=== Migrating COURSES ===")
    
    courses = query_rds(conn, "SELECT * FROM courses")
    logger.info(f"Found {len(courses)} courses")
    
    migrated_courses = []
    
    for course in courses:
        course_id = str(course['id'])
        
        # Get curriculum
        curriculum = query_rds(conn, """
            SELECT content_id, order_index, section
            FROM course_curriculum
            WHERE course_id = %s
            ORDER BY order_index
        """, (course_id,))
        
        embedded_curriculum = []
        for item in curriculum:
            embedded_curriculum.append({
                'content_id': str(item['content_id']),
                'order_index': item['order_index'],
                'section': item.get('section')
            })
        
        migrated_course = {
            'id': course_id,
            'application_id': str(course['application_id']),
            'content_id': str(course['content_id']),
            'duration_minutes': course.get('duration_minutes', 0),
            'difficulty': course.get('difficulty'),
            'curriculum': embedded_curriculum,
            'created_at': course['created_at'].isoformat() if course.get('created_at') else None,
            'updated_at': course['updated_at'].isoformat() if course.get('updated_at') else None
        }
        
        migrated_courses.append(migrated_course)
    
    batch_write_items(f"{TABLE_PREFIX}courses", migrated_courses)
    logger.info(f"✓ Migrated {len(migrated_courses)} courses")


def migrate_memberships(conn):
    """Migrate memberships with embedded prices and products."""
    logger.info("=== Migrating MEMBERSHIPS ===")
    
    memberships = query_rds(conn, "SELECT * FROM memberships")
    logger.info(f"Found {len(memberships)} memberships")
    
    migrated_memberships = []
    
    for membership in memberships:
        membership_id = str(membership['id'])
        
        # Get prices
        prices = query_rds(conn, """
            SELECT * FROM membership_prices
            WHERE membership_id = %s
            ORDER BY created_at
        """, (membership_id,))
        
        embedded_prices = []
        for price in prices:
            embedded_prices.append({
                'id': str(price['id']),
                'type': price['type'],
                'amount': float(price['amount']) if price.get('amount') else 0,
                'currency': price.get('currency', 'USD'),
                'interval': price.get('interval'),
                'interval_count': price.get('interval_count'),
                'trial_days': price.get('trial_days'),
                'stripe_price_id': price.get('stripe_price_id'),
                'status': price.get('status', 'active'),
                'created_at': price['created_at'].isoformat() if price.get('created_at') else None
            })
        
        # Get products
        products = query_rds(conn, """
            SELECT product_id, order_index
            FROM membership_products
            WHERE membership_id = %s
            ORDER BY order_index
        """, (membership_id,))
        
        embedded_products = []
        for product in products:
            embedded_products.append({
                'product_id': str(product['product_id']),
                'order_index': product['order_index']
            })
        
        migrated_membership = {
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
        }
        
        migrated_memberships.append(migrated_membership)
    
    batch_write_items(f"{TABLE_PREFIX}memberships", migrated_memberships)
    logger.info(f"✓ Migrated {len(migrated_memberships)} memberships")


def migrate_coupons(conn):
    """Migrate coupons with embedded membership_ids."""
    logger.info("=== Migrating COUPONS ===")
    
    coupons = query_rds(conn, "SELECT * FROM coupons")
    logger.info(f"Found {len(coupons)} coupons")
    
    migrated_coupons = []
    
    for coupon in coupons:
        coupon_id = str(coupon['id'])
        
        # Get applicable membership IDs
        memberships = query_rds(conn, """
            SELECT membership_id FROM coupon_memberships
            WHERE coupon_id = %s
        """, (coupon_id,))
        
        membership_ids = [str(m['membership_id']) for m in memberships]
        
        migrated_coupon = {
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
        }
        
        migrated_coupons.append(migrated_coupon)
    
    batch_write_items(f"{TABLE_PREFIX}coupons", migrated_coupons)
    logger.info(f"✓ Migrated {len(migrated_coupons)} coupons")


def migrate_transactions(conn):
    """Migrate purchases to transactions with type field."""
    logger.info("=== Migrating TRANSACTIONS (formerly purchases) ===")
    
    purchases = query_rds(conn, "SELECT * FROM purchases")
    logger.info(f"Found {len(purchases)} purchases")
    
    migrated_transactions = []
    
    for purchase in purchases:
        migrated_transaction = {
            'id': str(purchase['id']),
            'application_id': str(purchase['application_id']),
            'user_id': purchase['user_id'],
            'type': 'purchase',  # Default type, can be 'refund' or 'cancellation' later
            'product_id': str(purchase['product_id']) if purchase.get('product_id') else None,
            'membership_id': str(purchase['membership_id']) if purchase.get('membership_id') else None,
            'price_id': str(purchase['price_id']) if purchase.get('price_id') else None,
            'price_type': purchase.get('price_type'),
            'original_amount': float(purchase['original_amount']) if purchase.get('original_amount') else 0,
            'discount_amount': float(purchase['discount_amount']) if purchase.get('discount_amount') else 0,
            'amount_paid': float(purchase['amount_paid']) if purchase.get('amount_paid') else 0,
            'currency': purchase.get('currency', 'USD'),
            'status': purchase.get('status', 'pending'),
            'stripe_payment_intent_id': purchase.get('stripe_payment_intent_id'),
            'created_at': purchase['created_at'].isoformat() if purchase.get('created_at') else None,
            'updated_at': purchase['updated_at'].isoformat() if purchase.get('updated_at') else None
        }
        
        migrated_transactions.append(migrated_transaction)
    
    batch_write_items(f"{TABLE_PREFIX}transactions", migrated_transactions)
    logger.info(f"✓ Migrated {len(migrated_transactions)} transactions")


def migrate_user_progress(conn):
    """Migrate user content progress."""
    logger.info("=== Migrating USER CONTENT PROGRESS ===")
    
    progress_items = query_rds(conn, "SELECT * FROM user_content_progress")
    logger.info(f"Found {len(progress_items)} progress items")
    
    migrated_progress = []
    
    for progress in progress_items:
        migrated_progress.append({
            'user_id': progress['user_id'],
            'content_id': str(progress['content_id']),
            'progress_percent': progress.get('progress_percent', 0),
            'completed': progress.get('completed', False),
            'last_position': progress.get('last_position'),
            'updated_at': progress['updated_at'].isoformat() if progress.get('updated_at') else None
        })
    
    batch_write_items(f"{TABLE_PREFIX}user-content-progress", migrated_progress)
    logger.info(f"✓ Migrated {len(migrated_progress)} progress items")


def migrate_uploads(conn):
    """Migrate uploads."""
    logger.info("=== Migrating UPLOADS ===")
    
    uploads = query_rds(conn, "SELECT * FROM uploads")
    logger.info(f"Found {len(uploads)} uploads")
    
    migrated_uploads = []
    
    for upload in uploads:
        migrated_upload = {
            'id': str(upload['id']),
            'application_id': str(upload['application_id']),
            'user_id': upload['user_id'],
            'bucket': upload['bucket'],
            's3_key': upload['s3_key'],
            'filename': upload['filename'],
            'content_type': upload.get('content_type'),
            'file_size': upload.get('file_size'),
            'upload_id': upload.get('upload_id'),
            'status': upload.get('status', 'pending'),
            'created_at': upload['created_at'].isoformat() if upload.get('created_at') else None,
            'updated_at': upload['updated_at'].isoformat() if upload.get('updated_at') else None
        }
        
        migrated_uploads.append(migrated_upload)
    
    batch_write_items(f"{TABLE_PREFIX}uploads", migrated_uploads)
    logger.info(f"✓ Migrated {len(migrated_uploads)} uploads")


def main():
    """Main migration function."""
    logger.info("==============================================")
    logger.info("Starting RDS to DynamoDB migration")
    logger.info(f"DynamoDB table prefix: {TABLE_PREFIX}")
    logger.info("==============================================\n")
    
    try:
        # Connect to RDS
        logger.info("Connecting to RDS...")
        conn = get_rds_connection()
        logger.info("✓ Connected to RDS\n")
        
        # Run migrations in order
        migrate_users(conn)
        migrate_applications(conn)
        migrate_products(conn)
        migrate_contents(conn)
        migrate_courses(conn)
        migrate_memberships(conn)
        migrate_coupons(conn)
        migrate_transactions(conn)
        migrate_user_progress(conn)
        migrate_uploads(conn)
        
        logger.info("\n==============================================")
        logger.info("✓ Migration completed successfully!")
        logger.info("==============================================")
        
    except Exception as e:
        logger.error(f"\n✗ Migration failed: {e}", exc_info=True)
        sys.exit(1)
    finally:
        if conn:
            conn.close()
            logger.info("RDS connection closed")


if __name__ == "__main__":
    main()

