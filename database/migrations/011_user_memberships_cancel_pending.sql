-- Migration 011: Add cancel_pending status to user_memberships table

-- Update the status constraint to include 'cancel_pending'
ALTER TABLE user_memberships DROP CONSTRAINT IF EXISTS user_memberships_status_check;
ALTER TABLE user_memberships ADD CONSTRAINT user_memberships_status_check 
    CHECK (status IN ('active', 'expired', 'cancelled', 'cancel_pending'));

-- Ensure price_id column exists (in case it was missing from initial schema)
ALTER TABLE user_memberships ADD COLUMN IF NOT EXISTS price_id UUID REFERENCES membership_prices(id) ON DELETE SET NULL;

-- Add purchase_id to link user_memberships to purchase records
ALTER TABLE user_memberships ADD COLUMN IF NOT EXISTS purchase_id UUID REFERENCES purchases(id) ON DELETE SET NULL;

-- Add indexes
CREATE INDEX IF NOT EXISTS idx_user_memberships_price_id ON user_memberships(price_id);
CREATE INDEX IF NOT EXISTS idx_user_memberships_purchase_id ON user_memberships(purchase_id);

COMMENT ON COLUMN user_memberships.price_id IS 'Links to the membership price tier purchased';
COMMENT ON COLUMN user_memberships.purchase_id IS 'Links to the purchase record that created this membership';
COMMENT ON COLUMN user_memberships.status IS 'Membership status: active, expired, cancelled, cancel_pending';

