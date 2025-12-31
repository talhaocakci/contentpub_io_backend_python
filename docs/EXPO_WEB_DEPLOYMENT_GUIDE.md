# Expo Web Deployment Guide

Complete guide to deploy your Expo/React Native web app to AWS S3 + CloudFront with automated GitHub Actions deployment.

## Architecture Overview

```
[GitHub Repo] → [GitHub Actions] → [S3 Bucket] → [CloudFront CDN] → [https://app.yourdomain.com]
       ↓              ↓                                   ↑
    [OIDC] ← [Assume IAM Role]                   [ACM Certificate]
                                                  [Route53 DNS]
```

### Why OIDC?

This setup uses **OpenID Connect (OIDC)** for authentication instead of long-lived AWS access keys:

✅ **More Secure:** No credentials stored in GitHub - temporary credentials generated per workflow run
✅ **Best Practice:** Recommended by both AWS and GitHub
✅ **Automatic Rotation:** Credentials expire automatically (no key rotation needed)
✅ **Audit Trail:** Better tracking in AWS CloudTrail
✅ **Scope Limited:** Can restrict to specific branches/repos

## Prerequisites

- ✅ Expo app with web support (runs with `npx expo start --web`)
- ✅ Separate GitHub repository for your Expo app
- ✅ AWS account (same account as your backend)
- ✅ Custom domain name
- ✅ Access to domain's DNS settings

## Step 1: Update Terraform Configuration

### 1.1 Configure Your Domain, Bucket, and GitHub Repository

Create `terraform/terraform.tfvars` (or copy from the example):

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
```

Then edit `terraform/terraform.tfvars`:

```hcl
# Replace with your actual domain
expo_web_domain = "app.yourdomain.com"

# Replace with your desired S3 bucket name (must be globally unique)
expo_web_bucket_name = "myapp-expo-web"

# Replace with your GitHub repository (format: OWNER/REPO)
github_repo = "yourorg/expo-app"
```

**Note:** S3 bucket names must be globally unique across all AWS accounts. Use a descriptive name like `yourcompany-expo-web-prod`.

**Why `terraform.tfvars` and not `secrets.tfvars`?** These values are not secrets and are environment-specific configurations. Only actual secrets (like Stripe keys) go in `secrets.tfvars`.

### 1.2 Apply Terraform

```bash
cd terraform
terraform init  # If first time
terraform apply -var-file="secrets.tfvars"
```

This will create:
- S3 bucket for hosting
- CloudFront distribution
- ACM SSL certificate
- OIDC provider for GitHub Actions
- IAM role for GitHub Actions (no long-lived keys!)

**Expected output:**
```
Apply complete! Resources: X added, 0 changed, 0 destroyed.

Outputs:
expo_web_bucket_name = "contentpub-expo-web-dev"
expo_web_cloudfront_id = "E1234567890ABC"
expo_web_cloudfront_domain = "d111111abcdef8.cloudfront.net"
expo_web_domain = "app.yourdomain.com"
expo_web_url = "https://app.yourdomain.com"
github_actions_role_arn = "arn:aws:iam::123456789012:role/contentpub-github-actions-expo-role"
```

### 1.3 Retrieve GitHub Actions Configuration

```bash
# Get IAM role ARN for GitHub Actions OIDC
terraform output github_actions_role_arn

# Get deployment info
terraform output expo_web_bucket_name
terraform output expo_web_cloudfront_id
terraform output expo_web_cloudfront_domain
```

**IMPORTANT:** Save these values - you'll need them for GitHub Secrets!

**Security Note:** With OIDC, GitHub Actions temporarily assumes the IAM role without needing long-lived access keys. This is more secure and follows AWS best practices.

## Step 2: Configure DNS

### 2.1 Validate ACM Certificate

After Terraform creates the ACM certificate, it needs DNS validation:

1. **Get validation records:**
   ```bash
   # In AWS Console: ACM → Certificates → Select your certificate → View details
   # Or via CLI:
   aws acm describe-certificate --certificate-arn <arn> --region us-east-1
   ```

2. **Add CNAME records to your DNS:**
   - **Type:** CNAME
   - **Name:** `_abc123.app.yourdomain.com` (from ACM)
   - **Value:** `_xyz456.acm-validations.aws.` (from ACM)

3. **Wait for validation** (5-30 minutes)
   - Check status in AWS Console or run:
     ```bash
     aws acm describe-certificate --certificate-arn <arn> --region us-east-1 | grep Status
     ```
   - Status should change from `PENDING_VALIDATION` to `ISSUED`

### 2.2 Point Domain to CloudFront

Add a CNAME record for your app domain:

- **Type:** CNAME
- **Name:** `app` (or your subdomain)
- **Value:** `<cloudfront_domain>` (from terraform output)
- **TTL:** 300

**Example for different DNS providers:**

**Route53:**
```bash
# If using Route53, Terraform can do this automatically
# Add to terraform/frontend.tf:
resource "aws_route53_record" "expo_web" {
  zone_id = "<your-hosted-zone-id>"
  name    = var.expo_web_domain
  type    = "A"
  
  alias {
    name                   = aws_cloudfront_distribution.expo_web.domain_name
    zone_id                = aws_cloudfront_distribution.expo_web.hosted_zone_id
    evaluate_target_health = false
  }
}
```

**Cloudflare / Other DNS:**
- Add CNAME record manually in your DNS provider's dashboard

## Step 3: Configure GitHub Secrets (Expo Repository)

In your **Expo repository** (not this backend repo):

1. Go to: **Settings** → **Secrets and variables** → **Actions**
2. Click **New repository secret**
3. Add the following secrets:

| Secret Name | Value | Where to Get It |
|------------|-------|-----------------|
| `AWS_ROLE_ARN` | `arn:aws:iam::123...` | `terraform output github_actions_role_arn` |
| `S3_BUCKET_NAME` | `contentpub-expo-web-dev` | `terraform output expo_web_bucket_name` |
| `CLOUDFRONT_DISTRIBUTION_ID` | `E1234567890ABC` | `terraform output expo_web_cloudfront_id` |
| `CUSTOM_DOMAIN` | `app.yourdomain.com` | Your domain |
| `API_URL` | `https://o1zz34mm18.execute-api.us-east-1.amazonaws.com/v1` | Your backend API URL |

**Note:** No AWS access keys needed! OIDC provides secure, temporary credentials.

## Step 4: Add GitHub Actions Workflow (Expo Repository)

In your **Expo repository**, create the workflow file:

**File:** `.github/workflows/deploy.yml`

Copy the contents from: [`docs/expo-github-workflow.yml`](./expo-github-workflow.yml)

Or run:
```bash
# In your Expo repo
mkdir -p .github/workflows
curl -o .github/workflows/deploy.yml https://raw.githubusercontent.com/YOUR_USERNAME/contentpub_io_backend_python/main/docs/expo-github-workflow.yml
```

## Step 5: Configure Expo App

### 5.1 Update app.json

Ensure your Expo app is configured for web:

```json
{
  "expo": {
    "name": "Your App",
    "slug": "your-app",
    "web": {
      "bundler": "metro",
      "output": "static",
      "favicon": "./assets/favicon.png"
    }
  }
}
```

### 5.2 Environment Variables

If your app needs environment variables:

**File:** `app.config.js` (in Expo repo)

```javascript
export default {
  expo: {
    // ... other config
    extra: {
      apiUrl: process.env.EXPO_PUBLIC_API_URL || 'http://localhost:3000'
    }
  }
};
```

Access in your app:
```javascript
import Constants from 'expo-constants';
const API_URL = Constants.expoConfig.extra.apiUrl;
```

## Step 6: Test Deployment

### 6.1 Commit and Push

```bash
cd /path/to/your/expo/repo
git add .github/workflows/deploy.yml
git commit -m "Add automated deployment workflow"
git push origin main
```

### 6.2 Monitor Deployment

1. Go to your Expo repo on GitHub
2. Click **Actions** tab
3. Watch the workflow run
4. Check for any errors

### 6.3 Verify Deployment

Once successful:
1. Visit: `https://app.yourdomain.com`
2. Check that your app loads
3. Test navigation and API calls

## Troubleshooting

### ACM Certificate Stuck in Pending

**Problem:** Certificate validation taking too long

**Solution:**
1. Verify DNS records are correct
2. Check DNS propagation: `dig _abc123.app.yourdomain.com`
3. Wait up to 30 minutes for DNS to propagate

### 403 Forbidden on CloudFront

**Problem:** Can't access the app

**Solutions:**
1. Check CloudFront distribution status (must be "Deployed")
2. Verify S3 bucket policy allows CloudFront OAI
3. Check CloudFront error pages are configured
4. Wait 5-10 minutes for distribution to fully deploy

### Build Fails in GitHub Actions

**Problem:** `npx expo export:web` fails

**Solutions:**
1. Test locally: `npx expo export:web`
2. Check Node.js version matches (18)
3. Verify all dependencies are in `package.json`
4. Check GitHub Actions logs for specific error

### API Calls Failing

**Problem:** App loads but API requests fail

**Solutions:**
1. Check `API_URL` secret is correct
2. Verify CORS is enabled on backend
3. Check browser console for errors
4. Test API directly: `curl <API_URL>/health`

### DNS Not Resolving

**Problem:** Domain doesn't point to CloudFront

**Solutions:**
1. Check CNAME record: `dig app.yourdomain.com`
2. Verify CloudFront domain matches
3. Wait for DNS propagation (up to 48 hours, usually 5-10 minutes)
4. Clear browser DNS cache

## Updating Your App

### Deploy New Version

Simply push to main branch:
```bash
git add .
git commit -m "Update feature"
git push origin main
```

GitHub Actions will automatically:
1. Build the app
2. Upload to S3
3. Invalidate CloudFront cache
4. Your app updates in ~2 minutes

### Rollback to Previous Version

S3 versioning is enabled:
```bash
# List versions
aws s3api list-object-versions --bucket <bucket-name> --prefix index.html

# Restore a version
aws s3api copy-object \
  --bucket <bucket-name> \
  --copy-source <bucket-name>/index.html?versionId=<version-id> \
  --key index.html

# Invalidate CloudFront
aws cloudfront create-invalidation \
  --distribution-id <distribution-id> \
  --paths "/*"
```

## Cost Optimization

### Current Setup Costs

**Monthly estimates (for small app):**
- S3 storage: $0.023/GB (~$0.50 for 20GB)
- S3 requests: $0.0004/1000 (~$0.10 for 250K requests)
- CloudFront: $0.085/GB (~$2 for 25GB transfer)
- ACM Certificate: **Free**
- Route53 (if used): $0.50/hosted zone

**Total: ~$5-20/month** (depending on traffic)

### Reduce Costs

1. **Enable CloudFront compression** (already configured)
2. **Optimize assets:**
   ```bash
   # Add to your build process
   npm install --save-dev imagemin-cli
   imagemin assets/**/*.{jpg,png} --out-dir=optimized
   ```
3. **Use smaller CloudFront price class** (already using PriceClass_100)

## Security Best Practices

✅ **Implemented:**
- S3 bucket not publicly accessible
- CloudFront enforces HTTPS
- OIDC authentication (no long-lived credentials!)
- IAM role has minimal permissions
- GitHub Actions uses temporary credentials
- Secrets stored in GitHub encrypted secrets

🔒 **Additional recommendations:**
- Enable CloudFront logging for security monitoring
- Set up AWS CloudWatch alarms for unusual traffic
- Use AWS WAF for DDoS protection (optional, extra cost)
- Restrict IAM role to specific branches (already configured for main/production)

## Monitoring

### CloudFront Metrics

View in AWS Console: CloudFront → Distributions → Metrics

Key metrics:
- **Requests:** Number of requests
- **Bytes Downloaded:** Data transfer
- **Error Rate:** 4xx/5xx errors
- **Cache Hit Rate:** Should be >80%

### Enable Logging

Add to `terraform/frontend.tf`:

```hcl
resource "aws_s3_bucket" "cloudfront_logs" {
  bucket = "${var.project_name}-cloudfront-logs-${var.environment}"
}

# Update CloudFront distribution
logging_config {
  bucket = aws_s3_bucket.cloudfront_logs.bucket_domain_name
  prefix = "cloudfront/"
}
```

## Next Steps

- ✅ Deploy your Expo app to production
- 🔄 Set up staging environment (optional)
- 📊 Add monitoring and alerts
- 🚀 Configure preview deployments for PRs
- 🔐 Add authentication to your app

## Support

If you encounter issues:
1. Check [Troubleshooting](#troubleshooting) section
2. Review GitHub Actions logs
3. Check AWS CloudWatch logs
4. Verify all secrets are correctly set

---

**Last Updated:** December 2025

