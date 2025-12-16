-- Migration: Add status column to membership_prices for archive support
-- This allows tracking price history while keeping old prices for historical purchases

ALTER TABLE membership_prices 
ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'active';

-- Add check constraint for status values
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint 
        WHERE conname = 'membership_prices_status_check'
    ) THEN
        ALTER TABLE membership_prices 
        ADD CONSTRAINT membership_prices_status_check 
        CHECK (status IN ('active', 'archived'));
    END IF;
END $$;

-- Index for filtering active prices efficiently
CREATE INDEX IF NOT EXISTS idx_membership_prices_status ON membership_prices(status);

-- Composite index for common query pattern
CREATE INDEX IF NOT EXISTS idx_membership_prices_membership_status 
ON membership_prices(membership_id, status);

