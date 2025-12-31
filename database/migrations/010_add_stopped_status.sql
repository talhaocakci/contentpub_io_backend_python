-- Migration 010: Add 'stopped' status for canceled subscriptions

-- Update status check constraint to include 'stopped'
ALTER TABLE purchases DROP CONSTRAINT IF EXISTS purchases_status_check;
ALTER TABLE purchases ADD CONSTRAINT purchases_status_check 
    CHECK (status IN ('pending', 'completed', 'failed', 'refunded', 'cancelled', 'past_due', 'cancel_pending', 'stopped'));

COMMENT ON COLUMN purchases.status IS 'Purchase status: pending (initial), completed (active), failed (payment failed), refunded (money returned), cancelled (subscription deleted immediately), past_due (payment failed but not cancelled), cancel_pending (scheduled to cancel at period end), stopped (subscription ended after cancellation)';

