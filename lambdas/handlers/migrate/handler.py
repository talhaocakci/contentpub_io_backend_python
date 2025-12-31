"""
Database Migration Lambda Handler
Run this Lambda once to initialize the database schema.
"""

import json
import logging
import os
import sys

from contentpub_shared.db import db_connection
from psycopg2.extras import RealDictCursor

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initial schema SQL
INITIAL_SCHEMA = """
-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- USERS & ADMINS
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    email VARCHAR(255) NOT NULL UNIQUE,
    name VARCHAR(255),
    avatar_url TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);

CREATE TABLE IF NOT EXISTS admins (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role VARCHAR(50) NOT NULL CHECK (role IN ('super_admin', 'content_admin', 'support')),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(user_id)
);

CREATE INDEX IF NOT EXISTS idx_admins_user_id ON admins(user_id);

-- APPLICATIONS (Multi-tenancy)
CREATE TABLE IF NOT EXISTS applications (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(255) NOT NULL UNIQUE,
    description TEXT,
    logo_url TEXT,
    domain VARCHAR(255),
    settings JSONB DEFAULT '{}',
    status VARCHAR(50) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive', 'suspended')),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_applications_slug ON applications(slug);
CREATE INDEX IF NOT EXISTS idx_applications_status ON applications(status);

-- USER APPLICATIONS (roles per application)
CREATE TABLE IF NOT EXISTS user_applications (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    application_id UUID NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    role VARCHAR(50) NOT NULL DEFAULT 'user' CHECK (role IN ('owner', 'admin', 'editor', 'viewer', 'user')),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(user_id, application_id)
);

CREATE INDEX IF NOT EXISTS idx_user_applications_user_id ON user_applications(user_id);
CREATE INDEX IF NOT EXISTS idx_user_applications_application_id ON user_applications(application_id);
CREATE INDEX IF NOT EXISTS idx_user_applications_role ON user_applications(role);

-- PRODUCTS & PRICING
CREATE TABLE IF NOT EXISTS products (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    application_id UUID REFERENCES applications(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(255) NOT NULL,
    description TEXT,
    thumbnail_url TEXT,
    status VARCHAR(50) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published', 'archived')),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(application_id, slug)
);

CREATE INDEX IF NOT EXISTS idx_products_slug ON products(slug);
CREATE INDEX IF NOT EXISTS idx_products_status ON products(status);
CREATE INDEX IF NOT EXISTS idx_products_application_id ON products(application_id);

CREATE TABLE IF NOT EXISTS product_prices (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL DEFAULT 'Default',
    amount DECIMAL(10, 2) NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'USD',
    billing_period VARCHAR(50) NOT NULL DEFAULT 'one_time' CHECK (billing_period IN ('one_time', 'monthly', 'annual', 'lifetime')),
    is_default BOOLEAN DEFAULT false,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_product_prices_product_id ON product_prices(product_id);

-- CONTENTS (Generic content with type)
CREATE TABLE IF NOT EXISTS contents (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    application_id UUID REFERENCES applications(id) ON DELETE CASCADE,
    type VARCHAR(50) NOT NULL CHECK (type IN ('course', 'file', 'url', 'text', 'video', 'audio')),
    title VARCHAR(255) NOT NULL,
    description TEXT,
    thumbnail_url TEXT,
    product_id UUID REFERENCES products(id) ON DELETE SET NULL,
    status VARCHAR(50) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published', 'archived')),
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_contents_type ON contents(type);
CREATE INDEX IF NOT EXISTS idx_contents_product_id ON contents(product_id);
CREATE INDEX IF NOT EXISTS idx_contents_application_id ON contents(application_id);
CREATE INDEX IF NOT EXISTS idx_contents_status ON contents(status);

-- PRODUCT CONTENTS (Many-to-Many relationship)
CREATE TABLE IF NOT EXISTS product_contents (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    content_id UUID NOT NULL REFERENCES contents(id) ON DELETE CASCADE,
    order_index INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(product_id, content_id)
);

CREATE INDEX IF NOT EXISTS idx_product_contents_product_id ON product_contents(product_id);
CREATE INDEX IF NOT EXISTS idx_product_contents_content_id ON product_contents(content_id);
CREATE INDEX IF NOT EXISTS idx_product_contents_order ON product_contents(product_id, order_index);

-- COURSES (extends contents)
CREATE TABLE IF NOT EXISTS courses (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    application_id UUID REFERENCES applications(id) ON DELETE CASCADE,
    content_id UUID NOT NULL UNIQUE REFERENCES contents(id) ON DELETE CASCADE,
    duration_minutes INTEGER DEFAULT 0,
    difficulty VARCHAR(50) DEFAULT 'beginner' CHECK (difficulty IN ('beginner', 'intermediate', 'advanced')),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_courses_content_id ON courses(content_id);
CREATE INDEX IF NOT EXISTS idx_courses_application_id ON courses(application_id);

-- COURSE CURRICULUM
CREATE TABLE IF NOT EXISTS course_curriculum (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    course_id UUID NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    content_id UUID NOT NULL REFERENCES contents(id) ON DELETE CASCADE,
    section_title VARCHAR(255),
    order_index INTEGER NOT NULL DEFAULT 0,
    is_preview BOOLEAN DEFAULT false,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(course_id, content_id)
);

CREATE INDEX IF NOT EXISTS idx_curriculum_course_id ON course_curriculum(course_id);
CREATE INDEX IF NOT EXISTS idx_curriculum_order ON course_curriculum(course_id, order_index);

-- MEMBERSHIPS
CREATE TABLE IF NOT EXISTS memberships (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    application_id UUID REFERENCES applications(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(255) NOT NULL,
    description TEXT,
    status VARCHAR(50) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published', 'archived')),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(application_id, slug)
);

CREATE INDEX IF NOT EXISTS idx_memberships_slug ON memberships(slug);
CREATE INDEX IF NOT EXISTS idx_memberships_status ON memberships(status);
CREATE INDEX IF NOT EXISTS idx_memberships_application_id ON memberships(application_id);

CREATE TABLE IF NOT EXISTS membership_prices (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    membership_id UUID NOT NULL REFERENCES memberships(id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL DEFAULT 'Default',
    amount DECIMAL(10, 2) NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'USD',
    billing_period VARCHAR(50) NOT NULL CHECK (billing_period IN ('monthly', 'annual', 'lifetime')),
    is_default BOOLEAN DEFAULT false,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_membership_prices_membership_id ON membership_prices(membership_id);

CREATE TABLE IF NOT EXISTS membership_products (
    membership_id UUID NOT NULL REFERENCES memberships(id) ON DELETE CASCADE,
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    order_index INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    PRIMARY KEY (membership_id, product_id)
);

CREATE INDEX IF NOT EXISTS idx_membership_products_order ON membership_products(membership_id, order_index);

-- COUPONS
CREATE TABLE IF NOT EXISTS coupons (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    application_id UUID REFERENCES applications(id) ON DELETE CASCADE,
    code VARCHAR(50) NOT NULL,
    discount_type VARCHAR(20) NOT NULL CHECK (discount_type IN ('percentage', 'fixed')),
    discount_value DECIMAL(10, 2) NOT NULL,
    max_uses INTEGER,
    current_uses INTEGER DEFAULT 0,
    valid_from TIMESTAMP WITH TIME ZONE,
    valid_until TIMESTAMP WITH TIME ZONE,
    applies_to VARCHAR(50) NOT NULL DEFAULT 'all' CHECK (applies_to IN ('product', 'membership', 'all')),
    product_id UUID REFERENCES products(id) ON DELETE CASCADE,
    membership_id UUID REFERENCES memberships(id) ON DELETE CASCADE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(application_id, code)
);

CREATE INDEX IF NOT EXISTS idx_coupons_code ON coupons(code);
CREATE INDEX IF NOT EXISTS idx_coupons_application_id ON coupons(application_id);

-- PURCHASES
CREATE TABLE IF NOT EXISTS purchases (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    application_id UUID REFERENCES applications(id) ON DELETE SET NULL,
    user_id VARCHAR(255) NOT NULL,
    product_id UUID REFERENCES products(id) ON DELETE SET NULL,
    membership_id UUID REFERENCES memberships(id) ON DELETE SET NULL,
    price_id UUID,
    price_type VARCHAR(50) CHECK (price_type IN ('product', 'membership')),
    coupon_id UUID REFERENCES coupons(id) ON DELETE SET NULL,
    original_amount DECIMAL(10, 2) NOT NULL,
    discount_amount DECIMAL(10, 2) DEFAULT 0,
    amount_paid DECIMAL(10, 2) NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'USD',
    billing_email VARCHAR(255),
    status VARCHAR(50) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'completed', 'failed', 'refunded')),
    payment_info JSONB DEFAULT '{}',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    CONSTRAINT purchase_type_check CHECK (
        (product_id IS NOT NULL AND membership_id IS NULL) OR
        (product_id IS NULL AND membership_id IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_purchases_user_id ON purchases(user_id);
CREATE INDEX IF NOT EXISTS idx_purchases_product_id ON purchases(product_id);
CREATE INDEX IF NOT EXISTS idx_purchases_membership_id ON purchases(membership_id);
CREATE INDEX IF NOT EXISTS idx_purchases_status ON purchases(status);
CREATE INDEX IF NOT EXISTS idx_purchases_application_id ON purchases(application_id);

-- USER MEMBERSHIPS
CREATE TABLE IF NOT EXISTS user_memberships (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id VARCHAR(255) NOT NULL,
    membership_id UUID NOT NULL REFERENCES memberships(id) ON DELETE CASCADE,
    price_id UUID REFERENCES membership_prices(id) ON DELETE SET NULL,
    status VARCHAR(50) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'cancelled', 'expired')),
    starts_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    expires_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_user_memberships_user_id ON user_memberships(user_id);
CREATE INDEX IF NOT EXISTS idx_user_memberships_membership_id ON user_memberships(membership_id);
CREATE INDEX IF NOT EXISTS idx_user_memberships_status ON user_memberships(status);

-- USER CONTENT PROGRESS
CREATE TABLE IF NOT EXISTS user_content_progress (
    user_id VARCHAR(255) NOT NULL,
    content_id UUID NOT NULL REFERENCES contents(id) ON DELETE CASCADE,
    progress_percent INTEGER DEFAULT 0 CHECK (progress_percent >= 0 AND progress_percent <= 100),
    completed BOOLEAN DEFAULT false,
    last_position VARCHAR(50),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    PRIMARY KEY (user_id, content_id)
);

CREATE INDEX IF NOT EXISTS idx_user_progress_user_id ON user_content_progress(user_id);

-- UPLOADS (for tracking S3 multipart uploads)
CREATE TABLE IF NOT EXISTS uploads (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    application_id UUID REFERENCES applications(id) ON DELETE CASCADE,
    user_id VARCHAR(255) NOT NULL,
    bucket VARCHAR(20) NOT NULL CHECK (bucket IN ('public', 'private')),
    s3_key VARCHAR(500) NOT NULL,
    filename VARCHAR(255) NOT NULL,
    content_type VARCHAR(100),
    file_size BIGINT,
    upload_id VARCHAR(255),
    status VARCHAR(50) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'uploading', 'completed', 'failed', 'aborted')),
    entity_type VARCHAR(50),
    entity_id UUID,
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    completed_at TIMESTAMP WITH TIME ZONE,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_uploads_application_id ON uploads(application_id);
CREATE INDEX IF NOT EXISTS idx_uploads_user_id ON uploads(user_id);
CREATE INDEX IF NOT EXISTS idx_uploads_status ON uploads(status);
CREATE INDEX IF NOT EXISTS idx_uploads_entity ON uploads(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_uploads_upload_id ON uploads(upload_id);

CREATE TRIGGER update_uploads_updated_at BEFORE UPDATE ON uploads
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
"""


def handler(event, context):
    """
    Run database migrations or admin operations.
    
    Actions:
    - Default (no action): Run schema migration
    - add_admin: Add a user as global admin
      Params: email (required), name (optional), role (optional, default: super_admin)
    - create_application: Create a new application
      Params: name (required), slug (required), description (optional)
    - add_app_admin: Add a user as application admin
      Params: email (required), application_id (required), role (optional, default: admin)
    """
    logger.info(f"Event: {json.dumps(event)}")
    
    action = event.get("action", "migrate")
    
    try:
        if action == "add_admin":
            return add_admin(event)
        elif action == "create_application":
            return create_application(event)
        elif action == "add_app_admin":
            return add_app_admin(event)
        elif action == "add_application_columns":
            return add_application_columns()
        elif action == "add_order_columns":
            return add_order_columns()
        elif action == "add_status_columns":
            return add_status_columns()
        elif action == "fix_memberships_status_constraint":
            return fix_memberships_status_constraint()
        elif action == "add_coupon_columns":
            return add_coupon_columns()
        elif action == "fix_coupons_status":
            return fix_coupons_status()
        elif action == "create_uploads_table":
            return create_uploads_table()
        elif action == "fix_user_id":
            return fix_user_id(event)
        elif action == "add_purchases_expires_at":
            return add_purchases_expires_at()
        elif action == "query":
            return run_query(event)
        elif action == "create_purchase":
            return create_purchase(event)
        elif action == "sync_membership_prices":
            return sync_membership_prices(event)
        else:
            return run_migration()
    
    except Exception as e:
        logger.error(f"Operation failed: {e}")
        return {
            "statusCode": 500,
            "body": json.dumps({
                "success": False,
                "error": str(e)
            })
        }


def run_migration():
    """Run the database schema migration."""
    logger.info("Starting database migration...")
    
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(INITIAL_SCHEMA)
            logger.info("Schema created successfully")
            
            cur.execute("""
                SELECT table_name 
                FROM information_schema.tables 
                WHERE table_schema = 'public' 
                ORDER BY table_name
            """)
            tables = [row[0] for row in cur.fetchall()]
            logger.info(f"Tables: {tables}")
    
    return {
        "statusCode": 200,
        "body": json.dumps({
            "success": True,
            "message": "Migration completed successfully",
            "tables": tables
        })
    }


def add_admin(event):
    """Add a user as global admin."""
    email = event.get("email")
    name = event.get("name", "Admin User")
    role = event.get("role", "super_admin")
    
    if not email:
        return {
            "statusCode": 400,
            "body": json.dumps({
                "success": False,
                "error": "email is required"
            })
        }
    
    if role not in ["super_admin", "content_admin", "support"]:
        return {
            "statusCode": 400,
            "body": json.dumps({
                "success": False,
                "error": "role must be one of: super_admin, content_admin, support"
            })
        }
    
    logger.info(f"Adding admin: {email} with role {role}")
    
    with db_connection() as conn:
        with conn.cursor() as cur:
            # Create user if not exists
            cur.execute("""
                INSERT INTO users (email, name) 
                VALUES (%s, %s)
                ON CONFLICT (email) DO UPDATE SET name = EXCLUDED.name
                RETURNING id
            """, (email, name))
            user_row = cur.fetchone()
            user_id = user_row[0]
            
            # Add to admins
            cur.execute("""
                INSERT INTO admins (user_id, role)
                VALUES (%s, %s)
                ON CONFLICT (user_id) DO UPDATE SET role = EXCLUDED.role
                RETURNING id, role
            """, (user_id, role))
            admin_row = cur.fetchone()
            
            logger.info(f"Admin created: user_id={user_id}, admin_id={admin_row[0]}")
    
    return {
        "statusCode": 200,
        "body": json.dumps({
            "success": True,
            "message": f"Admin {email} added with role {role}",
            "user_id": str(user_id)
        })
    }


def create_application(event):
    """Create a new application."""
    name = event.get("name")
    slug = event.get("slug")
    description = event.get("description", "")
    
    if not name or not slug:
        return {
            "statusCode": 400,
            "body": json.dumps({
                "success": False,
                "error": "name and slug are required"
            })
        }
    
    logger.info(f"Creating application: {name} ({slug})")
    
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO applications (name, slug, description)
                VALUES (%s, %s, %s)
                ON CONFLICT (slug) DO NOTHING
                RETURNING id, name, slug, status, created_at
            """, (name, slug, description))
            
            row = cur.fetchone()
            if row:
                app_id, app_name, app_slug, status, created_at = row
                logger.info(f"Application created: id={app_id}")
                return {
                    "statusCode": 200,
                    "body": json.dumps({
                        "success": True,
                        "message": f"Application '{name}' created",
                        "application": {
                            "id": str(app_id),
                            "name": app_name,
                            "slug": app_slug,
                            "status": status,
                            "created_at": str(created_at)
                        }
                    })
                }
            else:
                return {
                    "statusCode": 409,
                    "body": json.dumps({
                        "success": False,
                        "error": f"Application with slug '{slug}' already exists"
                    })
                }


def add_app_admin(event):
    """
    Add a user as admin for a specific application.
    
    Parameters:
        user_id: Cognito sub (required) - will be used as users.id
        email: User's email (required)
        application_id: Application UUID (required)
        role: Role to assign (default: admin)
        name: User's display name (optional)
    """
    user_id = event.get("user_id")  # Cognito sub
    email = event.get("email")
    application_id = event.get("application_id")
    role = event.get("role", "admin")
    name = event.get("name", "App Admin")
    
    if not user_id or not email or not application_id:
        return {
            "statusCode": 400,
            "body": json.dumps({
                "success": False,
                "error": "user_id (Cognito sub), email, and application_id are required"
            })
        }
    
    valid_roles = ["owner", "admin", "editor", "viewer", "user"]
    if role not in valid_roles:
        return {
            "statusCode": 400,
            "body": json.dumps({
                "success": False,
                "error": f"role must be one of: {', '.join(valid_roles)}"
            })
        }
    
    logger.info(f"Adding app admin: {email} (user_id={user_id}) to app {application_id} with role {role}")
    
    with db_connection() as conn:
        with conn.cursor() as cur:
            # Check application exists
            cur.execute("SELECT id FROM applications WHERE id = %s", (application_id,))
            if not cur.fetchone():
                return {
                    "statusCode": 404,
                    "body": json.dumps({
                        "success": False,
                        "error": f"Application {application_id} not found"
                    })
                }
            
            # Check if user exists by email with different ID
            cur.execute("SELECT id FROM users WHERE email = %s", (email,))
            existing = cur.fetchone()
            
            if existing and str(existing[0]) != str(user_id):
                # User exists with different ID - update to use Cognito sub
                old_user_id = existing[0]
                logger.info(f"Updating user ID from {old_user_id} to {user_id}")
                
                # Update user_applications to use new ID
                cur.execute("""
                    UPDATE user_applications SET user_id = %s WHERE user_id = %s
                """, (user_id, old_user_id))
                
                # Update the user's ID
                cur.execute("""
                    UPDATE users SET id = %s, name = %s WHERE email = %s
                """, (user_id, name, email))
                
            elif existing:
                # User exists with correct ID - just update name
                cur.execute("""
                    UPDATE users SET name = %s WHERE id = %s
                """, (name, user_id))
            else:
                # User doesn't exist - create with Cognito sub as ID
                cur.execute("""
                    INSERT INTO users (id, email, name) VALUES (%s, %s, %s)
                """, (user_id, email, name))
            
            # Add to user_applications
            cur.execute("""
                INSERT INTO user_applications (user_id, application_id, role)
                VALUES (%s, %s, %s)
                ON CONFLICT (user_id, application_id) DO UPDATE SET role = EXCLUDED.role
                RETURNING id, role
            """, (user_id, application_id, role))
            ua_row = cur.fetchone()
            
            logger.info(f"App admin created: user_id={user_id}, role={role}")
    
    return {
        "statusCode": 200,
        "body": json.dumps({
            "success": True,
            "message": f"User {email} added to application with role {role}",
            "user_id": str(user_id),
            "application_id": str(application_id),
            "role": role
        })
    }


def fix_user_id(event):
    """
    Fix a user's ID to match their Cognito sub.
    
    This updates users.id and all related user_applications records.
    
    Parameters:
        email: User's email (required)
        new_user_id: Cognito sub to use as the new ID (required)
    """
    email = event.get("email")
    new_user_id = event.get("new_user_id")
    
    if not email or not new_user_id:
        return {
            "statusCode": 400,
            "body": json.dumps({
                "success": False,
                "error": "email and new_user_id are required"
            })
        }
    
    logger.info(f"Fixing user ID for {email} to {new_user_id}")
    
    with db_connection() as conn:
        with conn.cursor() as cur:
            # Get current user ID
            cur.execute("SELECT id FROM users WHERE email = %s", (email,))
            result = cur.fetchone()
            
            if not result:
                return {
                    "statusCode": 404,
                    "body": json.dumps({
                        "success": False,
                        "error": f"User with email {email} not found"
                    })
                }
            
            old_user_id = result[0]
            
            if str(old_user_id) == str(new_user_id):
                return {
                    "statusCode": 200,
                    "body": json.dumps({
                        "success": True,
                        "message": "User ID already matches",
                        "user_id": str(new_user_id)
                    })
                }
            
            logger.info(f"Updating user ID from {old_user_id} to {new_user_id}")
            
            # Update user_applications first (foreign key)
            cur.execute("""
                UPDATE user_applications SET user_id = %s WHERE user_id = %s
            """, (new_user_id, old_user_id))
            updated_roles = cur.rowcount
            
            # Update other tables that reference user_id
            cur.execute("""
                UPDATE purchases SET user_id = %s WHERE user_id = %s::text
            """, (new_user_id, old_user_id))
            
            cur.execute("""
                UPDATE user_memberships SET user_id = %s WHERE user_id = %s::text
            """, (new_user_id, old_user_id))
            
            cur.execute("""
                UPDATE user_content_progress SET user_id = %s WHERE user_id = %s::text
            """, (new_user_id, old_user_id))
            
            cur.execute("""
                UPDATE uploads SET user_id = %s WHERE user_id = %s::text
            """, (new_user_id, old_user_id))
            
            # Update the user ID
            cur.execute("""
                UPDATE users SET id = %s WHERE id = %s
            """, (new_user_id, old_user_id))
            
            logger.info(f"User ID updated, {updated_roles} role assignments updated")
    
    return {
        "statusCode": 200,
        "body": json.dumps({
            "success": True,
            "message": f"User ID updated from {old_user_id} to {new_user_id}",
            "old_user_id": str(old_user_id),
            "new_user_id": str(new_user_id),
            "roles_updated": updated_roles
        })
    }


def add_purchases_expires_at():
    """Add expires_at column to purchases table for tracking access expiration."""
    logger.info("Adding expires_at column to purchases table...")
    
    ALTER_SQL = """
    ALTER TABLE purchases ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP WITH TIME ZONE;
    
    COMMENT ON COLUMN purchases.expires_at IS 'When access expires. NULL means lifetime access (never expires).';
    """
    
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(ALTER_SQL)
            logger.info("expires_at column added to purchases table")
            
            # Verify the column was added
            cur.execute("""
                SELECT column_name, data_type, is_nullable
                FROM information_schema.columns
                WHERE table_name = 'purchases' AND column_name = 'expires_at'
            """)
            result = cur.fetchone()
            
            if result:
                logger.info(f"Column verified: {result}")
                return {
                    "statusCode": 200,
                    "body": json.dumps({
                        "success": True,
                        "message": "expires_at column added to purchases table",
                        "column_info": {
                            "name": result[0],
                            "type": result[1],
                            "nullable": result[2]
                        }
                    })
                }
            else:
                return {
                    "statusCode": 500,
                    "body": json.dumps({
                        "success": False,
                        "error": "Column was not created"
        })
    }


def add_application_columns():
    """Add application_id columns to existing tables (for migration from old schema)."""
    logger.info("Adding application columns to existing tables...")
    
    ALTER_SQL = """
    -- Create applications table if not exists
    CREATE TABLE IF NOT EXISTS applications (
        id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
        name VARCHAR(255) NOT NULL,
        slug VARCHAR(255) NOT NULL UNIQUE,
        description TEXT,
        logo_url TEXT,
        domain VARCHAR(255),
        settings JSONB DEFAULT '{}',
        status VARCHAR(50) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive', 'suspended')),
        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
    );
    
    CREATE INDEX IF NOT EXISTS idx_applications_slug ON applications(slug);
    CREATE INDEX IF NOT EXISTS idx_applications_status ON applications(status);
    
    -- Create user_applications table if not exists
    CREATE TABLE IF NOT EXISTS user_applications (
        id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        application_id UUID NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
        role VARCHAR(50) NOT NULL DEFAULT 'user' CHECK (role IN ('owner', 'admin', 'editor', 'viewer', 'user')),
        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
        UNIQUE(user_id, application_id)
    );
    
    CREATE INDEX IF NOT EXISTS idx_user_applications_user_id ON user_applications(user_id);
    CREATE INDEX IF NOT EXISTS idx_user_applications_application_id ON user_applications(application_id);
    CREATE INDEX IF NOT EXISTS idx_user_applications_role ON user_applications(role);
    
    -- Add application_id columns to existing tables
    DO $$
    BEGIN
        -- Products
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='products' AND column_name='application_id') THEN
            ALTER TABLE products ADD COLUMN application_id UUID REFERENCES applications(id) ON DELETE CASCADE;
            CREATE INDEX idx_products_application_id ON products(application_id);
        END IF;
        
        -- Contents
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='contents' AND column_name='application_id') THEN
            ALTER TABLE contents ADD COLUMN application_id UUID REFERENCES applications(id) ON DELETE CASCADE;
            CREATE INDEX idx_contents_application_id ON contents(application_id);
        END IF;
        
        -- Courses
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='courses' AND column_name='application_id') THEN
            ALTER TABLE courses ADD COLUMN application_id UUID REFERENCES applications(id) ON DELETE CASCADE;
            CREATE INDEX idx_courses_application_id ON courses(application_id);
        END IF;
        
        -- Memberships
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='memberships' AND column_name='application_id') THEN
            ALTER TABLE memberships ADD COLUMN application_id UUID REFERENCES applications(id) ON DELETE CASCADE;
            CREATE INDEX idx_memberships_application_id ON memberships(application_id);
        END IF;
        
        -- Coupons
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='coupons' AND column_name='application_id') THEN
            ALTER TABLE coupons ADD COLUMN application_id UUID REFERENCES applications(id) ON DELETE CASCADE;
            CREATE INDEX idx_coupons_application_id ON coupons(application_id);
        END IF;
        
        -- Purchases
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='purchases' AND column_name='application_id') THEN
            ALTER TABLE purchases ADD COLUMN application_id UUID REFERENCES applications(id) ON DELETE SET NULL;
            CREATE INDEX idx_purchases_application_id ON purchases(application_id);
        END IF;
    END $$;
    """
    
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(ALTER_SQL)
            logger.info("Application columns added successfully")
            
            # List columns to verify
            cur.execute("""
                SELECT table_name, column_name 
                FROM information_schema.columns 
                WHERE column_name = 'application_id' AND table_schema = 'public'
                ORDER BY table_name
            """)
            columns = [(row[0], row[1]) for row in cur.fetchall()]
            logger.info(f"Tables with application_id: {columns}")
    
    return {
        "statusCode": 200,
        "body": json.dumps({
            "success": True,
            "message": "Application columns added successfully",
            "tables_updated": [c[0] for c in columns]
        })
    }


def add_order_columns():
    """Add order_index columns to join tables (membership_products, product_contents)."""
    logger.info("Adding order_index columns to join tables...")
    
    ALTER_SQL = """
    DO $$
    BEGIN
        -- Add order_index to membership_products
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='membership_products' AND column_name='order_index') THEN
            ALTER TABLE membership_products ADD COLUMN order_index INTEGER NOT NULL DEFAULT 0;
            CREATE INDEX idx_membership_products_order ON membership_products(membership_id, order_index);
        END IF;
        
        -- Add order_index to product_contents (if not exists)
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='product_contents' AND column_name='order_index') THEN
            ALTER TABLE product_contents ADD COLUMN order_index INTEGER NOT NULL DEFAULT 0;
            CREATE INDEX idx_product_contents_order ON product_contents(product_id, order_index);
        END IF;
    END $$;
    """
    
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(ALTER_SQL)
            logger.info("Order columns added successfully")
            
            # Verify columns
            cur.execute("""
                SELECT table_name, column_name 
                FROM information_schema.columns 
                WHERE column_name = 'order_index' AND table_schema = 'public'
                ORDER BY table_name
            """)
            columns = [(row[0], row[1]) for row in cur.fetchall()]
            logger.info(f"Tables with order_index: {columns}")
    
    return {
        "statusCode": 200,
        "body": json.dumps({
            "success": True,
            "message": "Order columns added successfully",
            "tables_updated": [c[0] for c in columns]
        })
    }


def add_status_columns():
    """Add status column to contents table."""
    logger.info("Adding status column to contents table...")
    
    ALTER_SQL = """
    DO $$
    BEGIN
        -- Add status to contents table
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='contents' AND column_name='status') THEN
            ALTER TABLE contents ADD COLUMN status VARCHAR(50) NOT NULL DEFAULT 'draft' 
                CHECK (status IN ('draft', 'published', 'archived'));
            CREATE INDEX idx_contents_status ON contents(status);
        END IF;
    END $$;
    """
    
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(ALTER_SQL)
            logger.info("Status column added successfully")
            
            # Verify column
            cur.execute("""
                SELECT table_name, column_name 
                FROM information_schema.columns 
                WHERE column_name = 'status' AND table_name = 'contents' AND table_schema = 'public'
            """)
            columns = [(row[0], row[1]) for row in cur.fetchall()]
            logger.info(f"Contents table status column: {columns}")
    
    return {
        "statusCode": 200,
        "body": json.dumps({
            "success": True,
            "message": "Status column added to contents table successfully",
            "tables_updated": [c[0] for c in columns]
        })
    }


def fix_memberships_status_constraint():
    """Update memberships status constraint to use draft/published/archived instead of active/inactive/archived."""
    logger.info("Fixing memberships status constraint...")
    
    ALTER_SQL = """
    -- Drop the old constraint
    ALTER TABLE memberships DROP CONSTRAINT IF EXISTS memberships_status_check;
    
    -- Update existing 'active' to 'published' and 'inactive' to 'draft'
    UPDATE memberships SET status = 'published' WHERE status = 'active';
    UPDATE memberships SET status = 'draft' WHERE status = 'inactive';
    
    -- Add new constraint with draft/published/archived
    ALTER TABLE memberships ADD CONSTRAINT memberships_status_check 
        CHECK (status IN ('draft', 'published', 'archived'));
    """
    
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(ALTER_SQL)
            logger.info("Memberships status constraint updated successfully")
            
            # Verify constraint
            cur.execute("""
                SELECT constraint_name, check_clause 
                FROM information_schema.check_constraints 
                WHERE constraint_name = 'memberships_status_check'
            """)
            constraints = [(row[0], row[1]) for row in cur.fetchall()]
            logger.info(f"Memberships status constraint: {constraints}")
    
    return {
        "statusCode": 200,
        "body": json.dumps({
            "success": True,
            "message": "Memberships status constraint updated to draft/published/archived",
            "constraint": constraints[0][1] if constraints else None
        })
    }


def add_coupon_columns():
    """Add missing columns to coupons table (applies_to, product_id, membership_id)."""
    logger.info("Adding missing columns to coupons table...")
    
    ALTER_SQL = """
    DO $$
    BEGIN
        -- Add applies_to column
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='coupons' AND column_name='applies_to') THEN
            ALTER TABLE coupons ADD COLUMN applies_to VARCHAR(50) NOT NULL DEFAULT 'all' 
                CHECK (applies_to IN ('product', 'membership', 'all'));
        END IF;
        
        -- Add product_id column
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='coupons' AND column_name='product_id') THEN
            ALTER TABLE coupons ADD COLUMN product_id UUID REFERENCES products(id) ON DELETE CASCADE;
        END IF;
        
        -- Add membership_id column
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='coupons' AND column_name='membership_id') THEN
            ALTER TABLE coupons ADD COLUMN membership_id UUID REFERENCES memberships(id) ON DELETE CASCADE;
        END IF;
    END $$;
    """
    
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(ALTER_SQL)
            logger.info("Coupon columns added successfully")
            
            # Verify columns
            cur.execute("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name = 'coupons' AND table_schema = 'public'
                ORDER BY ordinal_position
            """)
            columns = [row[0] for row in cur.fetchall()]
            logger.info(f"Coupons table columns: {columns}")
    
    return {
        "statusCode": 200,
        "body": json.dumps({
            "success": True,
            "message": "Coupon columns added successfully",
            "columns": columns
        })
    }


def fix_coupons_status():
    """Replace is_active boolean with status column (draft/published/archived) like other entities."""
    logger.info("Fixing coupons status column...")
    
    ALTER_SQL = """
    DO $$
    BEGIN
        -- Add status column if it doesn't exist
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='coupons' AND column_name='status') THEN
            ALTER TABLE coupons ADD COLUMN status VARCHAR(50) NOT NULL DEFAULT 'draft' 
                CHECK (status IN ('draft', 'published', 'archived'));
            CREATE INDEX idx_coupons_status ON coupons(status);
        END IF;
    END $$;
    
    -- Migrate data from is_active to status (if is_active exists)
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='coupons' AND column_name='is_active') THEN
            UPDATE coupons SET status = 'published' WHERE is_active = true;
            UPDATE coupons SET status = 'draft' WHERE is_active = false;
            -- Drop the is_active column
            ALTER TABLE coupons DROP COLUMN is_active;
        END IF;
    END $$;
    """
    
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(ALTER_SQL)
            logger.info("Coupons status column fixed successfully")
            
            # Verify columns
            cur.execute("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name = 'coupons' AND table_schema = 'public'
                ORDER BY ordinal_position
            """)
            columns = [row[0] for row in cur.fetchall()]
            logger.info(f"Coupons table columns: {columns}")
    
    return {
        "statusCode": 200,
        "body": json.dumps({
            "success": True,
            "message": "Coupons status column updated to draft/published/archived",
            "columns": columns
        })
    }


def create_uploads_table():
    """Create uploads table for tracking S3 multipart uploads."""
    logger.info("Creating uploads table...")
    
    # First, create the trigger function
    FUNCTION_SQL = """
    CREATE OR REPLACE FUNCTION update_updated_at_column()
    RETURNS TRIGGER AS $$
    BEGIN
        NEW.updated_at = NOW();
        RETURN NEW;
    END;
    $$ LANGUAGE plpgsql;
    """
    
    # Then create the table
    TABLE_SQL = """
    CREATE TABLE IF NOT EXISTS uploads (
        id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
        application_id UUID REFERENCES applications(id) ON DELETE CASCADE,
        user_id VARCHAR(255) NOT NULL,
        bucket VARCHAR(20) NOT NULL CHECK (bucket IN ('public', 'private')),
        s3_key VARCHAR(500) NOT NULL,
        filename VARCHAR(255) NOT NULL,
        content_type VARCHAR(100),
        file_size BIGINT,
        upload_id VARCHAR(255),
        status VARCHAR(50) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'uploading', 'completed', 'failed', 'aborted')),
        entity_type VARCHAR(50),
        entity_id UUID,
        metadata JSONB DEFAULT '{}',
        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
        completed_at TIMESTAMP WITH TIME ZONE,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
    );

    CREATE INDEX IF NOT EXISTS idx_uploads_application_id ON uploads(application_id);
    CREATE INDEX IF NOT EXISTS idx_uploads_user_id ON uploads(user_id);
    CREATE INDEX IF NOT EXISTS idx_uploads_status ON uploads(status);
    CREATE INDEX IF NOT EXISTS idx_uploads_entity ON uploads(entity_type, entity_id);
    CREATE INDEX IF NOT EXISTS idx_uploads_upload_id ON uploads(upload_id);
    """
    
    # Create trigger separately
    TRIGGER_SQL = """
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'update_uploads_updated_at') THEN
            CREATE TRIGGER update_uploads_updated_at BEFORE UPDATE ON uploads
                FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
        END IF;
    END $$;
    """
    
    with db_connection() as conn:
        with conn.cursor() as cur:
            # Create function first
            cur.execute(FUNCTION_SQL)
            conn.commit()
            logger.info("Trigger function created")
            
            # Create table
            cur.execute(TABLE_SQL)
            conn.commit()
            logger.info("Uploads table created")
            
            # Create trigger
            cur.execute(TRIGGER_SQL)
            conn.commit()
            logger.info("Trigger created")
            
            # Verify table exists
            cur.execute("""
                SELECT column_name, data_type 
                FROM information_schema.columns 
                WHERE table_name = 'uploads' AND table_schema = 'public'
                ORDER BY ordinal_position
            """)
            columns = [(row[0], row[1]) for row in cur.fetchall()]
            logger.info(f"Uploads table columns: {columns}")
    
    return {
        "statusCode": 200,
        "body": json.dumps({
            "success": True,
            "message": "Uploads table created successfully",
            "columns": [c[0] for c in columns]
        })
    }


def run_query(event):
    """Run a custom SQL query (read-only, for debugging)."""
    query = event.get("sql")
    if not query:
        return {
            "statusCode": 400,
            "body": json.dumps({"success": False, "error": "sql parameter required"})
        }
    
    # Only allow SELECT queries for safety
    if not query.strip().upper().startswith("SELECT"):
        return {
            "statusCode": 400,
            "body": json.dumps({"success": False, "error": "Only SELECT queries allowed"})
        }
    
    logger.info(f"Running query: {query}")
    
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query)
            columns = [desc[0] for desc in cur.description]
            rows = cur.fetchall()
            results = [dict(zip(columns, row)) for row in rows]
    
    return {
        "statusCode": 200,
        "body": json.dumps({
            "success": True,
            "results": results
        }, default=str)
    }


def create_purchase(event):
    """Create a purchase record for testing."""
    user_id = event.get("user_id")
    product_id = event.get("product_id")
    membership_id = event.get("membership_id")
    application_id = event.get("application_id")
    expires_at = event.get("expires_at")  # Optional
    
    if not user_id or not application_id:
        return {
            "statusCode": 400,
            "body": json.dumps({"success": False, "error": "user_id and application_id required"})
        }
    
    if not product_id and not membership_id:
        return {
            "statusCode": 400,
            "body": json.dumps({"success": False, "error": "product_id or membership_id required"})
        }
    
    with db_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                INSERT INTO purchases (user_id, product_id, membership_id, application_id, 
                                       amount, discount_amount, final_amount, currency, status, expires_at)
                VALUES (%s, %s, %s, %s, 0, 0, 0, 'USD', 'completed', %s)
                RETURNING id, user_id, product_id, membership_id, status, expires_at
            """, (user_id, product_id, membership_id, application_id, expires_at))
            purchase = dict(cur.fetchone())
    
    return {
        "statusCode": 200,
        "body": json.dumps({
            "success": True,
            "purchase": purchase
        }, default=str)
    }


def sync_membership_prices(event):
    """Sync membership prices to Stripe (useful after schema changes)."""
    membership_id = event.get("membership_id")
    
    if not membership_id:
        return {
            "statusCode": 400,
            "body": json.dumps({
                "success": False,
                "error": "membership_id is required"
            })
        }
    
    logger.info(f"Syncing membership prices for: {membership_id}")
    
    from contentpub_shared.stripe_utils import sync_membership_to_stripe
    
    with db_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # Get membership and application details
            cur.execute("""
                SELECT m.id, m.application_id, m.name, m.status, m.stripe_product_id,
                       a.stripe_account_id, a.stripe_onboarding_complete, a.stripe_mode
                FROM memberships m
                JOIN applications a ON a.id = m.application_id
                WHERE m.id = %s
            """, (membership_id,))
            
            membership = cur.fetchone()
            
            if not membership:
                return {
                    "statusCode": 404,
                    "body": json.dumps({
                        "success": False,
                        "error": f"Membership not found: {membership_id}"
                    })
                }
            
            # Get prices before sync
            cur.execute("""
                SELECT id, billing_period, stripe_price_id
                FROM membership_prices
                WHERE membership_id = %s AND status = 'active'
            """, (membership_id,))
            
            prices_before = [dict(row) for row in cur.fetchall()]
            
            logger.info(f"Prices before sync: {prices_before}")
            
            # Perform sync
            try:
                stripe_account_id = membership['stripe_account_id'] if membership['stripe_mode'] == 'connect' else None
                result = sync_membership_to_stripe(
                    membership=dict(membership),
                    stripe_account_id=stripe_account_id
                )
                
                logger.info(f"Sync result: {result}")
                
                # Get prices after sync
                cur.execute("""
                    SELECT id, billing_period, stripe_price_id
                    FROM membership_prices
                    WHERE membership_id = %s AND status = 'active'
                """, (membership_id,))
                
                prices_after = [dict(row) for row in cur.fetchall()]
                
                logger.info(f"Prices after sync: {prices_after}")
                
                return {
                    "statusCode": 200,
                    "body": json.dumps({
                        "success": True,
                        "membership": dict(membership),
                        "prices_before": prices_before,
                        "prices_after": prices_after,
                        "sync_result": result
                    }, default=str)
                }
                
            except Exception as e:
                logger.error(f"Sync failed: {e}")
                import traceback
                traceback.print_exc()
                return {
                    "statusCode": 500,
                    "body": json.dumps({
                        "success": False,
                        "error": f"Sync failed: {str(e)}"
                    })
                }
