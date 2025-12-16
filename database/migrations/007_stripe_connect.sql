-- Migration: 007_stripe_connect.sql
-- Description: Add Stripe Connect integration columns
-- Date: 2024-12-13

-- Applications: Stripe Connect account
ALTER TABLE applications ADD COLUMN IF NOT EXISTS stripe_account_id VARCHAR(255);
ALTER TABLE applications ADD COLUMN IF NOT EXISTS stripe_onboarding_complete BOOLEAN DEFAULT FALSE;

-- Applications: Payment approval and mode
-- stripe_mode: 'none' = not enabled, 'platform' = use platform account, 'connect' = use own account
ALTER TABLE applications ADD COLUMN IF NOT EXISTS stripe_mode VARCHAR(20) DEFAULT 'none';
ALTER TABLE applications ADD CONSTRAINT chk_stripe_mode 
    CHECK (stripe_mode IN ('none', 'platform', 'connect')) NOT VALID;

-- approval_status: 'pending', 'auto_approved', 'manual_review', 'approved', 'rejected'
ALTER TABLE applications ADD COLUMN IF NOT EXISTS approval_status VARCHAR(20) DEFAULT 'pending';
ALTER TABLE applications ADD CONSTRAINT chk_approval_status 
    CHECK (approval_status IN ('pending', 'auto_approved', 'manual_review', 'approved', 'rejected')) NOT VALID;

-- Fee tier: 'bronze', 'silver', 'gold', 'custom'
ALTER TABLE applications ADD COLUMN IF NOT EXISTS fee_tier VARCHAR(20) DEFAULT 'bronze';
ALTER TABLE applications ADD CONSTRAINT chk_fee_tier 
    CHECK (fee_tier IN ('bronze', 'silver', 'gold', 'custom')) NOT VALID;

-- Custom fee override (only used when fee_tier = 'custom')
ALTER TABLE applications ADD COLUMN IF NOT EXISTS custom_platform_fee_percent DECIMAL(5,2);
ALTER TABLE applications ADD COLUMN IF NOT EXISTS custom_connect_fee_percent DECIMAL(5,2);

-- Approval tracking
ALTER TABLE applications ADD COLUMN IF NOT EXISTS approved_at TIMESTAMP WITH TIME ZONE;
ALTER TABLE applications ADD COLUMN IF NOT EXISTS approved_by UUID;
ALTER TABLE applications ADD COLUMN IF NOT EXISTS rejection_reason TEXT;

-- Products: Stripe Product ID
ALTER TABLE products ADD COLUMN IF NOT EXISTS stripe_product_id VARCHAR(255);

-- Memberships: Stripe Product ID
ALTER TABLE memberships ADD COLUMN IF NOT EXISTS stripe_product_id VARCHAR(255);

-- Product Prices: Stripe Price ID
ALTER TABLE product_prices ADD COLUMN IF NOT EXISTS stripe_price_id VARCHAR(255);

-- Membership Prices: Stripe Price ID
ALTER TABLE membership_prices ADD COLUMN IF NOT EXISTS stripe_price_id VARCHAR(255);

-- Coupons: Stripe Coupon + Promotion Code
ALTER TABLE coupons ADD COLUMN IF NOT EXISTS stripe_coupon_id VARCHAR(255);
ALTER TABLE coupons ADD COLUMN IF NOT EXISTS stripe_promotion_code_id VARCHAR(255);

-- Users: Stripe Customer ID (per connected account, stored as JSON)
-- Format: {"acct_xxx": "cus_yyy", "acct_zzz": "cus_www"}
ALTER TABLE users ADD COLUMN IF NOT EXISTS stripe_customer_ids JSONB DEFAULT '{}';

-- Purchases: Full Stripe tracking
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS stripe_account_id VARCHAR(255);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS stripe_session_id VARCHAR(255);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS stripe_subscription_id VARCHAR(255);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS stripe_payment_intent_id VARCHAR(255);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS stripe_invoice_id VARCHAR(255);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS stripe_refund_id VARCHAR(255);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS refund_amount DECIMAL(10,2);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS refunded_at TIMESTAMP WITH TIME ZONE;
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS cancelled_at TIMESTAMP WITH TIME ZONE;

-- Add entity_type column to purchases for distinguishing product vs membership
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS entity_type VARCHAR(50);

-- Update existing purchases to have entity_type based on which ID is set
UPDATE purchases SET entity_type = 'product' WHERE product_id IS NOT NULL AND entity_type IS NULL;
UPDATE purchases SET entity_type = 'membership' WHERE membership_id IS NOT NULL AND entity_type IS NULL;

-- Indexes for Stripe lookups
CREATE INDEX IF NOT EXISTS idx_applications_stripe_account ON applications(stripe_account_id);
CREATE INDEX IF NOT EXISTS idx_products_stripe_product ON products(stripe_product_id);
CREATE INDEX IF NOT EXISTS idx_memberships_stripe_product ON memberships(stripe_product_id);
CREATE INDEX IF NOT EXISTS idx_product_prices_stripe_price ON product_prices(stripe_price_id);
CREATE INDEX IF NOT EXISTS idx_membership_prices_stripe_price ON membership_prices(stripe_price_id);
CREATE INDEX IF NOT EXISTS idx_coupons_stripe_coupon ON coupons(stripe_coupon_id);
CREATE INDEX IF NOT EXISTS idx_purchases_stripe_subscription ON purchases(stripe_subscription_id);
CREATE INDEX IF NOT EXISTS idx_purchases_stripe_payment_intent ON purchases(stripe_payment_intent_id);
CREATE INDEX IF NOT EXISTS idx_purchases_stripe_session ON purchases(stripe_session_id);

