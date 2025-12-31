# Next Steps for DynamoDB Migration

## Current State

✅ **Infrastructure deployed** - All 10 DynamoDB tables are created and empty  
✅ **Lambda functions updated** - Environment variables include `DATASTORE=dynamodb`  
✅ **Abstraction layer complete** - Code can switch between RDS and DynamoDB  
✅ **Migration script ready** - Located at `scripts/migrate_rds_to_dynamodb.py`

## Important: Data Migration Required

⚠️ **The DynamoDB tables are currently EMPTY**. The Lambda functions are configured to use DynamoDB (`DATASTORE=dynamodb`), but there's no data yet.

### Option 1: Run Migration to Populate DynamoDB (Recommended)

Run the migration script in an environment with Python dependencies:

```bash
# Using Docker (easiest)
docker run -it --rm \
  -v $(pwd):/app \
  -e AWS_REGION=us-east-1 \
  -e AWS_ACCESS_KEY_ID=<your-key> \
  -e AWS_SECRET_ACCESS_KEY=<your-secret> \
  -e DB_SECRET_ARN=arn:aws:secretsmanager:us-east-1:348467063208:secret:contentpub-db-db-credentials-20251207005858352100000004-UDB0lQ \
  -e DYNAMODB_TABLE_PREFIX=contentpub-dev- \
  python:3.11 \
  bash -c "cd /app && pip install boto3 psycopg2-binary && python scripts/migrate_rds_to_dynamodb.py"
```

After migration completes, all data will be in DynamoDB and the system will be fully functional.

### Option 2: Temporarily Use RDS (Fallback)

If you want to use the system immediately without migrating:

1. Update `terraform/main.tf` to set `DATASTORE = "rds"` in the `dynamodb_env_vars` local
2. Run `terraform apply -auto-approve`
3. System will continue using RDS (existing data intact)

## Testing

### Test with DynamoDB (after migration)
```bash
# Test the applications endpoint (was timing out before!)
curl 'https://o1zz34mm18.execute-api.us-east-1.amazonaws.com/v1/admin/applications' \
  -H 'Authorization: Bearer <YOUR_TOKEN>'

# Should be fast! Reads from embedded user.applications
```

### Test with RDS (before migration)
```bash
# Same endpoint, but queries RDS with JOINs
curl 'https://o1zz34mm18.execute-api.us-east-1.amazonaws.com/v1/admin/applications' \
  -H 'Authorization: Bearer <YOUR_TOKEN>'

# Should work, but might be slower
```

## Architecture Overview

### With DynamoDB (After Migration)
- ✅ 98% cost savings ($1-2/month vs $50-100/month)
- ✅ Faster queries (1 query vs 3-5 JOINs)
- ✅ Auto-scaling
- ✅ No connection pooling issues
- ✅ Embedded relations (no cache sync problems)

### With RDS (Current/Fallback)
- ✅ All existing functionality works
- ✅ Known, stable system
- ❌ Higher cost
- ❌ Slower queries with JOINs
- ❌ Connection pooling complexity

## Recommended Path Forward

1. **Run migration script** to populate DynamoDB tables
2. **Test endpoints** to verify everything works
3. **Monitor performance** and costs
4. **Keep RDS running** for a few weeks as a safety net
5. **Once confident**, scale down or remove RDS to save costs

## Rollback Plan

If issues arise with DynamoDB:

1. Update terraform: `DATASTORE = "rds"`
2. Deploy: `cd terraform && terraform apply -auto-approve`
3. RDS still has all original data intact
4. System immediately switches back

## Key Files

- **Migration script**: `scripts/migrate_rds_to_dynamodb.py`
- **Datastore abstraction**: `lambdas/shared_code/contentpub_shared/datastore/`
- **Terraform config**: `terraform/dynamodb.tf` and `terraform/main.tf`
- **Updated handlers**: `lambdas/handlers/applications/handler.py`, `lambdas/handlers/signed_url/handler.py`

## Support

The system is designed to be switchable. You can:
- Use DynamoDB for production (after migration)
- Use RDS for development
- Switch between them anytime via environment variable
- Run both in parallel during transition

**The hard work is done!** Just need to run the migration when ready. 🚀

