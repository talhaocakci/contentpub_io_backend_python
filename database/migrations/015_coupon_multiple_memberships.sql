-- Migration 015: Allow coupons to apply to multiple memberships

-- Create junction table for coupon-membership relationship
CREATE TABLE IF NOT EXISTS coupon_memberships (
    coupon_id UUID NOT NULL REFERENCES coupons(id) ON DELETE CASCADE,
    membership_id UUID NOT NULL REFERENCES memberships(id) ON DELETE CASCADE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    PRIMARY KEY (coupon_id, membership_id)
);

CREATE INDEX IF NOT EXISTS idx_coupon_memberships_coupon_id ON coupon_memberships(coupon_id);
CREATE INDEX IF NOT EXISTS idx_coupon_memberships_membership_id ON coupon_memberships(membership_id);

-- Migrate existing data from coupons.membership_id to junction table
INSERT INTO coupon_memberships (coupon_id, membership_id)
SELECT id, membership_id 
FROM coupons 
WHERE membership_id IS NOT NULL
ON CONFLICT DO NOTHING;

-- Drop the old membership_id column from coupons (keep applies_to for backward compatibility)
ALTER TABLE coupons DROP COLUMN IF EXISTS membership_id;

-- Update constraint: applies_to can now be 'product', 'membership', or 'all'
-- When applies_to = 'membership', check coupon_memberships table for specific memberships
-- When applies_to = 'all', coupon applies to all products and memberships

COMMENT ON TABLE coupon_memberships IS 'Junction table for coupons applicable to specific memberships';
COMMENT ON COLUMN coupons.applies_to IS 'Scope: product (specific products only), membership (specific memberships only), all (everything)';

