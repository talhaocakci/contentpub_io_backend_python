-- ContentPub Database Seed Data
-- Migration: 002_seed_data
-- Description: Insert sample data for development and testing

-- ============================================================================
-- SAMPLE USERS
-- ============================================================================

INSERT INTO users (id, email, name, avatar_url) VALUES
    ('11111111-1111-1111-1111-111111111111', 'admin@contentpub.io', 'Admin User', NULL),
    ('22222222-2222-2222-2222-222222222222', 'john@example.com', 'John Doe', NULL),
    ('33333333-3333-3333-3333-333333333333', 'jane@example.com', 'Jane Smith', NULL);

-- Make first user a super admin
INSERT INTO admins (user_id, role) VALUES
    ('11111111-1111-1111-1111-111111111111', 'super_admin');

-- ============================================================================
-- SAMPLE PRODUCTS
-- ============================================================================

INSERT INTO products (id, name, slug, description, status) VALUES
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', 'Python Mastery Bundle', 'python-mastery-bundle', 
     'Complete Python programming course bundle including beginner to advanced content.', 'published'),
    ('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', 'Web Development Starter Pack', 'web-dev-starter', 
     'Everything you need to start your web development journey.', 'published'),
    ('cccccccc-cccc-cccc-cccc-cccccccccccc', 'Data Science Toolkit', 'data-science-toolkit', 
     'Comprehensive data science courses and resources.', 'draft');

-- Product prices
INSERT INTO product_prices (product_id, name, amount, currency, billing_period, is_default) VALUES
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', 'One-time Purchase', 199.00, 'USD', 'one_time', true),
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', 'Monthly Access', 29.00, 'USD', 'monthly', false),
    ('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', 'Lifetime Access', 149.00, 'USD', 'lifetime', true),
    ('cccccccc-cccc-cccc-cccc-cccccccccccc', 'Annual Access', 299.00, 'USD', 'yearly', true);

-- ============================================================================
-- SAMPLE CONTENTS
-- ============================================================================

-- Course content (type = 'course')
INSERT INTO contents (id, product_id, type, title, description, metadata) VALUES
    ('c1111111-1111-1111-1111-111111111111', 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', 'course', 
     'Python Fundamentals', 'Learn Python programming from scratch', '{"level": "beginner"}'),
    ('c2222222-2222-2222-2222-222222222222', 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', 'course', 
     'Advanced Python Techniques', 'Master advanced Python concepts', '{"level": "advanced"}'),
    ('c3333333-3333-3333-3333-333333333333', 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', 'course', 
     'HTML & CSS Basics', 'Build beautiful web pages', '{"level": "beginner"}');

-- Course extension data
INSERT INTO courses (content_id, duration_minutes, difficulty) VALUES
    ('c1111111-1111-1111-1111-111111111111', 480, 'beginner'),
    ('c2222222-2222-2222-2222-222222222222', 360, 'advanced'),
    ('c3333333-3333-3333-3333-333333333333', 240, 'beginner');

-- Video content for curriculum
INSERT INTO contents (id, type, title, description, metadata) VALUES
    ('v1111111-1111-1111-1111-111111111111', 'video', 'Introduction to Python', 
     'Welcome video and course overview', '{"duration_seconds": 600, "video_url": "https://example.com/video1.mp4"}'),
    ('v2222222-2222-2222-2222-222222222222', 'video', 'Variables and Data Types', 
     'Learn about Python variables', '{"duration_seconds": 1200, "video_url": "https://example.com/video2.mp4"}'),
    ('v3333333-3333-3333-3333-333333333333', 'video', 'Control Flow', 
     'If statements and loops', '{"duration_seconds": 1500, "video_url": "https://example.com/video3.mp4"}'),
    ('v4444444-4444-4444-4444-444444444444', 'text', 'Python Cheat Sheet', 
     'Quick reference guide', '{"content": "# Python Cheat Sheet\n\n## Variables\n..."}');

-- File content
INSERT INTO contents (id, type, title, description, metadata) VALUES
    ('f1111111-1111-1111-1111-111111111111', 'file', 'Course Resources ZIP', 
     'All course materials in one download', '{"file_url": "https://example.com/resources.zip", "file_size": 52428800}');

-- ============================================================================
-- SAMPLE COURSE CURRICULUM
-- ============================================================================

-- Python Fundamentals course curriculum
INSERT INTO course_curriculum (course_id, content_id, section_title, order_index, is_preview) VALUES
    ((SELECT id FROM courses WHERE content_id = 'c1111111-1111-1111-1111-111111111111'), 
     'v1111111-1111-1111-1111-111111111111', 'Getting Started', 1, true),
    ((SELECT id FROM courses WHERE content_id = 'c1111111-1111-1111-1111-111111111111'), 
     'v2222222-2222-2222-2222-222222222222', 'Getting Started', 2, false),
    ((SELECT id FROM courses WHERE content_id = 'c1111111-1111-1111-1111-111111111111'), 
     'v3333333-3333-3333-3333-333333333333', 'Core Concepts', 3, false),
    ((SELECT id FROM courses WHERE content_id = 'c1111111-1111-1111-1111-111111111111'), 
     'v4444444-4444-4444-4444-444444444444', 'Resources', 4, false);

-- ============================================================================
-- SAMPLE MEMBERSHIPS
-- ============================================================================

INSERT INTO memberships (id, name, slug, description, status) VALUES
    ('m1111111-1111-1111-1111-111111111111', 'Pro Membership', 'pro', 
     'Access to all pro courses and content', 'active'),
    ('m2222222-2222-2222-2222-222222222222', 'Enterprise Membership', 'enterprise', 
     'Full access to everything plus priority support', 'active');

-- Membership prices
INSERT INTO membership_prices (membership_id, name, amount, currency, billing_period, is_default) VALUES
    ('m1111111-1111-1111-1111-111111111111', 'Monthly', 49.00, 'USD', 'monthly', true),
    ('m1111111-1111-1111-1111-111111111111', 'Yearly', 470.00, 'USD', 'yearly', false),
    ('m1111111-1111-1111-1111-111111111111', 'Lifetime', 999.00, 'USD', 'lifetime', false),
    ('m2222222-2222-2222-2222-222222222222', 'Monthly', 99.00, 'USD', 'monthly', true),
    ('m2222222-2222-2222-2222-222222222222', 'Yearly', 950.00, 'USD', 'yearly', false);

-- Membership products (what products are included)
INSERT INTO membership_products (membership_id, product_id) VALUES
    ('m1111111-1111-1111-1111-111111111111', 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'),
    ('m1111111-1111-1111-1111-111111111111', 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'),
    ('m2222222-2222-2222-2222-222222222222', 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'),
    ('m2222222-2222-2222-2222-222222222222', 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'),
    ('m2222222-2222-2222-2222-222222222222', 'cccccccc-cccc-cccc-cccc-cccccccccccc');

-- ============================================================================
-- SAMPLE COUPONS
-- ============================================================================

INSERT INTO coupons (code, discount_type, discount_value, max_uses, valid_from, valid_until, applies_to) VALUES
    ('WELCOME20', 'percentage', 20.00, 1000, NOW(), NOW() + INTERVAL '1 year', 'all'),
    ('SUMMER50', 'percentage', 50.00, 100, NOW(), NOW() + INTERVAL '3 months', 'product'),
    ('FLAT10', 'fixed', 10.00, NULL, NOW(), NULL, 'all');

-- ============================================================================
-- SAMPLE PURCHASES
-- ============================================================================

INSERT INTO purchases (
    user_id, product_id, price_id, price_type, 
    original_amount, discount_amount, amount_paid, currency,
    payment_provider, payment_provider_id, status, invoice_number
) VALUES
    ('22222222-2222-2222-2222-222222222222', 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
     (SELECT id FROM product_prices WHERE product_id = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa' AND is_default = true),
     'product', 199.00, 0, 199.00, 'USD', 'stripe', 'pi_1234567890', 'completed', 'INV-2024-0001');

-- ============================================================================
-- SAMPLE USER MEMBERSHIPS
-- ============================================================================

INSERT INTO user_memberships (
    user_id, membership_id, price_id, starts_at, expires_at, status
) VALUES
    ('33333333-3333-3333-3333-333333333333', 'm1111111-1111-1111-1111-111111111111',
     (SELECT id FROM membership_prices WHERE membership_id = 'm1111111-1111-1111-1111-111111111111' AND billing_period = 'yearly'),
     NOW(), NOW() + INTERVAL '1 year', 'active');

-- ============================================================================
-- SAMPLE USER PROGRESS
-- ============================================================================

INSERT INTO user_content_progress (user_id, content_id, progress_percent, completed_at) VALUES
    ('22222222-2222-2222-2222-222222222222', 'v1111111-1111-1111-1111-111111111111', 100.00, NOW() - INTERVAL '2 days'),
    ('22222222-2222-2222-2222-222222222222', 'v2222222-2222-2222-2222-222222222222', 75.00, NULL),
    ('33333333-3333-3333-3333-333333333333', 'v1111111-1111-1111-1111-111111111111', 50.00, NULL);

