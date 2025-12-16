-- Migration 009: Add comprehensive Stripe payment fields to purchases table

-- Core payment amounts
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS original_amount DECIMAL(10, 2);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS discount_amount DECIMAL(10, 2) DEFAULT 0;
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS final_amount DECIMAL(10, 2);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS tax_amount DECIMAL(10, 2) DEFAULT 0;
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS currency VARCHAR(3) DEFAULT 'USD';

-- Subscription/access tracking
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP WITH TIME ZONE;
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS billing_period VARCHAR(50);

-- Stripe IDs (some may already exist from 007)
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS stripe_account_id VARCHAR(255);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS stripe_session_id VARCHAR(255);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS stripe_subscription_id VARCHAR(255);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS stripe_payment_intent_id VARCHAR(255);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS stripe_invoice_id VARCHAR(255);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS stripe_customer_id VARCHAR(255);

-- Customer billing details
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS customer_email VARCHAR(255);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS customer_name VARCHAR(255);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS customer_country VARCHAR(10);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS billing_address JSONB;

-- Payment mode and status
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS payment_mode VARCHAR(50); -- 'payment', 'subscription', 'setup'
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS payment_status VARCHAR(50); -- 'paid', 'unpaid', 'no_payment_required'
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS entity_type VARCHAR(50); -- 'product', 'membership'

-- Metadata from checkout
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS stripe_metadata JSONB DEFAULT '{}';
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS fee_percent DECIMAL(5, 2);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS fee_tier VARCHAR(50);

-- Refund tracking (some may already exist)
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS refund_amount DECIMAL(10, 2);
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS refunded_at TIMESTAMP WITH TIME ZONE;
ALTER TABLE purchases ADD COLUMN IF NOT EXISTS cancelled_at TIMESTAMP WITH TIME ZONE;

-- Make legacy columns nullable for Stripe-based purchases
ALTER TABLE purchases ALTER COLUMN price_id DROP NOT NULL;
ALTER TABLE purchases ALTER COLUMN price_type DROP NOT NULL;
ALTER TABLE purchases ALTER COLUMN amount DROP NOT NULL;

-- Update status check constraint to include all statuses
ALTER TABLE purchases DROP CONSTRAINT IF EXISTS purchases_status_check;
ALTER TABLE purchases ADD CONSTRAINT purchases_status_check 
    CHECK (status IN ('pending', 'completed', 'failed', 'refunded', 'cancelled', 'past_due', 'cancel_pending'));

-- Drop restrictive constraint for flexibility
ALTER TABLE purchases DROP CONSTRAINT IF EXISTS chk_purchase_target;

-- Indexes for common lookups
CREATE INDEX IF NOT EXISTS idx_purchases_expires_at ON purchases(expires_at);
CREATE INDEX IF NOT EXISTS idx_purchases_stripe_customer ON purchases(stripe_customer_id);
CREATE INDEX IF NOT EXISTS idx_purchases_customer_email ON purchases(customer_email);
CREATE INDEX IF NOT EXISTS idx_purchases_stripe_subscription ON purchases(stripe_subscription_id);
CREATE INDEX IF NOT EXISTS idx_purchases_stripe_session ON purchases(stripe_session_id);

COMMENT ON COLUMN purchases.expires_at IS 'When the subscription/access expires';
COMMENT ON COLUMN purchases.final_amount IS 'Final amount charged after discounts';
COMMENT ON COLUMN purchases.stripe_metadata IS 'Full metadata from Stripe checkout session';
COMMENT ON COLUMN purchases.payment_mode IS 'Stripe checkout mode: payment, subscription, or setup';
