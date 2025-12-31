#!/bin/bash

# Script to run a specific migration file against the RDS database
# Usage: ./scripts/run_migration.sh <migration_file>

set -e

MIGRATION_FILE="$1"

if [ -z "$MIGRATION_FILE" ]; then
    echo "Usage: $0 <migration_file>"
    echo "Example: $0 database/migrations/011_user_memberships_cancel_pending.sql"
    exit 1
fi

if [ ! -f "$MIGRATION_FILE" ]; then
    echo "Error: Migration file not found: $MIGRATION_FILE"
    exit 1
fi

echo "Running migration: $MIGRATION_FILE"

# Get RDS endpoint from Terraform output or environment
DB_HOST="${DB_HOST:-$(cd terraform && terraform output -raw rds_proxy_endpoint 2>/dev/null || terraform output -raw aurora_endpoint 2>/dev/null)}"
DB_NAME="${DB_NAME:-contentpub}"
DB_USER="${DB_USER:-postgres}"

if [ -z "$DB_HOST" ]; then
    echo "Error: Could not determine database host"
    echo "Please set DB_HOST environment variable or ensure Terraform outputs are available"
    exit 1
fi

# Prompt for password if not set
if [ -z "$DB_PASSWORD" ]; then
    echo -n "Enter database password: "
    read -s DB_PASSWORD
    echo
fi

# Run the migration
PGPASSWORD="$DB_PASSWORD" psql -h "$DB_HOST" -U "$DB_USER" -d "$DB_NAME" -f "$MIGRATION_FILE"

echo "Migration completed successfully!"

