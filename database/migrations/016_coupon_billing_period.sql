-- Migration 016: Add billing period filtering to coupons

-- Add billing_period column to coupons table
-- This allows restricting coupons to specific membership price billing periods
ALTER TABLE coupons 
ADD COLUMN IF NOT EXISTS billing_period VARCHAR(20)
CHECK (billing_period IN ('monthly', 'annual', 'lifetime') OR billing_period IS NULL);

-- NULL means the coupon applies to all billing periods
-- Non-NULL restricts to a specific billing period

-- Add index for fast lookups when filtering by billing period
CREATE INDEX IF NOT EXISTS idx_coupons_billing_period 
ON coupons(billing_period) WHERE billing_period IS NOT NULL;

-- Documentation
COMMENT ON COLUMN coupons.billing_period IS 'Restrict coupon to specific billing period (monthly/annual/lifetime). NULL = applies to all billing periods';

