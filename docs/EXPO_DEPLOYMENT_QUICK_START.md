# Expo Web Deployment - Quick Start

Fast track guide to deploy your Expo web app to AWS.

## 🚀 Quick Setup (10 minutes)

### 1. Configure Domain, Bucket & GitHub Repo (1 min)

Create/edit `terraform/terraform.tfvars`:
```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars  # If first time
```

Edit the values:
```hcl
expo_web_domain = "app.yourdomain.com"        # ← Your custom domain
expo_web_bucket_name = "myapp-expo-web"       # ← Your S3 bucket name (globally unique)
github_repo = "yourorg/expo-app"              # ← Your GitHub repo (OWNER/REPO)
```

### 2. Deploy Infrastructure (2 min)

```bash
cd terraform
terraform apply -var-file="secrets.tfvars"  # Loads both terraform.tfvars (auto) and secrets.tfvars
```

Save these outputs:
```bash
# Copy these values - you'll need them!
terraform output github_actions_role_arn
terraform output expo_web_bucket_name
terraform output expo_web_cloudfront_id
```

### 3. Configure DNS (2 min)

**A. Validate ACM Certificate:**

1. AWS Console → ACM → Find your certificate
2. Copy the CNAME record details
3. Add CNAME to your DNS provider:
   - Name: `_abc123.app.yourdomain.com`
   - Value: `_xyz456.acm-validations.aws.`
4. Wait 5-15 minutes for validation

**B. Point Domain to CloudFront:**

Add CNAME record to your DNS:
- Name: `app`
- Type: `CNAME`
- Value: `<from terraform output expo_web_cloudfront_domain>`

### 4. Setup GitHub Actions (3 min)

**In your Expo repository:**

**A. Add Secrets** (Settings → Secrets → Actions):

```
AWS_ROLE_ARN=<from terraform output github_actions_role_arn>
S3_BUCKET_NAME=<from terraform output expo_web_bucket_name>
CLOUDFRONT_DISTRIBUTION_ID=<from terraform output expo_web_cloudfront_id>
CUSTOM_DOMAIN=app.yourdomain.com
API_URL=https://your-api-url.com/v1
```

**B. Add Workflow File:**

Create `.github/workflows/deploy.yml`:

```bash
# Copy the workflow file
cp /path/to/backend/docs/expo-github-workflow.yml .github/workflows/deploy.yml
```

Or manually copy contents from `docs/expo-github-workflow.yml`

### 5. Deploy! (2 min)

```bash
git add .github/workflows/deploy.yml
git commit -m "Add deployment workflow"
git push origin main
```

Watch deployment in GitHub → Actions tab

### 6. Verify ✅

Visit: `https://app.yourdomain.com`

---

## 📋 Checklist

- [ ] Updated `expo_web_domain`, `expo_web_bucket_name`, and `github_repo` in `terraform.tfvars`
- [ ] Ran `terraform apply`
- [ ] Saved all terraform outputs
- [ ] Added ACM validation CNAME to DNS
- [ ] Waited for ACM certificate to validate
- [ ] Added app domain CNAME to DNS
- [ ] Added 5 secrets to GitHub Actions (OIDC - no AWS keys!)
- [ ] Created `.github/workflows/deploy.yml` in Expo repo
- [ ] Pushed to main branch
- [ ] Verified deployment in GitHub Actions
- [ ] Tested app at custom domain

---

## 🆘 Common Issues

**"Certificate pending"**
→ Wait 10-30 min for DNS propagation, check DNS records

**"403 Forbidden"**
→ Wait 5-10 min for CloudFront to deploy

**"Build failed"**
→ Test locally: `npx expo export:web`

**"API not working"**
→ Check CORS on backend, verify API_URL secret

---

## 📖 Full Guide

See [EXPO_WEB_DEPLOYMENT_GUIDE.md](./EXPO_WEB_DEPLOYMENT_GUIDE.md) for detailed instructions, troubleshooting, and advanced configuration.

---

**Ready to deploy?** Start with step 1! 🚀

