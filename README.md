# ContentPub Backend (Python)

AWS serverless backend infrastructure using Terraform and Python Lambda functions.

## Architecture

This project provides a modular Terraform infrastructure for deploying:

- **AWS Lambda Functions** - Python-based serverless compute
- **Lambda Layers** - Shared dependencies across functions
- **API Gateway (REST)** - RESTful API endpoints (v1)
- **API Gateway (HTTP)** - HTTP API endpoints (v2, lower cost)
- **Amazon S3** - Object storage with versioning and encryption
- **Amazon Cognito** - User authentication and authorization

## Project Structure

```
contentpub_io_backend_python/
├── terraform/                    # Infrastructure as Code
│   ├── main.tf                   # Root module configuration
│   ├── variables.tf              # Input variables
│   ├── outputs.tf                # Output values
│   ├── providers.tf              # Provider configuration
│   ├── backend.tf                # State backend (S3)
│   ├── terraform.tfvars.example  # Example variable values
│   └── modules/
│       ├── lambda/               # Lambda function module
│       ├── lambda_layer/         # Lambda Layer module
│       ├── api_gateway_rest/     # REST API Gateway module
│       ├── api_gateway_http/     # HTTP API Gateway module
│       ├── s3/                   # S3 bucket module
│       └── cognito/              # Cognito user pool module
├── lambdas/
│   ├── handlers/                 # Lambda function handlers
│   │   └── example_handler/      # Example function
│   └── layers/
│       └── shared_deps/          # Shared dependencies layer
├── scripts/
│   ├── build_layer.sh            # Build Lambda layer
│   └── build_all_handlers.sh     # Build all handlers
├── requirements.txt              # Development dependencies
└── README.md                     # This file
```

## Prerequisites

- [Terraform](https://www.terraform.io/downloads) >= 1.0
- [AWS CLI](https://aws.amazon.com/cli/) configured with credentials
- [Python](https://www.python.org/downloads/) >= 3.11
- [pip](https://pip.pypa.io/en/stable/installation/)

## Quick Start

### 1. Clone and Setup

```bash
cd contentpub_io_backend_python

# Install development dependencies
pip install -r requirements.txt
```

### 2. Build Lambda Layer

Before deploying, build the shared dependencies layer:

```bash
# Make build script executable
chmod +x scripts/build_layer.sh

# Build the layer
./scripts/build_layer.sh shared_deps
```

### 3. Configure Terraform

```bash
cd terraform

# Copy example variables file
cp terraform.tfvars.example terraform.tfvars

# Edit with your values
vim terraform.tfvars
```

**Required variables:**
- `aws_region` - AWS region for deployment
- `s3_bucket_name` - Globally unique S3 bucket name

### 4. Deploy Infrastructure

```bash
# Initialize Terraform
terraform init

# Preview changes
terraform plan

# Apply changes
terraform apply
```

### 5. Verify Deployment

After deployment, Terraform outputs important values:

```bash
terraform output
```

Example outputs:
- REST API endpoint URL
- HTTP API endpoint URL
- Cognito User Pool ID
- S3 Bucket name

## Terraform Modules

### Lambda Module

Creates Lambda functions with:
- IAM execution role
- CloudWatch Log Group
- VPC configuration (optional)
- Function URL (optional)

```hcl
module "my_function" {
  source = "./modules/lambda"

  function_name = "my-function"
  handler       = "handler.handler"
  runtime       = "python3.11"
  source_path   = "../lambdas/handlers/my_function"
  
  layers = [module.lambda_layer.layer_arn]
  
  environment_variables = {
    ENV_VAR = "value"
  }
}
```

### Lambda Layer Module

Creates shared dependency layers:

```hcl
module "lambda_layer" {
  source = "./modules/lambda_layer"

  layer_name          = "shared-deps"
  compatible_runtimes = ["python3.11"]
  source_path         = "../lambdas/layers/shared_deps/layer.zip"
}
```

### API Gateway REST Module

Creates REST API with Cognito authorization:

```hcl
module "api_gateway_rest" {
  source = "./modules/api_gateway_rest"

  api_name   = "my-api"
  stage_name = "v1"

  lambda_integrations = {
    "users" = {
      http_method          = "GET"
      resource_path        = "users"
      lambda_invoke_arn    = module.users_lambda.invoke_arn
      lambda_function_name = module.users_lambda.function_name
    }
  }

  enable_cognito_auth   = true
  cognito_user_pool_arn = module.cognito.user_pool_arn
}
```

### API Gateway HTTP Module

Creates HTTP API (lower latency, lower cost):

```hcl
module "api_gateway_http" {
  source = "./modules/api_gateway_http"

  api_name   = "my-api"
  stage_name = "v1"

  lambda_integrations = {
    "users" = {
      route_key            = "GET /users"
      lambda_invoke_arn    = module.users_lambda.invoke_arn
      lambda_function_name = module.users_lambda.function_name
    }
  }
}
```

### S3 Module

Creates S3 bucket with security best practices:

```hcl
module "s3" {
  source = "./modules/s3"

  bucket_name       = "my-bucket-unique-name"
  enable_versioning = true

  cors_rules = [
    {
      allowed_methods = ["GET", "PUT"]
      allowed_origins = ["https://example.com"]
      allowed_headers = ["*"]
    }
  ]
}
```

### Cognito Module

Creates user pool with app client:

```hcl
module "cognito" {
  source = "./modules/cognito"

  user_pool_name          = "my-users"
  password_minimum_length = 8
  mfa_configuration       = "OPTIONAL"

  callback_urls = ["https://example.com/callback"]
  logout_urls   = ["https://example.com/logout"]
}
```

## Adding New Lambda Functions

### 1. Create Handler

```bash
mkdir -p lambdas/handlers/my_function
```

Create `lambdas/handlers/my_function/handler.py`:

```python
import json

def handler(event, context):
    return {
        "statusCode": 200,
        "body": json.dumps({"message": "Hello!"})
    }
```

### 2. Add to Terraform

In `terraform/main.tf`:

```hcl
module "my_function" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-my-function"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  source_path   = "${path.root}/../lambdas/handlers/my_function"
  
  layers = [module.lambda_layer.layer_arn]
}
```

### 3. Add API Route (optional)

```hcl
# In api_gateway_rest or api_gateway_http module
lambda_integrations = {
  "my_function" = {
    route_key            = "GET /my-endpoint"
    lambda_invoke_arn    = module.my_function.invoke_arn
    lambda_function_name = module.my_function.function_name
  }
}
```

## Development

### Local Testing

```bash
# Install dev dependencies
pip install -r requirements.txt

# Run tests
pytest

# Run with coverage
pytest --cov=lambdas
```

### Code Quality

```bash
# Format code
black lambdas/
isort lambdas/

# Lint
flake8 lambdas/
pylint lambdas/

# Type checking
mypy lambdas/
```

## Remote State (Production)

For production, configure S3 backend in `terraform/backend.tf`:

```hcl
terraform {
  backend "s3" {
    bucket         = "your-terraform-state-bucket"
    key            = "contentpub/terraform.tfstate"
    region         = "us-east-1"
    encrypt        = true
    dynamodb_table = "terraform-state-lock"
  }
}
```

## Cleanup

To destroy all resources:

```bash
cd terraform
terraform destroy
```

## License

MIT License

