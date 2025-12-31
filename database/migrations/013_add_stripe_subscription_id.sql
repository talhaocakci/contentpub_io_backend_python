-- Migration 013: Add stripe_subscription_id to user_memberships

-- Add stripe_subscription_id for tracking the Stripe subscription
ALTER TABLE user_memberships 
ADD COLUMN IF NOT EXISTS stripe_subscription_id VARCHAR(255);

-- Add index for quick lookups by Stripe subscription ID
CREATE INDEX IF NOT EXISTS idx_user_memberships_stripe_subscription_id 
ON user_memberships(stripe_subscription_id);

COMMENT ON COLUMN user_memberships.stripe_subscription_id IS 'Stripe subscription ID for recurring memberships';

