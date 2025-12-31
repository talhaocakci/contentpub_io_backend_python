# Root Terraform Module
# This file orchestrates all the infrastructure modules

locals {
  common_tags = {
    Project     = var.project_name
    Environment = var.environment
  }

  # DynamoDB-only env vars
  db_env_vars = {}

  # VPC kept for Lambdas (RDS removed)
  db_vpc_config = {
    subnet_ids         = module.vpc.private_subnet_ids
    security_group_ids = [aws_security_group.lambda_db.id]
  }

  # IAM policy for DynamoDB access - includes all 10 tables
  dynamodb_access_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:UpdateItem",
          "dynamodb:DeleteItem",
          "dynamodb:Query",
          "dynamodb:Scan",
          "dynamodb:BatchGetItem",
          "dynamodb:BatchWriteItem"
        ]
        Resource = [
          "${module.users_table.table_arn}",
          "${module.users_table.table_arn}/index/*",
          "${module.applications_table.table_arn}",
          "${module.applications_table.table_arn}/index/*",
          "${module.products_table.table_arn}",
          "${module.products_table.table_arn}/index/*",
          "${module.contents_table.table_arn}",
          "${module.contents_table.table_arn}/index/*",
          "${module.courses_table.table_arn}",
          "${module.courses_table.table_arn}/index/*",
          "${module.memberships_table.table_arn}",
          "${module.memberships_table.table_arn}/index/*",
          "${module.coupons_table.table_arn}",
          "${module.coupons_table.table_arn}/index/*",
          "${module.transactions_table.table_arn}",
          "${module.transactions_table.table_arn}/index/*",
          "${module.user_progress_table.table_arn}",
          "${module.user_progress_table.table_arn}/index/*",
          "${module.uploads_table.table_arn}",
          "${module.uploads_table.table_arn}/index/*"
        ]
      }
    ]
  })

  # Common DynamoDB environment variables
  dynamodb_env_vars = {
    DATASTORE              = "dynamodb"
    DYNAMODB_TABLE_PREFIX  = "${var.project_name}-${var.environment}-"
  }
}

# Lambda Layer for shared dependencies
module "lambda_layer" {
  source = "./modules/lambda_layer"

  layer_name          = "${var.project_name}-shared-deps"
  description         = "Shared Python dependencies for ${var.project_name}"
  compatible_runtimes = [var.lambda_runtime]
  source_path         = "${path.root}/../lambdas/layers/shared_deps/layer.zip"
}

# Signed URL Lambda Function
module "signed_url_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-signed-url"
  description   = "Generate signed URLs with DynamoDB content access validation"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 512 # Increased for DynamoDB reads
  timeout       = 30
  source_path   = "${path.root}/../lambdas/handlers/signed_url"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config # keep VPC if needed for private S3

  environment_variables = merge(local.db_env_vars, local.dynamodb_env_vars, {
    ENVIRONMENT       = var.environment
    PROJECT           = var.project_name
    PUBLIC_BUCKET     = module.s3_public.bucket_name
    PRIVATE_BUCKET    = module.s3_private.bucket_name
    SIGNED_URL_EXPIRY = var.signed_url_expiry_seconds
  })

  # IAM policy to allow S3 and DynamoDB access
  attach_additional_policy = true
  additional_policy        = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem",
          "dynamodb:Query",
          "dynamodb:Scan"
        ]
        Resource = [
          "${module.users_table.table_arn}",
          "${module.users_table.table_arn}/index/*",
          "${module.applications_table.table_arn}",
          "${module.applications_table.table_arn}/index/*",
          "${module.products_table.table_arn}",
          "${module.products_table.table_arn}/index/*",
          "${module.contents_table.table_arn}",
          "${module.contents_table.table_arn}/index/*",
          "${module.memberships_table.table_arn}",
          "${module.memberships_table.table_arn}/index/*"
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:PutObject",
          "s3:HeadObject"
        ]
        Resource = [
          "${module.s3_public.bucket_arn}/*",
          "${module.s3_private.bucket_arn}/*"
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "s3:ListBucket"
        ]
        Resource = [
          module.s3_public.bucket_arn,
          module.s3_private.bucket_arn
        ]
      }
    ]
  })

  tags = local.common_tags

  # Aurora removed
}

# ============================================================================
# CRUD API LAMBDA FUNCTIONS
# ============================================================================

# Products Lambda
module "products_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-products"
  description   = "Products CRUD API"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 256
  timeout       = 30
  source_path   = "${path.root}/../lambdas/handlers/products"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config

  environment_variables = merge(local.db_env_vars, local.dynamodb_env_vars, {
    ENVIRONMENT       = var.environment
    STRIPE_SECRET_KEY = var.stripe_secret_key
  })

  attach_additional_policy = true
  additional_policy        = local.combined_policy

  tags = local.common_tags
}

# Courses Lambda
module "courses_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-courses"
  description   = "Courses CRUD API"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 256
  timeout       = 30
  source_path   = "${path.root}/../lambdas/handlers/courses"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config

  environment_variables = merge(local.db_env_vars, local.dynamodb_env_vars, {
    ENVIRONMENT = var.environment
  })

  attach_additional_policy = true
  additional_policy        = local.combined_policy

  tags = local.common_tags

  # RDS removed
}

# Contents Lambda
module "contents_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-contents"
  description   = "Contents CRUD API"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 256
  timeout       = 30
  source_path   = "${path.root}/../lambdas/handlers/contents"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config

  environment_variables = merge(local.db_env_vars, local.dynamodb_env_vars, {
    ENVIRONMENT = var.environment
  })

  attach_additional_policy = true
  additional_policy        = local.combined_policy

  tags = local.common_tags

  # RDS removed
}

# Memberships Lambda
module "memberships_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-memberships"
  description   = "Memberships CRUD API - includes /user/memberships with DynamoDB caching"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 512 # Increased for DynamoDB writes
  timeout       = 30
  source_path   = "${path.root}/../lambdas/handlers/memberships"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config

  environment_variables = merge(local.db_env_vars, local.dynamodb_env_vars, {
    ENVIRONMENT       = var.environment
    STRIPE_SECRET_KEY = var.stripe_secret_key
  })

  attach_additional_policy = true
  additional_policy        = local.memberships_combined_policy

  tags = local.common_tags

  # RDS removed
}

locals {
  # Combined policy for Lambdas (DynamoDB only)
  combined_policy = jsonencode({
    Version = "2012-10-17"
    Statement = jsondecode(local.dynamodb_access_policy).Statement
  })
  
  memberships_combined_policy = local.combined_policy
  applications_combined_policy = local.combined_policy
}

# Coupons Lambda
module "coupons_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-coupons"
  description   = "Coupons CRUD API"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 256
  timeout       = 30
  source_path   = "${path.root}/../lambdas/handlers/coupons"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config

  environment_variables = merge(local.db_env_vars, local.dynamodb_env_vars, {
    ENVIRONMENT       = var.environment
    STRIPE_SECRET_KEY = var.stripe_secret_key
  })

  attach_additional_policy = true
  additional_policy        = local.combined_policy

  tags = local.common_tags

  # RDS removed
}

# Purchases Lambda
module "purchases_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-purchases"
  description   = "Purchases API"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 256
  timeout       = 30
  source_path   = "${path.root}/../lambdas/handlers/purchases"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config

  environment_variables = merge(local.db_env_vars, local.dynamodb_env_vars, {
    ENVIRONMENT       = var.environment
    STRIPE_SECRET_KEY = var.stripe_secret_key
  })

  attach_additional_policy = true
  additional_policy        = local.combined_policy

  tags = local.common_tags

  # RDS removed
}

# User Lambda
module "user_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-user"
  description   = "User-specific APIs"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 256
  timeout       = 30
  source_path   = "${path.root}/../lambdas/handlers/user"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config

  environment_variables = merge(local.db_env_vars, local.dynamodb_env_vars, {
    ENVIRONMENT       = var.environment
    STRIPE_SECRET_KEY = var.stripe_secret_key
  })

  attach_additional_policy = true
  additional_policy = local.dynamodb_access_policy

  tags = local.common_tags
}

# Applications Lambda
module "applications_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-applications"
  description   = "Applications management APIs"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 256
  timeout       = 30
  source_path   = "${path.root}/../lambdas/handlers/applications"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config

  environment_variables = merge(local.db_env_vars, local.dynamodb_env_vars, {
    ENVIRONMENT = var.environment
  })

  attach_additional_policy = true
  additional_policy        = local.applications_combined_policy

  tags = local.common_tags

  # RDS removed
}

# Uploads Lambda (S3 multipart upload management)
module "uploads_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-uploads"
  description   = "S3 multipart upload management API"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 256
  timeout       = 30
  source_path   = "${path.root}/../lambdas/handlers/uploads"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config

  environment_variables = merge(local.db_env_vars, local.dynamodb_env_vars, {
    ENVIRONMENT    = var.environment
    PUBLIC_BUCKET  = module.s3_public.bucket_name
    PRIVATE_BUCKET = module.s3_private.bucket_name
  })

  attach_additional_policy = true
  additional_policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      jsondecode(local.dynamodb_access_policy).Statement,
      [
      # S3 multipart upload permissions
      {
        Effect = "Allow"
        Action = [
          "s3:PutObject",
          "s3:GetObject",
          "s3:CreateMultipartUpload",
          "s3:UploadPart",
          "s3:CompleteMultipartUpload",
          "s3:AbortMultipartUpload",
          "s3:ListMultipartUploadParts",
          "s3:ListBucketMultipartUploads"
        ]
        Resource = [
          "${module.s3_public.bucket_arn}/*",
          "${module.s3_private.bucket_arn}/*"
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "s3:ListBucket",
          "s3:ListBucketMultipartUploads"
        ]
        Resource = [
          module.s3_public.bucket_arn,
          module.s3_private.bucket_arn
        ]
      }
    ]
    )
  })

  tags = local.common_tags

  # RDS removed
}

# Storefront Lambda (public API for storefront data)
module "storefront_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-storefront"
  description   = "Public storefront API - get app, products, memberships by slug"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 256
  timeout       = 30
  source_path   = "${path.root}/../lambdas/handlers/storefront"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config

  environment_variables = merge(local.db_env_vars, local.dynamodb_env_vars, {
    ENVIRONMENT = var.environment
  })

  attach_additional_policy = true
  additional_policy        = local.combined_policy

  tags = local.common_tags

  # RDS removed
}

# ============================================================================
# STRIPE LAMBDA FUNCTIONS
# ============================================================================

# Stripe Connect Lambda (onboarding for app owners)
module "stripe_connect_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-stripe-connect"
  description   = "Stripe Connect onboarding API"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 256
  timeout       = 30
  source_path   = "${path.root}/../lambdas/handlers/stripe_connect"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config

  environment_variables = merge(local.db_env_vars, local.dynamodb_env_vars, {
    ENVIRONMENT       = var.environment
    STRIPE_SECRET_KEY = var.stripe_secret_key
  })

  attach_additional_policy = true
  additional_policy        = local.combined_policy

  tags = local.common_tags

  # RDS removed
}

# Checkout Lambda (create Stripe Checkout sessions)
module "checkout_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-checkout"
  description   = "Stripe Checkout session API"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 256
  timeout       = 30
  source_path   = "${path.root}/../lambdas/handlers/checkout"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config

  environment_variables = merge(local.db_env_vars, local.dynamodb_env_vars, {
    ENVIRONMENT          = var.environment
    STRIPE_SECRET_KEY    = var.stripe_secret_key
    PLATFORM_FEE_PERCENT = var.stripe_platform_fee_percent
  })

  attach_additional_policy = true
  additional_policy        = local.combined_policy

  tags = local.common_tags

  # RDS removed
}

# Stripe Webhook Lambda (handle Stripe events)
module "stripe_webhook_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-stripe-webhook"
  description   = "Stripe webhook handler with DynamoDB cache invalidation"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 256
  timeout       = 30
  source_path   = "${path.root}/../lambdas/handlers/stripe_webhook"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config

  environment_variables = merge(local.db_env_vars, local.dynamodb_env_vars, {
    ENVIRONMENT           = var.environment
    STRIPE_SECRET_KEY     = var.stripe_secret_key
    STRIPE_WEBHOOK_SECRET = var.stripe_webhook_secret
  })

  attach_additional_policy = true
  additional_policy        = local.webhook_combined_policy

  tags = local.common_tags

  # RDS removed
}

locals {
  webhook_combined_policy = jsonencode({
    Version = "2012-10-17"
    Statement = jsondecode(local.dynamodb_access_policy).Statement
  })
}

# Pre Token Generation Lambda (Cognito trigger - lightweight, no DB access)
module "pre_token_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-pre-token"
  description   = "Cognito Pre Token Generation - placeholder for custom claims"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 128  # Minimal memory since no processing needed
  timeout       = 5    # Short timeout (Cognito has ~5s limit)
  source_path   = "${path.root}/../lambdas/handlers/pre_token"

  layers = [module.lambda_layer.layer_arn]
  # vpc_config removed - no database access needed

  environment_variables = {
    ENVIRONMENT = var.environment
  }

  # No additional policies needed

  tags = local.common_tags
}

# Permission for Cognito to invoke Pre Token Lambda
resource "aws_lambda_permission" "cognito_pre_token" {
  statement_id  = "AllowCognitoInvoke"
  action        = "lambda:InvokeFunction"
  function_name = module.pre_token_lambda.function_name
  principal     = "cognito-idp.amazonaws.com"
  source_arn    = module.cognito.user_pool_arn
}

# Lambda Warmer - Pings the Pre Token Lambda every 5 minutes to keep it warm (FREE)
# This reduces cold starts without provisioned concurrency cost
resource "aws_cloudwatch_event_rule" "pre_token_warmer" {
  name                = "${var.project_name}-pre-token-warmer"
  description         = "Keeps Pre Token Lambda warm to avoid cold start timeouts"
  schedule_expression = "rate(5 minutes)"

  tags = local.common_tags
}

resource "aws_cloudwatch_event_target" "pre_token_warmer" {
  rule      = aws_cloudwatch_event_rule.pre_token_warmer.name
  target_id = "PreTokenWarmer"
  arn       = module.pre_token_lambda.function_arn

  input = jsonencode({
    source    = "warmer"
    action    = "ping"
    timestamp = "$${aws:timestamp}"
  })
}

resource "aws_lambda_permission" "pre_token_warmer" {
  statement_id  = "AllowCloudWatchWarmer"
  action        = "lambda:InvokeFunction"
  function_name = module.pre_token_lambda.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.pre_token_warmer.arn
}

# ============================================================================
# S3 BUCKETS
# ============================================================================

# Public S3 Bucket (for publicly accessible content)
module "s3_public" {
  source = "./modules/s3"

  bucket_name       = "${var.s3_bucket_name}-public"
  enable_versioning = var.enable_s3_versioning

  # Allow public read access
  block_public_acls       = false
  block_public_policy     = false
  ignore_public_acls      = false
  restrict_public_buckets = false

  cors_rules = [
    {
      allowed_headers = ["*"]
      allowed_methods = ["GET", "PUT", "POST", "HEAD"]
      allowed_origins = ["*"]
      expose_headers  = ["ETag", "Content-Length", "x-amz-request-id", "x-amz-id-2"]
      max_age_seconds = 3600
    }
  ]

  tags = local.common_tags
}

# Public bucket policy for read access
resource "aws_s3_bucket_policy" "public_read" {
  bucket = module.s3_public.bucket_name

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "PublicReadGetObject"
        Effect    = "Allow"
        Principal = "*"
        Action    = "s3:GetObject"
        Resource  = "${module.s3_public.bucket_arn}/*"
      }
    ]
  })

  # Must wait for public access block to be disabled first
  depends_on = [module.s3_public]
}

# Private S3 Bucket (for authenticated access only)
module "s3_private" {
  source = "./modules/s3"

  bucket_name       = "${var.s3_bucket_name}-private"
  enable_versioning = var.enable_s3_versioning

  # Block all public access (default, but explicit)
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true

  cors_rules = [
    {
      allowed_headers = ["*"]
      allowed_methods = ["GET", "PUT", "POST", "DELETE", "HEAD"]
      allowed_origins = ["*"]
      expose_headers  = ["ETag", "Content-Length", "x-amz-request-id", "x-amz-id-2"]
      max_age_seconds = 3600
    }
  ]

  tags = local.common_tags
}

# ============================================================================
# COGNITO
# ============================================================================

# Cognito User Pool
module "cognito" {
  source = "./modules/cognito"

  user_pool_name          = var.cognito_user_pool_name
  password_minimum_length = var.cognito_password_minimum_length

  # Pre Token Generation Lambda trigger (adds purchases to JWT)
  pre_token_generation_lambda_arn = module.pre_token_lambda.function_arn

  tags = local.common_tags

  depends_on = [module.pre_token_lambda]
}

# ============================================================================
# API GATEWAY
# ============================================================================

# HTTP API Gateway
module "api_gateway_http" {
  source = "./modules/api_gateway_http"

  api_name        = "${var.api_name}-http"
  api_description = "HTTP API for ${var.project_name}"
  stage_name      = var.api_stage_name

  # CORS configuration - allow custom headers
  cors_allow_headers = [
    "Content-Type",
    "Authorization",
    "X-Amz-Date",
    "X-Api-Key",
    "X-Amz-Security-Token",
    "X-Application-Id",
    "X-Content-Id"
  ]
  cors_allow_origins = [
    "https://contentpub.io",
    "https://www.contentpub.io",
    "http://localhost:8081",
  ]
  cors_allow_methods = ["GET", "POST", "PUT", "DELETE", "OPTIONS"]

  lambda_integrations = {
    # Authenticated utility routes
    "signed-url" = {
      route_key            = "GET /signed-url"
      lambda_invoke_arn    = module.signed_url_lambda.invoke_arn
      lambda_function_name = module.signed_url_lambda.function_name
    }
    "signed-url-access" = {
      route_key            = "GET /signed-url/access"
      lambda_invoke_arn    = module.signed_url_lambda.invoke_arn
      lambda_function_name = module.signed_url_lambda.function_name
    }

    # ============================================
    # PUBLIC ROUTES (GET only - no auth required)
    # ============================================
    # Products - public read
    "products-list" = {
      route_key            = "GET /products"
      lambda_invoke_arn    = module.products_lambda.invoke_arn
      lambda_function_name = module.products_lambda.function_name
      requires_auth        = false
    }
    "products-get" = {
      route_key            = "GET /products/{id}"
      lambda_invoke_arn    = module.products_lambda.invoke_arn
      lambda_function_name = module.products_lambda.function_name
      requires_auth        = false
    }
    # Courses - public read
    "courses-list" = {
      route_key            = "GET /courses"
      lambda_invoke_arn    = module.courses_lambda.invoke_arn
      lambda_function_name = module.courses_lambda.function_name
      requires_auth        = false
    }
    "courses-get" = {
      route_key            = "GET /courses/{id}"
      lambda_invoke_arn    = module.courses_lambda.invoke_arn
      lambda_function_name = module.courses_lambda.function_name
      requires_auth        = false
    }
    # Contents - public read
    "contents-list" = {
      route_key            = "GET /contents"
      lambda_invoke_arn    = module.contents_lambda.invoke_arn
      lambda_function_name = module.contents_lambda.function_name
      requires_auth        = false
    }
    "contents-get" = {
      route_key            = "GET /contents/{id}"
      lambda_invoke_arn    = module.contents_lambda.invoke_arn
      lambda_function_name = module.contents_lambda.function_name
      requires_auth        = false
    }
    "contents-offerings" = {
      route_key            = "GET /contents/{id}/offerings"
      lambda_invoke_arn    = module.contents_lambda.invoke_arn
      lambda_function_name = module.contents_lambda.function_name
      requires_auth        = false
    }
    # Memberships - public read
    "memberships-list" = {
      route_key            = "GET /memberships"
      lambda_invoke_arn    = module.memberships_lambda.invoke_arn
      lambda_function_name = module.memberships_lambda.function_name
      requires_auth        = false
    }
    "memberships-get" = {
      route_key            = "GET /memberships/{id}"
      lambda_invoke_arn    = module.memberships_lambda.invoke_arn
      lambda_function_name = module.memberships_lambda.function_name
      requires_auth        = false
    }
    # Coupons - public validation endpoint
    "coupons-validate" = {
      route_key            = "GET /coupons/validate"
      lambda_invoke_arn    = module.coupons_lambda.invoke_arn
      lambda_function_name = module.coupons_lambda.function_name
      requires_auth        = false
    }
    # Storefront - public endpoint to get app, products, and memberships by slug
    "storefront" = {
      route_key            = "GET /storefront/{slug}"
      lambda_invoke_arn    = module.storefront_lambda.invoke_arn
      lambda_function_name = module.storefront_lambda.function_name
      requires_auth        = false
    }
    # Applications by slug - public endpoint to get application ID from slug
    "applications-by-slug" = {
      route_key            = "GET /applications/by-slug/{slug}"
      lambda_invoke_arn    = module.applications_lambda.invoke_arn
      lambda_function_name = module.applications_lambda.function_name
      requires_auth        = false
    }

    # ============================================
    # USER ROUTES (authenticated)
    # ============================================
    "user-purchases-list" = {
      route_key            = "GET /user/purchases"
      lambda_invoke_arn    = module.user_lambda.invoke_arn
      lambda_function_name = module.user_lambda.function_name
    }
    "user-memberships" = {
      route_key            = "GET /user/memberships"
      lambda_invoke_arn    = module.user_lambda.invoke_arn
      lambda_function_name = module.user_lambda.function_name
    }
    "user-memberships-cancel" = {
      route_key            = "POST /user/memberships/{id}/cancel"
      lambda_invoke_arn    = module.user_lambda.invoke_arn
      lambda_function_name = module.user_lambda.function_name
    }
    "user-access" = {
      route_key            = "GET /user/access/{app-slug}/{content-id}"
      lambda_invoke_arn    = module.user_lambda.invoke_arn
      lambda_function_name = module.user_lambda.function_name
    }
    "user-progress-list" = {
      route_key            = "GET /user/progress"
      lambda_invoke_arn    = module.user_lambda.invoke_arn
      lambda_function_name = module.user_lambda.function_name
    }
    "user-progress-get" = {
      route_key            = "GET /user/progress/{id}"
      lambda_invoke_arn    = module.user_lambda.invoke_arn
      lambda_function_name = module.user_lambda.function_name
    }
    "user-progress-update" = {
      route_key            = "PUT /user/progress/{id}"
      lambda_invoke_arn    = module.user_lambda.invoke_arn
      lambda_function_name = module.user_lambda.function_name
    }

    # ============================================
    # ADMIN ROUTES (authenticated - admin only)
    # ============================================
    # Admin Products
    "admin-products-list" = {
      route_key            = "GET /admin/products"
      lambda_invoke_arn    = module.products_lambda.invoke_arn
      lambda_function_name = module.products_lambda.function_name
    }
    "admin-products-get" = {
      route_key            = "GET /admin/products/{id}"
      lambda_invoke_arn    = module.products_lambda.invoke_arn
      lambda_function_name = module.products_lambda.function_name
    }
    "admin-products-create" = {
      route_key            = "POST /admin/products"
      lambda_invoke_arn    = module.products_lambda.invoke_arn
      lambda_function_name = module.products_lambda.function_name
    }
    "admin-products-update" = {
      route_key            = "PUT /admin/products/{id}"
      lambda_invoke_arn    = module.products_lambda.invoke_arn
      lambda_function_name = module.products_lambda.function_name
    }
    "admin-products-delete" = {
      route_key            = "DELETE /admin/products/{id}"
      lambda_invoke_arn    = module.products_lambda.invoke_arn
      lambda_function_name = module.products_lambda.function_name
    }
    # Admin Courses
    "admin-courses-list" = {
      route_key            = "GET /admin/courses"
      lambda_invoke_arn    = module.courses_lambda.invoke_arn
      lambda_function_name = module.courses_lambda.function_name
    }
    "admin-courses-get" = {
      route_key            = "GET /admin/courses/{id}"
      lambda_invoke_arn    = module.courses_lambda.invoke_arn
      lambda_function_name = module.courses_lambda.function_name
    }
    "admin-courses-create" = {
      route_key            = "POST /admin/courses"
      lambda_invoke_arn    = module.courses_lambda.invoke_arn
      lambda_function_name = module.courses_lambda.function_name
    }
    "admin-courses-update" = {
      route_key            = "PUT /admin/courses/{id}"
      lambda_invoke_arn    = module.courses_lambda.invoke_arn
      lambda_function_name = module.courses_lambda.function_name
    }
    "admin-courses-delete" = {
      route_key            = "DELETE /admin/courses/{id}"
      lambda_invoke_arn    = module.courses_lambda.invoke_arn
      lambda_function_name = module.courses_lambda.function_name
    }
    # Admin Contents
    "admin-contents-list" = {
      route_key            = "GET /admin/contents"
      lambda_invoke_arn    = module.contents_lambda.invoke_arn
      lambda_function_name = module.contents_lambda.function_name
    }
    "admin-contents-get" = {
      route_key            = "GET /admin/contents/{id}"
      lambda_invoke_arn    = module.contents_lambda.invoke_arn
      lambda_function_name = module.contents_lambda.function_name
    }
    "admin-contents-create" = {
      route_key            = "POST /admin/contents"
      lambda_invoke_arn    = module.contents_lambda.invoke_arn
      lambda_function_name = module.contents_lambda.function_name
    }
    "admin-contents-update" = {
      route_key            = "PUT /admin/contents/{id}"
      lambda_invoke_arn    = module.contents_lambda.invoke_arn
      lambda_function_name = module.contents_lambda.function_name
    }
    "admin-contents-delete" = {
      route_key            = "DELETE /admin/contents/{id}"
      lambda_invoke_arn    = module.contents_lambda.invoke_arn
      lambda_function_name = module.contents_lambda.function_name
    }
    # Admin Memberships
    "admin-memberships-list" = {
      route_key            = "GET /admin/memberships"
      lambda_invoke_arn    = module.memberships_lambda.invoke_arn
      lambda_function_name = module.memberships_lambda.function_name
    }
    "admin-memberships-get" = {
      route_key            = "GET /admin/memberships/{id}"
      lambda_invoke_arn    = module.memberships_lambda.invoke_arn
      lambda_function_name = module.memberships_lambda.function_name
    }
    "admin-memberships-create" = {
      route_key            = "POST /admin/memberships"
      lambda_invoke_arn    = module.memberships_lambda.invoke_arn
      lambda_function_name = module.memberships_lambda.function_name
    }
    "admin-memberships-update" = {
      route_key            = "PUT /admin/memberships/{id}"
      lambda_invoke_arn    = module.memberships_lambda.invoke_arn
      lambda_function_name = module.memberships_lambda.function_name
    }
    "admin-memberships-delete" = {
      route_key            = "DELETE /admin/memberships/{id}"
      lambda_invoke_arn    = module.memberships_lambda.invoke_arn
      lambda_function_name = module.memberships_lambda.function_name
    }
    # Admin Coupons
    "admin-coupons-list" = {
      route_key            = "GET /admin/coupons"
      lambda_invoke_arn    = module.coupons_lambda.invoke_arn
      lambda_function_name = module.coupons_lambda.function_name
    }
    "admin-coupons-get" = {
      route_key            = "GET /admin/coupons/{id}"
      lambda_invoke_arn    = module.coupons_lambda.invoke_arn
      lambda_function_name = module.coupons_lambda.function_name
    }
    "admin-coupons-create" = {
      route_key            = "POST /admin/coupons"
      lambda_invoke_arn    = module.coupons_lambda.invoke_arn
      lambda_function_name = module.coupons_lambda.function_name
    }
    "admin-coupons-update" = {
      route_key            = "PUT /admin/coupons/{id}"
      lambda_invoke_arn    = module.coupons_lambda.invoke_arn
      lambda_function_name = module.coupons_lambda.function_name
    }
    "admin-coupons-delete" = {
      route_key            = "DELETE /admin/coupons/{id}"
      lambda_invoke_arn    = module.coupons_lambda.invoke_arn
      lambda_function_name = module.coupons_lambda.function_name
    }
    # Admin Purchases
    "admin-purchases-list" = {
      route_key            = "GET /admin/purchases"
      lambda_invoke_arn    = module.purchases_lambda.invoke_arn
      lambda_function_name = module.purchases_lambda.function_name
    }
    "admin-purchases-get" = {
      route_key            = "GET /admin/purchases/{id}"
      lambda_invoke_arn    = module.purchases_lambda.invoke_arn
      lambda_function_name = module.purchases_lambda.function_name
    }
    "admin-purchases-refund" = {
      route_key            = "POST /admin/purchases/{id}/refund"
      lambda_invoke_arn    = module.purchases_lambda.invoke_arn
      lambda_function_name = module.purchases_lambda.function_name
    }

    # ============================================
    # APPLICATION APPROVAL & PAYMENT SETTINGS
    # ============================================
    # Platform Admin: Approve/Reject applications
    "admin-applications-approve" = {
      route_key            = "POST /admin/applications/{id}/approve"
      lambda_invoke_arn    = module.applications_lambda.invoke_arn
      lambda_function_name = module.applications_lambda.function_name
    }
    "admin-applications-reject" = {
      route_key            = "POST /admin/applications/{id}/reject"
      lambda_invoke_arn    = module.applications_lambda.invoke_arn
      lambda_function_name = module.applications_lambda.function_name
    }
    "admin-applications-set-tier" = {
      route_key            = "PUT /admin/applications/{id}/set-tier"
      lambda_invoke_arn    = module.applications_lambda.invoke_arn
      lambda_function_name = module.applications_lambda.function_name
    }
    # Tenant Owner: Set Stripe mode (platform vs connect)
    "admin-applications-stripe-mode" = {
      route_key            = "PUT /admin/applications/{id}/stripe-mode"
      lambda_invoke_arn    = module.applications_lambda.invoke_arn
      lambda_function_name = module.applications_lambda.function_name
    }

    # ============================================
    # STRIPE ROUTES (User-facing)
    # ============================================
    # Note: Admin Stripe routes (/admin/stripe/*) are in REST API via admin_nested_routes
    # Checkout (User)
    "checkout" = {
      route_key            = "POST /checkout"
      lambda_invoke_arn    = module.checkout_lambda.invoke_arn
      lambda_function_name = module.checkout_lambda.function_name
    }
    # Cancel subscription (User)
    "purchases-cancel" = {
      route_key            = "POST /purchases/{id}/cancel"
      lambda_invoke_arn    = module.purchases_lambda.invoke_arn
      lambda_function_name = module.purchases_lambda.function_name
    }
    # Stripe Webhook (Public - no auth, verified by Stripe signature)
    "stripe-webhook" = {
      route_key            = "POST /stripe-webhook"
      lambda_invoke_arn    = module.stripe_webhook_lambda.invoke_arn
      lambda_function_name = module.stripe_webhook_lambda.function_name
      requires_auth        = false
    }
  }

  # Enable JWT auth for HTTP API
  enable_jwt_auth = true
  jwt_issuer      = "https://${module.cognito.user_pool_endpoint}"
  jwt_audience    = [module.cognito.web_client_id, module.cognito.mobile_client_id]

  tags = local.common_tags
}

# New HTTP API driven by OpenAPI spec (v2)
resource "aws_apigatewayv2_api" "http_openapi" {
  name          = "${var.api_name}-http-openapi"
  protocol_type = "HTTP"
  body          = templatefile("${path.root}/openapi-http.yaml", {
    signed_url_lambda_arn      = module.signed_url_lambda.invoke_arn
    products_lambda_arn        = module.products_lambda.invoke_arn
    courses_lambda_arn         = module.courses_lambda.invoke_arn
    contents_lambda_arn        = module.contents_lambda.invoke_arn
    memberships_lambda_arn     = module.memberships_lambda.invoke_arn
    coupons_lambda_arn         = module.coupons_lambda.invoke_arn
    storefront_lambda_arn      = module.storefront_lambda.invoke_arn
    applications_lambda_arn    = module.applications_lambda.invoke_arn
    user_lambda_arn            = module.user_lambda.invoke_arn
    purchases_lambda_arn       = module.purchases_lambda.invoke_arn
    checkout_lambda_arn        = module.checkout_lambda.invoke_arn
    stripe_webhook_lambda_arn  = module.stripe_webhook_lambda.invoke_arn
    uploads_lambda_arn         = module.uploads_lambda.invoke_arn
    stripe_connect_lambda_arn  = module.stripe_connect_lambda.invoke_arn
    jwt_issuer                 = "https://${module.cognito.user_pool_endpoint}"
    jwt_audience_web           = module.cognito.web_client_id
    jwt_audience_mobile        = module.cognito.mobile_client_id
  })

  cors_configuration {
    allow_origins = [
      "https://contentpub.io",
      "https://www.contentpub.io",
      "http://localhost:8081"
    ]
    allow_methods = ["GET", "POST", "PUT", "DELETE", "OPTIONS"]
    allow_headers = [
      "Content-Type",
      "Authorization",
      "X-Application-Id",
      "X-Content-Id",
      "X-Amz-Date",
      "X-Api-Key",
      "X-Amz-Security-Token"
    ]
    expose_headers = ["ETag"]
    max_age        = 300
  }
}

resource "aws_apigatewayv2_stage" "http_openapi_stage" {
  api_id      = aws_apigatewayv2_api.http_openapi.id
  name        = var.api_stage_name
  auto_deploy = true

  tags = local.common_tags
}

# Lambda permissions for HTTP API execution ARN
resource "aws_lambda_permission" "http_openapi_allow" {
  for_each = {
    signed_url_lambda     = module.signed_url_lambda.function_name
    products_lambda       = module.products_lambda.function_name
    courses_lambda        = module.courses_lambda.function_name
    contents_lambda       = module.contents_lambda.function_name
    memberships_lambda    = module.memberships_lambda.function_name
    coupons_lambda        = module.coupons_lambda.function_name
    storefront_lambda     = module.storefront_lambda.function_name
    applications_lambda   = module.applications_lambda.function_name
    user_lambda           = module.user_lambda.function_name
    purchases_lambda      = module.purchases_lambda.function_name
    checkout_lambda       = module.checkout_lambda.function_name
    stripe_webhook_lambda = module.stripe_webhook_lambda.function_name
    uploads_lambda        = module.uploads_lambda.function_name
    stripe_connect_lambda = module.stripe_connect_lambda.function_name
  }

  statement_id  = "AllowInvoke-${each.key}-http-openapi"
  action        = "lambda:InvokeFunction"
  function_name = each.value
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http_openapi.execution_arn}/*/*"
}

# ============================================================================
# VPC & DATABASE INFRASTRUCTURE
# ============================================================================

# VPC for Lambda
module "vpc" {
  source = "./modules/vpc"

  name   = var.project_name
  region = var.aws_region

  vpc_cidr             = var.vpc_cidr
  az_count             = 2
  enable_nat_gateway   = var.enable_nat_gateway
  single_nat_gateway   = true # Cost-effective for non-prod
  create_vpc_endpoints = true

  tags = local.common_tags
}

# Security Group for Lambda functions that need database access
resource "aws_security_group" "lambda_db" {
  name_prefix = "${var.project_name}-lambda-db-"
  vpc_id      = module.vpc.vpc_id
  description = "Security group for Lambda functions accessing database"

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
    description = "Allow all outbound traffic"
  }

  tags = merge(local.common_tags, {
    Name = "${var.project_name}-lambda-db-sg"
  })

  lifecycle {
    create_before_destroy = true
  }
}

# Aurora block removed (RDS decommissioned)
# DynamoDB tables are now defined in dynamodb.tf
# The old user_content_access cache table has been removed as user memberships
# are now embedded in the users table with content_access already calculated.
