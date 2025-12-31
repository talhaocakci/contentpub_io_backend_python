-- Migration 014: Add coupon duration support and purchase tracking

-- Add duration fields to coupons table
ALTER TABLE coupons 
ADD COLUMN IF NOT EXISTS duration_type VARCHAR(20) DEFAULT 'once' 
    CHECK (duration_type IN ('once', 'repeating', 'forever')),
ADD COLUMN IF NOT EXISTS duration_months INTEGER;

-- Add constraint to ensure duration_months is provided for repeating coupons
ALTER TABLE coupons 
ADD CONSTRAINT coupon_duration_months_required 
    CHECK (
        (duration_type = 'repeating' AND duration_months IS NOT NULL AND duration_months > 0) OR
        (duration_type != 'repeating')
    );

-- Add index for fast coupon lookups by membership
CREATE INDEX IF NOT EXISTS idx_coupons_membership_status 
ON coupons(membership_id, status) WHERE membership_id IS NOT NULL;

-- Add coupon tracking to purchases table
ALTER TABLE purchases 
ADD COLUMN IF NOT EXISTS coupon_id UUID REFERENCES coupons(id) ON DELETE SET NULL,
ADD COLUMN IF NOT EXISTS coupon_code VARCHAR(50),
ADD COLUMN IF NOT EXISTS coupon_discount_type VARCHAR(20),
ADD COLUMN IF NOT EXISTS coupon_discount_value DECIMAL(10, 2);

-- Add index for analytics queries
CREATE INDEX IF NOT EXISTS idx_purchases_coupon_id ON purchases(coupon_id);

-- Add comments for documentation
COMMENT ON COLUMN coupons.duration_type IS 'How long discount applies: once (first payment), repeating (X months), forever (all payments)';
COMMENT ON COLUMN coupons.duration_months IS 'Number of months discount applies (only for duration_type=repeating)';
COMMENT ON COLUMN purchases.coupon_id IS 'Reference to coupon used (NULL if no coupon)';
COMMENT ON COLUMN purchases.coupon_code IS 'Snapshot of coupon code at purchase time';
COMMENT ON COLUMN purchases.coupon_discount_type IS 'Snapshot of discount type (percentage/fixed)';
COMMENT ON COLUMN purchases.coupon_discount_value IS 'Snapshot of discount value at purchase time';

