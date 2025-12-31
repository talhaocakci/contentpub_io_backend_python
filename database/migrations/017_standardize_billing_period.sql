-- Standardize billing period terminology from 'yearly' to 'annual'
-- This ensures consistency between membership_prices, product_prices, coupons, and purchases

-- Update membership_prices: yearly -> annual
UPDATE membership_prices SET billing_period = 'annual' WHERE billing_period = 'yearly';

-- Update product_prices: yearly -> annual
UPDATE product_prices SET billing_period = 'annual' WHERE billing_period = 'yearly';

-- Update purchases: yearly -> annual (if any exist)
UPDATE purchases SET billing_period = 'annual' WHERE billing_period = 'yearly';

-- Update membership_prices constraint to accept 'annual' instead of 'yearly'
ALTER TABLE membership_prices DROP CONSTRAINT IF EXISTS membership_prices_billing_period_check;
ALTER TABLE membership_prices ADD CONSTRAINT membership_prices_billing_period_check 
CHECK (billing_period IN ('monthly', 'annual', 'lifetime'));

-- Update product_prices constraint to accept 'annual' instead of 'yearly'
ALTER TABLE product_prices DROP CONSTRAINT IF EXISTS product_prices_billing_period_check;
ALTER TABLE product_prices ADD CONSTRAINT product_prices_billing_period_check 
CHECK (billing_period IN ('one_time', 'monthly', 'annual', 'lifetime'));

-- Add comment to clarify
COMMENT ON COLUMN membership_prices.billing_period IS 'Billing period: monthly, annual, or lifetime';
COMMENT ON COLUMN product_prices.billing_period IS 'Billing period: one_time, monthly, annual, or lifetime';
COMMENT ON COLUMN purchases.billing_period IS 'Billing period of the purchase';

