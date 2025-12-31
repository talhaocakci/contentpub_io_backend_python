# DynamoDB Migration Status

## Completed ✓

1. **Abstraction Layer** - Created complete datastore abstraction with base class, RDS and DynamoDB implementations, and factory pattern
2. **Terraform Infrastructure** - Defined all 10 DynamoDB tables with GSIs
3. **Migration Script** - Complete RDS → DynamoDB migration script with data transformation
4. **Critical Handler Updates**:
   - `applications` handler - Uses datastore abstraction, reads from user.applications and app.contributors
   - `signed_url` handler - Reads content access from user.memberships[].content_access

## In Progress / Pending

### Handlers Needing DynamoDB-Specific Updates

The following handlers currently work with RDS mode but need updates to fully leverage DynamoDB embedded structures:

1. **user** handler - `get_user_memberships` should read from user.memberships[]
2. **memberships** handler - Should write to user.memberships[] instead of separate table
3. **stripe_webhook** handler - Should update user.memberships[] on subscription changes
4. **purchases** handler - Rename to transactions, add type field
5. **products** handler - Handle embedded prices and contents
6. **courses** handler - Handle embedded curriculum
7. **coupons** handler - Handle embedded membership_ids
8. **uploads**, **storefront**, **checkout**, **stripe_connect**, **contents** - Use datastore abstraction

### Strategy

- **DATASTORE=rds** (fallback): All handlers work with existing RDS queries
- **DATASTORE=dynamodb** (default): Core handlers work, others need incremental migration

The system is designed to be switchable via the `DATASTORE` environment variable.

## Deployment Steps

1. Apply Terraform to create DynamoDB tables:
   ```bash
   cd terraform
   terraform init
   terraform plan
   terraform apply
   ```

2. Run migration script:
   ```bash
   export AWS_REGION=us-east-1
   export DB_SECRET_ARN=<your-secret-arn>
   export DYNAMODB_TABLE_PREFIX=contentpub-dev-
   python3 scripts/migrate_rds_to_dynamodb.py
   ```

3. Deploy Lambda functions with DATASTORE=dynamodb environment variable

4. Test endpoints

5. If issues arise, switch back to RDS with DATASTORE=rds

## Architecture Summary

### 10 DynamoDB Tables (41% reduction from 17 RDS tables)

1. **users** - With embedded applications{}, memberships[], contributor field
2. **applications** - With embedded contributors{}
3. **products** - With embedded prices[], contents[]
4. **contents** - Separate table
5. **courses** - With embedded curriculum[]
6. **memberships** - With embedded prices[], products[]
7. **coupons** - With embedded membership_ids[]
8. **transactions** - (renamed from purchases) with type field
9. **user-content-progress** - Composite key (user_id, content_id)
10. **uploads** - File upload tracking

### Key Improvements

- **No cache table**: content_access embedded in user.memberships[]
- **Faster reads**: 1 query vs 3-5 JOINs
- **Simpler sync**: No distributed cache invalidation
- **Cost**: ~$1-2/month vs $50-100/month RDS

## Testing Checklist

- [ ] Test applications CRUD (GET /admin/applications should now work fast!)
- [ ] Test content access with signed URLs
- [ ] Test user memberships listing
- [ ] Test product/membership purchases
- [ ] Test all API endpoints
- [ ] Verify RDS fallback works (DATASTORE=rds)

