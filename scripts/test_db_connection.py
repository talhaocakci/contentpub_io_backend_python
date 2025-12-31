#!/usr/bin/env python3
"""
Test database connectivity from Lambda perspective.
This script helps diagnose RDS Proxy and database connection issues.
"""

import sys
import os
import time
import json

# Add Lambda handlers path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../lambdas/handlers'))

from contentpub_shared.db import get_db_connection, execute_query

def test_connection():
    """Test basic database connection."""
    print("=" * 60)
    print("DATABASE CONNECTION TEST")
    print("=" * 60)
    
    # Check environment variables
    print("\n1. Environment Variables:")
    print(f"   DB_SECRET_ARN: {os.environ.get('DB_SECRET_ARN', 'NOT SET')}")
    print(f"   DB_PROXY_ENDPOINT: {os.environ.get('DB_PROXY_ENDPOINT', 'NOT SET')}")
    
    # Test connection
    print("\n2. Testing Connection...")
    start = time.time()
    try:
        conn = get_db_connection()
        elapsed = time.time() - start
        print(f"   ✓ Connection established in {elapsed:.2f}s")
        
        # Test simple query
        print("\n3. Testing Simple Query...")
        start = time.time()
        with conn.cursor() as cur:
            cur.execute("SELECT 1 as test")
            result = cur.fetchone()
            elapsed = time.time() - start
            print(f"   ✓ Query executed in {elapsed:.2f}s")
            print(f"   Result: {result}")
        
        # Test database query
        print("\n4. Testing Database Query...")
        start = time.time()
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) as count FROM applications")
            result = cur.fetchone()
            elapsed = time.time() - start
            print(f"   ✓ Query executed in {elapsed:.2f}s")
            print(f"   Applications count: {result[0]}")
        
        conn.close()
        print("\n✓ All tests passed!")
        return True
        
    except Exception as e:
        elapsed = time.time() - start
        print(f"\n   ✗ Failed after {elapsed:.2f}s")
        print(f"   Error: {str(e)}")
        print(f"   Type: {type(e).__name__}")
        import traceback
        traceback.print_exc()
        return False

def test_execute_query():
    """Test using the execute_query helper."""
    print("\n" + "=" * 60)
    print("EXECUTE_QUERY HELPER TEST")
    print("=" * 60)
    
    try:
        print("\n1. Testing execute_query...")
        start = time.time()
        results = execute_query("SELECT COUNT(*) as count FROM applications")
        elapsed = time.time() - start
        
        print(f"   ✓ Query executed in {elapsed:.2f}s")
        print(f"   Results: {results}")
        return True
        
    except Exception as e:
        elapsed = time.time() - start
        print(f"\n   ✗ Failed after {elapsed:.2f}s")
        print(f"   Error: {str(e)}")
        return False

if __name__ == "__main__":
    # Run tests
    success = test_connection()
    if success:
        test_execute_query()
    
    sys.exit(0 if success else 1)

