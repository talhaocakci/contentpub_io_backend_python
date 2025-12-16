-- ContentPub Database Schema
-- Migration: 003_applications
-- Description: Add multi-tenancy support via applications

-- ============================================================================
-- APPLICATIONS
-- ============================================================================

CREATE TABLE applications (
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

CREATE INDEX idx_applications_slug ON applications(slug);
CREATE INDEX idx_applications_status ON applications(status);

-- ============================================================================
-- USER APPLICATIONS (Many-to-Many with roles)
-- ============================================================================

CREATE TABLE user_applications (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    application_id UUID NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    role VARCHAR(50) NOT NULL DEFAULT 'user' CHECK (role IN ('owner', 'admin', 'editor', 'viewer', 'user')),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(user_id, application_id)
);

CREATE INDEX idx_user_applications_user_id ON user_applications(user_id);
CREATE INDEX idx_user_applications_application_id ON user_applications(application_id);
CREATE INDEX idx_user_applications_role ON user_applications(role);

-- ============================================================================
-- ADD APPLICATION_ID TO ALL ENTITY TABLES
-- ============================================================================

-- Products
ALTER TABLE products ADD COLUMN application_id UUID REFERENCES applications(id) ON DELETE CASCADE;
CREATE INDEX idx_products_application_id ON products(application_id);

-- Contents
ALTER TABLE contents ADD COLUMN application_id UUID REFERENCES applications(id) ON DELETE CASCADE;
CREATE INDEX idx_contents_application_id ON contents(application_id);

-- Courses (inherits from contents, but add for direct queries)
ALTER TABLE courses ADD COLUMN application_id UUID REFERENCES applications(id) ON DELETE CASCADE;
CREATE INDEX idx_courses_application_id ON courses(application_id);

-- Memberships
ALTER TABLE memberships ADD COLUMN application_id UUID REFERENCES applications(id) ON DELETE CASCADE;
CREATE INDEX idx_memberships_application_id ON memberships(application_id);

-- Coupons
ALTER TABLE coupons ADD COLUMN application_id UUID REFERENCES applications(id) ON DELETE CASCADE;
CREATE INDEX idx_coupons_application_id ON coupons(application_id);

-- Purchases (for tracking which app the purchase was made from)
ALTER TABLE purchases ADD COLUMN application_id UUID REFERENCES applications(id) ON DELETE SET NULL;
CREATE INDEX idx_purchases_application_id ON purchases(application_id);

-- ============================================================================
-- UPDATE UNIQUE CONSTRAINTS TO INCLUDE APPLICATION_ID
-- ============================================================================

-- Drop old unique constraints
ALTER TABLE products DROP CONSTRAINT IF EXISTS products_slug_key;
ALTER TABLE memberships DROP CONSTRAINT IF EXISTS memberships_slug_key;
ALTER TABLE coupons DROP CONSTRAINT IF EXISTS coupons_code_key;

-- Add new unique constraints scoped to application
ALTER TABLE products ADD CONSTRAINT products_application_slug_unique UNIQUE(application_id, slug);
ALTER TABLE memberships ADD CONSTRAINT memberships_application_slug_unique UNIQUE(application_id, slug);
ALTER TABLE coupons ADD CONSTRAINT coupons_application_code_unique UNIQUE(application_id, code);

-- ============================================================================
-- TRIGGERS
-- ============================================================================

CREATE TRIGGER update_applications_updated_at
    BEFORE UPDATE ON applications
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_user_applications_updated_at
    BEFORE UPDATE ON user_applications
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON TABLE applications IS 'Multi-tenant applications';
COMMENT ON TABLE user_applications IS 'User roles per application';
COMMENT ON COLUMN products.application_id IS 'Application this product belongs to';
COMMENT ON COLUMN contents.application_id IS 'Application this content belongs to';
COMMENT ON COLUMN memberships.application_id IS 'Application this membership belongs to';
COMMENT ON COLUMN coupons.application_id IS 'Application this coupon belongs to';
COMMENT ON COLUMN purchases.application_id IS 'Application where purchase was made';

