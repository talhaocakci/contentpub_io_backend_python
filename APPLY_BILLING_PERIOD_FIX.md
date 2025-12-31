# Apply Billing Period Standardization

## What Changed

All references to `"yearly"` have been replaced with `"annual"` across the entire codebase for consistency.

## Files Updated

- ✅ `lambdas/shared_code/contentpub_shared/stripe_utils.py` - Changed "yearly" to "annual"
- ✅ `lambdas/handlers/stripe_webhook/handler.py` - Changed "yearly" to "annual"
- ✅ `lambdas/handlers/purchases/handler.py` - Changed "yearly" to "annual"
- ✅ `lambdas/handlers/memberships/handler.py` - Already converts "yearly" to "annual" for backward compatibility
- ✅ `database/migrations/001_initial_schema.sql` - Updated constraints to use "annual"
- ✅ `database/migrations/002_seed_data.sql` - Updated seed data to use "annual"
- ✅ `database/migrations/017_standardize_billing_period.sql` - New migration to update existing data
- ✅ `lambdas/handlers/migrate/handler.py` - Updated schema definitions
- ✅ `AWS_INFRASTRUCTURE.md` - Updated documentation

## Lambdas Deployed

✅ All affected lambdas have been redeployed with the updated code.

## Database Migration Required

Run the following SQL against your database to update existing data:

```sql
-- Get database endpoint
cd /Users/talhaocakci/projects/contentpub_io_backend_python/terraform
DB_HOST=$(terraform output -raw aurora_proxy_endpoint)
echo "Database host: $DB_HOST"

-- Then connect and run:
psql -h $DB_HOST -U postgres -d contentpub

-- In psql, run:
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

-- Verify
SELECT DISTINCT billing_period FROM membership_prices;
SELECT DISTINCT billing_period FROM product_prices;
```

## Backward Compatibility

The `memberships` handler still accepts `"yearly"` from the frontend and automatically converts it to `"annual"` before saving to the database. This ensures backward compatibility if the frontend is not updated immediately.

## What to Do Next

1. Apply the database migration (SQL above)
2. Update your frontend to send `"annual"` instead of `"yearly"`
3. Test the checkout flow with the coupon

The checkout should now work correctly with `billing_period: "annual"`.

