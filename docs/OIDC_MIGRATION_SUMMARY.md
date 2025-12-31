# OIDC Migration Summary

## What Changed

Migrated from IAM User with access keys to OpenID Connect (OIDC) for GitHub Actions authentication.

## Security Benefits

| Before (Access Keys) | After (OIDC) |
|---------------------|--------------|
| Long-lived credentials | Temporary credentials (expire per run) |
| Stored in GitHub Secrets | No credentials stored |
| Manual key rotation needed | Automatic rotation |
| Risk of credential leakage | No credentials to leak |
| Limited audit trail | Full CloudTrail integration |

## Files Modified

### Terraform Files

1. **`terraform/github_actions_user.tf`**
   - ❌ Removed: IAM user + access keys
   - ✅ Added: OIDC provider + IAM role
   - Resource changes:
     - `aws_iam_user.github_actions_expo` → Deleted
     - `aws_iam_access_key.github_actions_expo` → Deleted
     - `aws_iam_user_policy.github_actions_expo` → Deleted
     - `aws_iam_openid_connect_provider.github_actions` → Created
     - `aws_iam_role.github_actions_expo` → Created
     - `aws_iam_role_policy.github_actions_expo_deploy` → Created

2. **`terraform/variables.tf`**
   - Added: `github_repo` variable

3. **`terraform/secrets.tfvars`**
   - Added: `github_repo = "yourorg/expo-app"`

4. **`terraform/providers.tf`**
   - No changes (already has us-east-1 provider)

### GitHub Actions Workflow

**`docs/expo-github-workflow.yml`**

**Before:**
```yaml
- name: Configure AWS credentials
  uses: aws-actions/configure-aws-credentials@v4
  with:
    aws-access-key-id: ${{ secrets.AWS_ACCESS_KEY_ID }}
    aws-secret-access-key: ${{ secrets.AWS_SECRET_ACCESS_KEY }}
    aws-region: us-east-1
```

**After:**
```yaml
# Required for OIDC
permissions:
  id-token: write
  contents: read

# ...

- name: Configure AWS credentials via OIDC
  uses: aws-actions/configure-aws-credentials@v4
  with:
    role-to-assume: ${{ secrets.AWS_ROLE_ARN }}
    aws-region: us-east-1
```

### GitHub Secrets Changes

**Before (6 secrets):**
- `AWS_ACCESS_KEY_ID`
- `AWS_SECRET_ACCESS_KEY`
- `S3_BUCKET_NAME`
- `CLOUDFRONT_DISTRIBUTION_ID`
- `CUSTOM_DOMAIN`
- `API_URL`

**After (5 secrets):**
- `AWS_ROLE_ARN` (replaces both key secrets)
- `S3_BUCKET_NAME`
- `CLOUDFRONT_DISTRIBUTION_ID`
- `CUSTOM_DOMAIN`
- `API_URL`

## Migration Steps

### For New Deployments

1. Configure `terraform.tfvars`:
   ```hcl
   expo_web_domain = "app.yourdomain.com"
   expo_web_bucket_name = "myapp-expo-web"
   github_repo = "yourorg/expo-app"
   ```

2. Apply Terraform:
   ```bash
   cd terraform
   terraform apply -var-file="secrets.tfvars"
   ```

3. Get the IAM role ARN:
   ```bash
   terraform output github_actions_role_arn
   ```

4. Add GitHub Secrets (see quick start guide)

5. Deploy workflow file to Expo repo

### For Existing Deployments (Migrating from Access Keys)

If you previously deployed with access keys:

1. **Update Terraform configuration:**
   ```bash
   cd terraform
   # Edit terraform.tfvars to add github_repo, expo_web_domain, expo_web_bucket_name
   terraform apply -var-file="secrets.tfvars"
   ```

2. **Update GitHub Secrets in Expo repo:**
   - Delete: `AWS_ACCESS_KEY_ID`
   - Delete: `AWS_SECRET_ACCESS_KEY`
   - Add: `AWS_ROLE_ARN` (from `terraform output github_actions_role_arn`)

3. **Update `.github/workflows/deploy.yml`:**
   - Copy new workflow from `docs/expo-github-workflow.yml`

4. **Test deployment:**
   ```bash
   git commit -m "Migrate to OIDC authentication"
   git push origin main
   ```

5. **Verify in GitHub Actions:**
   - Check workflow runs successfully
   - Verify AWS credentials are assumed via OIDC

6. **Clean up (optional):**
   - The old IAM user and access keys will be automatically removed by Terraform

## OIDC Provider Details

**Provider URL:** `https://token.actions.githubusercontent.com`

**Thumbprints:** (GitHub's current OIDC thumbprints)
- `6938fd4d98bab03faadb97b34396831e3780aea1`
- `1c58a3a8518e8759bf075b76b750d4f2df264fcd`

**Trust Policy:**
- Audience: `sts.amazonaws.com`
- Subject: `repo:OWNER/REPO:*` (restricts to your specific repository)

## Troubleshooting

### Error: "Not authorized to perform sts:AssumeRoleWithWebIdentity"

**Cause:** GitHub repo doesn't match the configured `github_repo` variable

**Solution:**
1. Check `terraform/terraform.tfvars` - ensure `github_repo` matches your actual repo
2. Format must be: `"owner/repo"` (no `https://`, no `.git`)
3. Re-apply Terraform if changed

### Error: "Workflow permissions are insufficient"

**Cause:** GitHub Actions doesn't have permission to request OIDC token

**Solution:**
1. Go to Expo repo → Settings → Actions → General
2. Under "Workflow permissions":
   - Enable "Read and write permissions"
3. Ensure workflow has:
   ```yaml
   permissions:
     id-token: write
     contents: read
   ```

### Error: "An error occurred (AccessDenied) when calling the PutObject operation"

**Cause:** IAM role policy doesn't allow S3 operations

**Solution:**
1. Verify role ARN in GitHub secret matches Terraform output
2. Check IAM role has the deployment policy attached:
   ```bash
   aws iam get-role-policy \
     --role-name contentpub-github-actions-expo-role \
     --policy-name ExpoWebDeploymentPolicy
   ```

## Testing OIDC Setup

**Verify OIDC provider exists:**
```bash
aws iam list-open-id-connect-providers
```

**Verify IAM role trust policy:**
```bash
aws iam get-role --role-name contentpub-github-actions-expo-role
```

**Test from GitHub Actions:**
1. Push a commit to main branch
2. Go to Actions tab
3. Watch "Configure AWS credentials via OIDC" step
4. Should see: "Assuming role: arn:aws:iam::..."

## References

- [GitHub OIDC Documentation](https://docs.github.com/en/actions/deployment/security-hardening-your-deployments/configuring-openid-connect-in-amazon-web-services)
- [AWS IAM OIDC Identity Providers](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_oidc.html)
- [aws-actions/configure-aws-credentials](https://github.com/aws-actions/configure-aws-credentials#assuming-a-role)

---

**Migration Date:** December 2025  
**Status:** ✅ Complete

