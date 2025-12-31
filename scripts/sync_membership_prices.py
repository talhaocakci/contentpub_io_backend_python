#!/usr/bin/env python3
"""
Script to sync membership prices to Stripe after billing period changes.
Run this after updating from "yearly" to "annual".
"""

import os
import sys
import psycopg2
from psycopg2.extras import RealDictCursor

# Add the shared code to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../lambdas/shared_code'))

from contentpub_shared.stripe_utils import sync_membership_to_stripe

def main():
    # Get database connection details
    db_host = os.environ.get('DB_HOST')
    db_name = os.environ.get('DB_NAME', 'contentpub')
    db_user = os.environ.get('DB_USER', 'postgres')
    db_password = os.environ.get('DB_PASSWORD')
    
    if not db_host:
        print("Error: DB_HOST environment variable not set")
        print("Usage: DB_HOST=<host> DB_PASSWORD=<password> python scripts/sync_membership_prices.py <membership_id>")
        sys.exit(1)
    
    if not db_password:
        print("Error: DB_PASSWORD environment variable not set")
        sys.exit(1)
    
    membership_id = sys.argv[1] if len(sys.argv) > 1 else None
    
    if not membership_id:
        print("Usage: DB_HOST=<host> DB_PASSWORD=<password> python scripts/sync_membership_prices.py <membership_id>")
        sys.exit(1)
    
    # Connect to database
    conn = psycopg2.connect(
        host=db_host,
        database=db_name,
        user=db_user,
        password=db_password,
        cursor_factory=RealDictCursor
    )
    
    try:
        with conn.cursor() as cur:
            # Get membership details
            cur.execute("""
                SELECT m.id, m.application_id, m.name, m.stripe_product_id, m.status,
                       a.stripe_account_id, a.stripe_onboarding_complete, a.stripe_mode
                FROM memberships m
                JOIN applications a ON a.id = m.application_id
                WHERE m.id = %s
            """, (membership_id,))
            
            membership = cur.fetchone()
            
            if not membership:
                print(f"Error: Membership {membership_id} not found")
                sys.exit(1)
            
            print(f"Found membership: {membership['name']}")
            print(f"Status: {membership['status']}")
            print(f"Stripe Product ID: {membership['stripe_product_id']}")
            print(f"Application Stripe Mode: {membership['stripe_mode']}")
            
            # Get prices
            cur.execute("""
                SELECT id, name, amount, currency, billing_period, trial_period_days, stripe_price_id
                FROM membership_prices
                WHERE membership_id = %s AND status = 'active'
                ORDER BY billing_period
            """, (membership_id,))
            
            prices = cur.fetchall()
            
            print(f"\nFound {len(prices)} prices:")
            for price in prices:
                print(f"  - {price['billing_period']}: ${price['amount']} (Stripe: {price['stripe_price_id'] or 'NOT SYNCED'})")
            
            if membership['status'] != 'published':
                print(f"\nWarning: Membership is not published. Stripe sync may not work.")
            
            # Sync to Stripe
            print(f"\nSyncing to Stripe...")
            
            result = sync_membership_to_stripe(
                membership_id=str(membership['id']),
                application_id=str(membership['application_id'])
            )
            
            print(f"\nSync completed!")
            print(f"Result: {result}")
            
            # Check updated prices
            cur.execute("""
                SELECT id, billing_period, stripe_price_id
                FROM membership_prices
                WHERE membership_id = %s AND status = 'active'
                ORDER BY billing_period
            """, (membership_id,))
            
            updated_prices = cur.fetchall()
            
            print(f"\nUpdated prices:")
            for price in updated_prices:
                status = "✓ SYNCED" if price['stripe_price_id'] else "✗ NOT SYNCED"
                print(f"  - {price['billing_period']}: {status} ({price['stripe_price_id'] or 'N/A'})")
        
        conn.commit()
        
    except Exception as e:
        print(f"\nError: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    finally:
        conn.close()

if __name__ == '__main__':
    main()

