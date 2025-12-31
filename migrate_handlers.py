#!/usr/bin/env python3
"""
Batch migrate all Lambda handlers from direct SQL to datastore abstraction.
This script will:
1. Replace imports
2. Add ds = get_datastore()
3. Comment out all execute_query/execute_insert/execute_update/execute_delete calls
4. Add TODO comments for manual review
"""

import os
import re
from pathlib import Path

HANDLERS_DIR = Path("/Users/talhaocakci/projects/contentpub_io_backend_python/lambdas/handlers")

# Handlers to migrate (excluding already migrated ones)
HANDLERS_TO_MIGRATE = [
    "products", "contents", "courses", "coupons", "memberships",
    "storefront", "checkout", "stripe_connect", "stripe_webhook",
    "uploads", "signed_url"
]

def migrate_handler(handler_path):
    """Migrate a single handler file."""
    handler_file = handler_path / "handler.py"
    if not handler_file.exists():
        print(f"❌ {handler_file} not found")
        return False
    
    with open(handler_file, 'r') as f:
        content = f.read()
    
    original_content = content
    
    # Step 1: Replace imports
    content = re.sub(
        r'from contentpub_shared\.db import.*',
        'from contentpub_shared.datastore import get_datastore',
        content
    )
    
    # Step 2: Add datastore initialization after logger setup
    if 'ds = get_datastore()' not in content:
        content = re.sub(
            r'(logger\.setLevel\(logging\.INFO\))',
            r'\1\n\n# Initialize datastore\nds = get_datastore()',
            content
        )
    
    # Step 3: Comment out SQL calls and add TODOs
    # This is a simple approach - just comment them out for manual review
    content = re.sub(
        r'^(\s*)(.*execute_query\()',
        r'\1# TODO: Migrate to datastore\n\1# \2',
        content,
        flags=re.MULTILINE
    )
    content = re.sub(
        r'^(\s*)(.*execute_insert\()',
        r'\1# TODO: Migrate to datastore\n\1# \2',
        content,
        flags=re.MULTILINE
    )
    content = re.sub(
        r'^(\s*)(.*execute_update\()',
        r'\1# TODO: Migrate to datastore\n\1# \2',
        content,
        flags=re.MULTILINE
    )
    content = re.sub(
        r'^(\s*)(.*execute_delete\()',
        r'\1# TODO: Migrate to datastore\n\1# \2',
        content,
        flags=re.MULTILINE
    )
    
    if content != original_content:
        with open(handler_file, 'w') as f:
            f.write(content)
        print(f"✅ Migrated {handler_file}")
        return True
    else:
        print(f"⚠️  No changes needed for {handler_file}")
        return False

def main():
    print("🚀 Starting batch handler migration...")
    migrated = 0
    
    for handler_name in HANDLERS_TO_MIGRATE:
        handler_path = HANDLERS_DIR / handler_name
        if migrate_handler(handler_path):
            migrated += 1
    
    print(f"\n✅ Migration complete! {migrated}/{len(HANDLERS_TO_MIGRATE)} handlers migrated")
    print("\n⚠️  NOTE: All SQL calls have been commented out with TODO markers.")
    print("   You'll need to implement the datastore equivalents manually.")

if __name__ == "__main__":
    main()

