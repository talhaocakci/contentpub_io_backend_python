-- Quick fix to standardize billing period from 'yearly' to 'annual'
-- Run this with: psql -h <DB_HOST> -U postgres -d contentpub -f apply_billing_period_fix.sql

BEGIN;

-- Update existing data
UPDATE membership_prices SET billing_period = 'annual' WHERE billing_period = 'yearly';
UPDATE product_prices SET billing_period = 'annual' WHERE billing_period = 'yearly';
UPDATE purchases SET billing_period = 'annual' WHERE billing_period = 'yearly';

-- Update constraints
ALTER TABLE membership_prices DROP CONSTRAINT IF EXISTS membership_prices_billing_period_check;
ALTER TABLE membership_prices ADD CONSTRAINT membership_prices_billing_period_check 
CHECK (billing_period IN ('monthly', 'annual', 'lifetime'));

ALTER TABLE product_prices DROP CONSTRAINT IF EXISTS product_prices_billing_period_check;
ALTER TABLE product_prices ADD CONSTRAINT product_prices_billing_period_check 
CHECK (billing_period IN ('one_time', 'monthly', 'annual', 'lifetime'));

COMMIT;

-- Verify the changes
SELECT 'membership_prices billing periods:' as info;
SELECT DISTINCT billing_period FROM membership_prices;

SELECT 'product_prices billing periods:' as info;
SELECT DISTINCT billing_period FROM product_prices;

SELECT 'purchases billing periods:' as info;
SELECT DISTINCT billing_period FROM purchases;

