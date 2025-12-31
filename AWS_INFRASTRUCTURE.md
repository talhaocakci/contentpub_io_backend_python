# ContentPub AWS Infrastructure Documentation

## 🏗️ Architecture Overview

ContentPub is a **serverless content publishing platform** built on AWS, designed for scalability, cost-efficiency, and security. The infrastructure follows AWS Well-Architected Framework principles with a modern serverless-first approach.

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              INTERNET / CLIENTS                                  │
│                     (Web Browsers, Mobile Apps, APIs)                            │
└─────────────────────────────────────┬───────────────────────────────────────────┘
                                      │
                    ┌─────────────────┴─────────────────┐
                    │                                   │
           ┌────────▼────────┐              ┌──────────▼──────────┐
           │   API Gateway   │              │    Amazon Cognito    │
           │   REST + HTTP   │◄────────────►│    (Authentication)  │
           │    APIs (v1)    │   JWT Auth   │    User Pool + Apps  │
           └────────┬────────┘              └──────────────────────┘
                    │
    ┌───────────────┼───────────────┬───────────────────────────────┐
    │               │               │                               │
    ▼               ▼               ▼                               ▼
┌────────┐    ┌────────┐    ┌────────────┐                   ┌──────────┐
│Products│    │Courses │    │  Contents  │       ...         │  User    │
│ Lambda │    │ Lambda │    │   Lambda   │                   │  Lambda  │
└───┬────┘    └───┬────┘    └─────┬──────┘                   └────┬─────┘
    │             │               │                                │
    │    ┌────────┴───────────────┴───────────────────────────────┘
    │    │
    │    │  ┌───────────────────────────────────────────────────────┐
    └────┼──┤              SHARED LAMBDA LAYER                      │
         │  │      (psycopg2, boto3, shared utilities)              │
         │  └───────────────────────────────────────────────────────┘
         │
         │                    VPC (10.0.0.0/16)
         │  ┌─────────────────────────────────────────────────────────────┐
         │  │  ┌──────────────────┐       ┌──────────────────────────┐   │
         │  │  │  Public Subnets  │       │     Private Subnets      │   │
         │  │  │  (NAT Gateway)   │       │  (Lambda, Aurora, RDS)   │   │
         │  │  └────────┬─────────┘       └───────────┬──────────────┘   │
         │  │           │                             │                   │
         │  │           │                   ┌─────────▼─────────┐         │
         │  │           │                   │    RDS Proxy      │         │
         │  │           │                   │ (Connection Pool) │         │
         │  │           │                   └─────────┬─────────┘         │
         │  │           │                             │                   │
         │  │           │                   ┌─────────▼─────────┐         │
         │  │           │                   │ Aurora Serverless │         │
         │  │           │                   │   v2 PostgreSQL   │         │
         │  │           │                   │   (0.5-4 ACUs)    │         │
         │  │           │                   └───────────────────┘         │
         │  │           │                                                 │
         │  │  VPC Endpoints: S3, Secrets Manager                        │
         │  └─────────────────────────────────────────────────────────────┘
         │
    ┌────┴────────────────────────────────────────┐
    │                 Amazon S3                    │
    │  ┌──────────────┐    ┌──────────────────┐   │
    │  │ Public Bucket│    │  Private Bucket  │   │
    │  │  (assets)    │    │ (signed URLs)    │   │
    │  └──────────────┘    └──────────────────┘   │
    └─────────────────────────────────────────────┘
```

---

## 🔐 Authentication & Authorization

### Amazon Cognito User Pool

Amazon Cognito handles all user authentication and identity management for ContentPub.

| Component | Description |
|-----------|-------------|
| **User Pool** | `contentpub-users` - Central identity store |
| **Web Client** | Public client for browser-based SPAs (no secret) |
| **Mobile Client** | Public client for iOS/Android apps (no secret) |

#### Features Enabled:
- ✅ Email-based username (login with email)
- ✅ Auto-verified email addresses
- ✅ Password policy (8+ chars, mixed case, numbers, symbols)
- ✅ Optional MFA with TOTP authenticator apps
- ✅ Account recovery via verified email/phone
- ✅ Prevent user existence errors (security best practice)

#### Authentication Flows:
```python
# Supported auth flows for Web Client
- ALLOW_USER_SRP_AUTH        # Secure Remote Password (recommended)
- ALLOW_REFRESH_TOKEN_AUTH   # Token refresh
- ALLOW_USER_PASSWORD_AUTH   # Direct password auth

# Additional for Mobile Client
- ALLOW_CUSTOM_AUTH          # Custom authentication challenges
```

#### Token Configuration:

| Token Type | Web Client | Mobile Client |
|------------|------------|---------------|
| Access Token | 1 hour | 1 hour |
| ID Token | 1 hour | 1 hour |
| Refresh Token | 30 days | 90 days |

#### JWT Integration with API Gateway:
```hcl
# REST API uses Cognito Authorizer
enable_cognito_auth   = true
cognito_user_pool_arn = module.cognito.user_pool_arn

# HTTP API uses JWT Authorizer
enable_jwt_auth = true
jwt_issuer      = "https://${module.cognito.user_pool_endpoint}"
jwt_audience    = [web_client_id, mobile_client_id]
```

---

## 🌐 API Gateway

ContentPub provides **two API Gateway types** for different use cases:

### REST API Gateway (v1)

Full-featured REST API with advanced routing capabilities.

| Feature | Value |
|---------|-------|
| **Type** | REST API |
| **Stage** | `v1` |
| **Authorization** | Cognito User Pool Authorizer |

#### Route Structure:

```
/products          # Public CRUD routes (GET public, others auth required)
/courses           # Public CRUD routes
/contents          # Public CRUD routes
/memberships       # Public CRUD routes
/coupons/{code}    # Public coupon validation
/signed-url        # Authenticated utility route

/user/purchases    # User's own purchases
/user/memberships  # User's active memberships
/user/access/{id}  # Check content access
/user/progress     # Learning progress tracking

/admin/*           # Full CRUD for all resources (admin only)
```

### HTTP API Gateway (v2)

Lower latency, lower cost API for high-throughput scenarios.

| Feature | Value |
|---------|-------|
| **Type** | HTTP API |
| **Stage** | `v1` |
| **Authorization** | JWT Authorizer |

#### Key Differences:

| Feature | REST API | HTTP API |
|---------|----------|----------|
| Latency | ~29ms | ~10ms |
| Cost | $3.50/million | $1.00/million |
| Auth | Cognito Authorizer | JWT Authorizer |
| Request Validation | Yes | No |
| Usage Plans | Yes | No |

---

## ⚡ AWS Lambda Functions

All Lambda functions share common characteristics:

| Setting | Value |
|---------|-------|
| **Runtime** | Python 3.11 |
| **Memory** | 256 MB |
| **Timeout** | 30 seconds (5 min for migrations) |
| **VPC** | Private subnets (for DB access) |
| **Layer** | Shared dependencies layer |

### Lambda Functions Overview

| Function | Description | Endpoints |
|----------|-------------|-----------|
| `products` | Product catalog management | CRUD /products |
| `courses` | Online courses management | CRUD /courses |
| `contents` | Content items (files, videos, text) | CRUD /contents |
| `memberships` | Subscription plans | CRUD /memberships |
| `coupons` | Discount codes | CRUD /coupons |
| `purchases` | Transaction records | GET purchases |
| `user` | User-specific operations | Access, progress, memberships |
| `applications` | Multi-tenant app management | CRUD /admin/applications |
| `uploads` | S3 multipart uploads | Upload management |
| `signed_url` | Generate S3 signed URLs | GET /signed-url |
| `migrate` | Database migrations | Manual invocation |

### Lambda Handler Pattern

Each Lambda follows a consistent handler pattern:

```python
def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Main Lambda handler - routes based on HTTP method."""
    
    http_method = event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method")
    path_params = event.get("pathParameters") or {}
    
    if http_method == "GET":
        if path_params.get("id"):
            return get_item(event, path_params["id"])
        return list_items(event)
    elif http_method == "POST":
        return create_item(event)
    elif http_method == "PUT":
        return update_item(event, path_params["id"])
    elif http_method == "DELETE":
        return delete_item(event, path_params["id"])
```

### Shared Lambda Layer

The shared layer contains:

```
layer.zip
└── python/
    ├── psycopg2/          # PostgreSQL adapter
    ├── boto3/             # AWS SDK
    └── shared utilities    # DB, auth, response helpers
```

**Layer ARN Output:** `module.lambda_layer.layer_arn`

### Environment Variables

All database-accessing Lambdas receive:

```hcl
environment_variables = {
  ENVIRONMENT       = "dev"
  DB_SECRET_ARN     = "arn:aws:secretsmanager:..."
  DB_PROXY_ENDPOINT = "proxy.proxy-xxx.us-east-1.rds.amazonaws.com"
}
```

---

## 🗄️ Database: Aurora Serverless v2 PostgreSQL

### Cluster Configuration

| Setting | Value |
|---------|-------|
| **Engine** | Aurora PostgreSQL 15 |
| **Mode** | Serverless v2 |
| **Min Capacity** | 0.5 ACU (~1 GB RAM) |
| **Max Capacity** | 4 ACU (~8 GB RAM) |
| **Storage** | Auto-scaling, encrypted |
| **Endpoint** | Writer endpoint (single AZ) |

### Database Schema

The database supports a complete content publishing platform:

```sql
-- Core Entities
users                  -- Platform users (synced with Cognito)
admins                 -- Admin privileges per user
applications           -- Multi-tenant applications

-- Product Catalog
products               -- Sellable products
product_prices         -- Pricing tiers (one-time, monthly, annual, lifetime)
product_contents       -- Products contain multiple contents

-- Content Management
contents               -- Base content (course, file, video, audio, text, url)
courses                -- Extended course data
course_curriculum      -- Ordered lessons within courses

-- Subscriptions
memberships            -- Subscription plans
membership_prices      -- Membership pricing tiers
membership_products    -- Products included in memberships
user_memberships       -- Active user subscriptions

-- Commerce
coupons                -- Discount codes (percentage or fixed)
purchases              -- Transaction records

-- Progress Tracking
user_content_progress  -- Track user progress per content
```

### RDS Proxy

RDS Proxy provides connection pooling for Lambda functions:

| Setting | Value |
|---------|-------|
| **Engine Family** | PostgreSQL |
| **Auth** | Secrets Manager |
| **TLS** | Required |
| **Idle Timeout** | 30 minutes |
| **Max Connections** | 100% |

**Why RDS Proxy?**
- Lambda functions create new connections per invocation
- Without proxy: connection exhaustion under load
- With proxy: connections are pooled and reused

```python
# Lambda connects via proxy endpoint
proxy_endpoint = os.environ.get("DB_PROXY_ENDPOINT")
conn = psycopg2.connect(host=proxy_endpoint, ...)
```

### Secrets Management

Database credentials are stored in AWS Secrets Manager:

```json
{
  "username": "postgres",
  "password": "auto-generated-32-chars",
  "host": "cluster-endpoint.region.rds.amazonaws.com",
  "port": 5432,
  "dbname": "contentpub",
  "engine": "postgresql"
}
```

Lambda retrieves credentials at runtime:
```python
def get_db_credentials():
    client = boto3.client("secretsmanager")
    response = client.get_secret_value(SecretId=os.environ["DB_SECRET_ARN"])
    return json.loads(response["SecretString"])
```

---

## 🌐 VPC Networking

### VPC Architecture

| Component | CIDR / Details |
|-----------|----------------|
| **VPC** | 10.0.0.0/16 |
| **Public Subnets** | 10.0.0.0/20, 10.0.16.0/20 (2 AZs) |
| **Private Subnets** | 10.0.32.0/20, 10.0.48.0/20 (2 AZs) |
| **NAT Gateway** | Single NAT for cost efficiency |
| **Internet Gateway** | Outbound from public subnets |

### Network Flow

```
Internet
    │
    ▼
┌─────────────────┐
│ Internet Gateway│
└────────┬────────┘
         │
         ▼
┌─────────────────────────────────────────────────┐
│           PUBLIC SUBNETS (10.0.0.0/20)          │
│  ┌─────────────┐                                │
│  │ NAT Gateway │◄── Elastic IP                  │
│  └──────┬──────┘                                │
└─────────┼───────────────────────────────────────┘
          │
          ▼
┌─────────────────────────────────────────────────┐
│         PRIVATE SUBNETS (10.0.32.0/20)          │
│                                                  │
│  ┌──────────────┐  ┌──────────────────────────┐ │
│  │   Lambda     │──│    RDS Proxy             │ │
│  │  Functions   │  │ (Connection Pooling)     │ │
│  └──────────────┘  └───────────┬──────────────┘ │
│                                │                │
│                    ┌───────────▼──────────────┐ │
│                    │   Aurora PostgreSQL      │ │
│                    │   (Serverless v2)        │ │
│                    └──────────────────────────┘ │
└─────────────────────────────────────────────────┘
```

### VPC Endpoints

VPC Endpoints reduce data transfer costs and improve security:

| Endpoint | Type | Purpose |
|----------|------|---------|
| **S3** | Gateway | S3 access without NAT |
| **Secrets Manager** | Interface | DB credentials without NAT |

```hcl
# S3 Gateway Endpoint (free)
resource "aws_vpc_endpoint" "s3" {
  vpc_id       = aws_vpc.main.id
  service_name = "com.amazonaws.us-east-1.s3"
}

# Secrets Manager Interface Endpoint (private DNS)
resource "aws_vpc_endpoint" "secretsmanager" {
  vpc_id              = aws_vpc.main.id
  service_name        = "com.amazonaws.us-east-1.secretsmanager"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
}
```

### Security Groups

| Security Group | Purpose | Inbound | Outbound |
|----------------|---------|---------|----------|
| `lambda-db-sg` | Lambda to DB | - | All (0.0.0.0/0) |
| `aurora-sg` | Aurora cluster | 5432 from Lambda SG | All |
| `rds-proxy-sg` | RDS Proxy | 5432 from Lambda SG | 5432 to Aurora SG |
| `vpc-endpoints-sg` | VPC Endpoints | 443 from VPC CIDR | All |

---

## 📦 Amazon S3 Storage

### Bucket Architecture

| Bucket | Purpose | Access |
|--------|---------|--------|
| `{name}-public` | Public assets (thumbnails, previews) | Public read |
| `{name}-private` | Protected content (courses, files) | Signed URLs only |

### Public Bucket Configuration

```hcl
module "s3_public" {
  bucket_name       = "${var.s3_bucket_name}-public"
  enable_versioning = true
  
  # Allow public access
  block_public_acls       = false
  block_public_policy     = false
  
  cors_rules = [{
    allowed_methods = ["GET", "PUT", "POST", "HEAD"]
    allowed_origins = ["*"]
    allowed_headers = ["*"]
  }]
}
```

### Private Bucket Configuration

```hcl
module "s3_private" {
  bucket_name       = "${var.s3_bucket_name}-private"
  enable_versioning = true
  
  # Block all public access
  block_public_acls       = true
  block_public_policy     = true
  restrict_public_buckets = true
}
```

### Signed URL Generation

Private content is accessed via pre-signed URLs:

```python
# Lambda generates signed URLs for authenticated users
def generate_signed_url(bucket, key, expiry=3600):
    s3_client = boto3.client('s3')
    return s3_client.generate_presigned_url(
        'get_object',
        Params={'Bucket': bucket, 'Key': key},
        ExpiresIn=expiry
    )
```

### Multipart Upload Support

Large file uploads are handled via multipart upload API:

| Operation | Endpoint | Description |
|-----------|----------|-------------|
| Initiate | `POST /admin/uploads` | Start multipart upload |
| Get Part URL | `GET /admin/uploads/{id}` | Get signed URL for part |
| Complete | `PUT /admin/uploads/{id}` | Complete upload |
| Abort | `DELETE /admin/uploads/{id}` | Cancel upload |

---

## 🔧 Infrastructure as Code (Terraform)

### Module Structure

```
terraform/
├── main.tf              # Root orchestration
├── variables.tf         # Input variables
├── outputs.tf           # Output values
├── providers.tf         # AWS provider config
├── backend.tf           # State backend (S3)
└── modules/
    ├── vpc/             # VPC, subnets, NAT, endpoints
    ├── aurora/          # Aurora Serverless v2 + RDS Proxy
    ├── cognito/         # User pool + clients
    ├── lambda/          # Lambda function template
    ├── lambda_layer/    # Shared dependencies layer
    ├── api_gateway_rest/# REST API Gateway
    ├── api_gateway_http/# HTTP API Gateway
    └── s3/              # S3 bucket template
```

### Key Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `aws_region` | us-east-1 | AWS deployment region |
| `project_name` | contentpub | Resource naming prefix |
| `environment` | dev | Environment (dev/staging/prod) |
| `vpc_cidr` | 10.0.0.0/16 | VPC CIDR block |
| `aurora_min_capacity` | 0.5 | Minimum ACUs |
| `aurora_max_capacity` | 4 | Maximum ACUs |
| `create_rds_proxy` | true | Enable RDS Proxy |
| `enable_nat_gateway` | true | Enable NAT for private subnets |

### Deployment Commands

```bash
# Initialize Terraform
cd terraform
terraform init

# Plan changes
terraform plan -out=plan.out

# Apply infrastructure
terraform apply plan.out

# Destroy (with caution!)
terraform destroy
```

---

## 📊 Outputs Reference

After deployment, these outputs are available:

### API Endpoints
```hcl
output "rest_api_endpoint"  # REST API URL
output "http_api_endpoint"  # HTTP API URL
```

### Cognito
```hcl
output "cognito_user_pool_id"        # User Pool ID
output "cognito_web_client_id"       # Web app client ID
output "cognito_mobile_client_id"    # Mobile app client ID
output "cognito_user_pool_endpoint"  # Cognito endpoint URL
```

### Database
```hcl
output "aurora_cluster_endpoint"      # Writer endpoint
output "aurora_proxy_endpoint"        # RDS Proxy endpoint (use this!)
output "aurora_credentials_secret_arn"# Secrets Manager ARN
```

### S3
```hcl
output "s3_public_bucket_name"   # Public bucket name
output "s3_private_bucket_name"  # Private bucket name
```

### VPC
```hcl
output "vpc_id"              # VPC ID
output "private_subnet_ids"  # Private subnet IDs
output "public_subnet_ids"   # Public subnet IDs
```

---

## 💰 Cost Optimization

### Serverless Cost Model

| Service | Billing Model | Optimization |
|---------|---------------|--------------|
| **Lambda** | Per invocation + duration | 256MB optimal for I/O-bound |
| **Aurora** | Per ACU-hour | Scales to 0.5 ACU when idle |
| **API Gateway** | Per request | HTTP API 70% cheaper |
| **NAT Gateway** | Per hour + data | Single NAT for non-prod |
| **S3** | Storage + requests | Lifecycle policies |

### Estimated Monthly Costs (Low Traffic)

| Service | Estimated Cost |
|---------|----------------|
| Aurora Serverless (0.5 ACU avg) | ~$43/month |
| RDS Proxy | ~$22/month |
| NAT Gateway | ~$32/month |
| Lambda (100K invocations) | ~$0.20/month |
| API Gateway HTTP (100K requests) | ~$0.10/month |
| S3 (10 GB) | ~$0.23/month |
| Secrets Manager | ~$0.40/month |
| **Total** | **~$100/month** |

### Cost Saving Tips

1. **Use HTTP API** instead of REST API for 70% savings
2. **Single NAT Gateway** for non-production environments
3. **VPC Endpoints** reduce NAT data transfer costs
4. **Aurora Serverless v2** scales down during low traffic
5. **Reserved Capacity** for predictable workloads

---

## 🔒 Security Best Practices

### Defense in Depth

1. **Network Level**
   - Private subnets for databases and Lambda
   - Security groups with least privilege
   - VPC endpoints for AWS service access

2. **Authentication**
   - Cognito JWT tokens for all authenticated routes
   - Token validation at API Gateway
   - User pool password policies

3. **Authorization**
   - Application-scoped data access
   - Admin-only routes protected
   - Multi-tenant isolation via `application_id`

4. **Data Protection**
   - Aurora storage encryption (AES-256)
   - Secrets in AWS Secrets Manager
   - S3 bucket policies
   - Private content via signed URLs

5. **Audit & Monitoring**
   - CloudWatch Logs for all Lambda functions
   - Aurora query logging enabled
   - API Gateway access logs

---

## 🚀 Deployment Checklist

### Pre-Deployment

- [ ] Configure `terraform.tfvars` with unique S3 bucket name
- [ ] Build Lambda layer: `./scripts/build_layer.sh shared_deps`
- [ ] Build handlers: `./scripts/build_all_handlers.sh`
- [ ] Review `terraform plan` output

### Post-Deployment

- [ ] Run database migrations: Invoke `migrate` Lambda
- [ ] Verify API endpoints via outputs
- [ ] Create first Cognito user
- [ ] Test API authentication flow
- [ ] Configure CORS for your frontend domain

### Production Considerations

- [ ] Enable Aurora deletion protection
- [ ] Configure S3 lifecycle policies
- [ ] Set up CloudWatch alarms
- [ ] Enable API Gateway access logging
- [ ] Review IAM policies for least privilege
- [ ] Enable WAF for API Gateway (optional)

---

## 📚 Additional Resources

- [AWS Lambda Documentation](https://docs.aws.amazon.com/lambda/)
- [Aurora Serverless v2 Guide](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-serverless-v2.html)
- [Amazon Cognito Developer Guide](https://docs.aws.amazon.com/cognito/)
- [API Gateway REST vs HTTP APIs](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-vs-rest.html)
- [Terraform AWS Provider](https://registry.terraform.io/providers/hashicorp/aws/latest)

---

*Generated for ContentPub Backend Infrastructure - Powered by AWS Serverless*

