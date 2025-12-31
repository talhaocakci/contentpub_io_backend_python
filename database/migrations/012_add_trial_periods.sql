-- Migration 012: Add trial period support to membership_prices and user_memberships

-- Add trial_period_days to membership_prices
ALTER TABLE membership_prices 
ADD COLUMN IF NOT EXISTS trial_period_days INTEGER DEFAULT 0 CHECK (trial_period_days >= 0);

-- Add trial tracking to user_memberships
ALTER TABLE user_memberships 
ADD COLUMN IF NOT EXISTS trial_ends_at TIMESTAMP WITH TIME ZONE,
ADD COLUMN IF NOT EXISTS trial_used BOOLEAN DEFAULT FALSE;

-- Index for checking trial usage
CREATE INDEX IF NOT EXISTS idx_user_memberships_trial_lookup 
ON user_memberships(user_id, membership_id, trial_used);

-- Add comments for documentation
COMMENT ON COLUMN membership_prices.trial_period_days IS 'Number of days for free trial period (0 = no trial)';
COMMENT ON COLUMN user_memberships.trial_ends_at IS 'When the trial period ends (NULL if no trial)';
COMMENT ON COLUMN user_memberships.trial_used IS 'Whether user has used their trial for this membership';

