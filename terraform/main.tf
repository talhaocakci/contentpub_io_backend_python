# Root Terraform Module
# This file orchestrates all the infrastructure modules

locals {
  common_tags = {
    Project     = var.project_name
    Environment = var.environment
  }

  # Common database environment variables for Lambda functions
  db_env_vars = {
    DB_SECRET_ARN     = module.aurora.credentials_secret_arn
    DB_PROXY_ENDPOINT = var.create_rds_proxy ? module.aurora.proxy_endpoint : ""
  }

  # Common VPC config for Lambda functions that need database access
  db_vpc_config = {
    subnet_ids         = module.vpc.private_subnet_ids
    security_group_ids = [aws_security_group.lambda_db.id]
  }

  # IAM policy for Lambda to access Secrets Manager and RDS
  db_access_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "secretsmanager:GetSecretValue"
        ]
        Resource = [module.aurora.credentials_secret_arn]
      },
      {
        Effect = "Allow"
        Action = [
          "rds-db:connect"
        ]
        Resource = ["*"]
      }
    ]
  })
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
  description   = "Generate signed URLs for S3 objects"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 256
  timeout       = 10
  source_path   = "${path.root}/../lambdas/handlers/signed_url"

  layers = [module.lambda_layer.layer_arn]

  environment_variables = {
    ENVIRONMENT       = var.environment
    PROJECT           = var.project_name
    PUBLIC_BUCKET     = module.s3_public.bucket_name
    PRIVATE_BUCKET    = module.s3_private.bucket_name
    SIGNED_URL_EXPIRY = var.signed_url_expiry_seconds
  }

  # IAM policy to allow S3 access for generating signed URLs
  attach_additional_policy = true
  additional_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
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

  environment_variables = merge(local.db_env_vars, {
    ENVIRONMENT = var.environment
  })

  attach_additional_policy = true
  additional_policy        = local.db_access_policy

  tags = local.common_tags

  depends_on = [module.aurora]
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

  environment_variables = merge(local.db_env_vars, {
    ENVIRONMENT = var.environment
  })

  attach_additional_policy = true
  additional_policy        = local.db_access_policy

  tags = local.common_tags

  depends_on = [module.aurora]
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

  environment_variables = merge(local.db_env_vars, {
    ENVIRONMENT = var.environment
  })

  attach_additional_policy = true
  additional_policy        = local.db_access_policy

  tags = local.common_tags

  depends_on = [module.aurora]
}

# Memberships Lambda
module "memberships_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-memberships"
  description   = "Memberships CRUD API"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 256
  timeout       = 30
  source_path   = "${path.root}/../lambdas/handlers/memberships"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config

  environment_variables = merge(local.db_env_vars, {
    ENVIRONMENT = var.environment
  })

  attach_additional_policy = true
  additional_policy        = local.db_access_policy

  tags = local.common_tags

  depends_on = [module.aurora]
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

  environment_variables = merge(local.db_env_vars, {
    ENVIRONMENT = var.environment
  })

  attach_additional_policy = true
  additional_policy        = local.db_access_policy

  tags = local.common_tags

  depends_on = [module.aurora]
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

  environment_variables = merge(local.db_env_vars, {
    ENVIRONMENT = var.environment
  })

  attach_additional_policy = true
  additional_policy        = local.db_access_policy

  tags = local.common_tags

  depends_on = [module.aurora]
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

  environment_variables = merge(local.db_env_vars, {
    ENVIRONMENT = var.environment
  })

  attach_additional_policy = true
  additional_policy        = local.db_access_policy

  tags = local.common_tags

  depends_on = [module.aurora]
}

# Migration Lambda (run once to create database tables)
module "migrate_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-migrate"
  description   = "Database migration Lambda - run once to create tables"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = 256
  timeout       = 300  # 5 minutes for migrations
  source_path   = "${path.root}/../lambdas/handlers/migrate"

  layers     = [module.lambda_layer.layer_arn]
  vpc_config = local.db_vpc_config

  environment_variables = merge(local.db_env_vars, {
    ENVIRONMENT = var.environment
  })

  attach_additional_policy = true
  additional_policy        = local.db_access_policy

  tags = local.common_tags

  depends_on = [module.aurora]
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
      allowed_methods = ["GET", "HEAD"]
      allowed_origins = ["*"]
      expose_headers  = ["ETag", "Content-Length"]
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
      expose_headers  = ["ETag", "Content-Length"]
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

  tags = local.common_tags
}

# ============================================================================
# API GATEWAY
# ============================================================================

# REST API Gateway
module "api_gateway_rest" {
  source = "./modules/api_gateway_rest"

  api_name        = "${var.api_name}-rest"
  api_description = "REST API for ${var.project_name}"
  stage_name      = var.api_stage_name

  # Simple routes - empty as all routes are now CRUD-based
  lambda_integrations = {}

  # Public CRUD routes - GET operations only (list and get by ID)
  crud_routes = {
    "signed-url" = {
      resource_path        = "signed-url"
      methods              = ["GET"]
      lambda_invoke_arn    = module.signed_url_lambda.invoke_arn
      lambda_function_name = module.signed_url_lambda.function_name
      has_id_param         = false
      list_requires_auth   = true
      read_requires_auth   = true
      write_requires_auth  = true
    }
    "products" = {
      resource_path        = "products"
      methods              = ["GET"]
      lambda_invoke_arn    = module.products_lambda.invoke_arn
      lambda_function_name = module.products_lambda.function_name
      list_requires_auth   = false
      read_requires_auth   = false
      write_requires_auth  = true
    }
    "courses" = {
      resource_path        = "courses"
      methods              = ["GET"]
      lambda_invoke_arn    = module.courses_lambda.invoke_arn
      lambda_function_name = module.courses_lambda.function_name
      list_requires_auth   = false
      read_requires_auth   = false
      write_requires_auth  = true
    }
    "contents" = {
      resource_path        = "contents"
      methods              = ["GET"]
      lambda_invoke_arn    = module.contents_lambda.invoke_arn
      lambda_function_name = module.contents_lambda.function_name
      list_requires_auth   = false
      read_requires_auth   = false
      write_requires_auth  = true
    }
    "memberships" = {
      resource_path        = "memberships"
      methods              = ["GET"]
      lambda_invoke_arn    = module.memberships_lambda.invoke_arn
      lambda_function_name = module.memberships_lambda.function_name
      list_requires_auth   = false
      read_requires_auth   = false
      write_requires_auth  = true
    }
    "coupons" = {
      resource_path        = "coupons"
      methods              = ["GET"]
      lambda_invoke_arn    = module.coupons_lambda.invoke_arn
      lambda_function_name = module.coupons_lambda.function_name
      has_id_param         = true   # Only GET /coupons/{code} for validation, no listing
      list_requires_auth   = true   # No public listing
      read_requires_auth   = false  # Anyone can validate a coupon code
      write_requires_auth  = true
    }
  }

  # User-specific routes (all require authentication)
  user_routes = {
    "purchases" = {
      path_part            = "purchases"
      methods              = ["GET"]  # GET list user's purchases only
      lambda_invoke_arn    = module.purchases_lambda.invoke_arn
      lambda_function_name = module.purchases_lambda.function_name
    }
    "memberships" = {
      path_part            = "memberships"
      methods              = ["GET"]
      lambda_invoke_arn    = module.user_lambda.invoke_arn
      lambda_function_name = module.user_lambda.function_name
    }
    "access" = {
      path_part            = "access"
      methods              = ["GET"]
      lambda_invoke_arn    = module.user_lambda.invoke_arn
      lambda_function_name = module.user_lambda.function_name
      has_id_param         = true
    }
    "progress" = {
      path_part            = "progress"
      methods              = ["GET", "PUT"]
      lambda_invoke_arn    = module.user_lambda.invoke_arn
      lambda_function_name = module.user_lambda.function_name
      has_id_param         = true
    }
  }

  # Admin routes - full CRUD operations (all require authentication)
  admin_routes = {
    "products" = {
      path_part            = "products"
      methods              = ["GET", "POST", "PUT", "DELETE"]
      lambda_invoke_arn    = module.products_lambda.invoke_arn
      lambda_function_name = module.products_lambda.function_name
      has_id_param         = true
    }
    "courses" = {
      path_part            = "courses"
      methods              = ["GET", "POST", "PUT", "DELETE"]
      lambda_invoke_arn    = module.courses_lambda.invoke_arn
      lambda_function_name = module.courses_lambda.function_name
      has_id_param         = true
    }
    "contents" = {
      path_part            = "contents"
      methods              = ["GET", "POST", "PUT", "DELETE"]
      lambda_invoke_arn    = module.contents_lambda.invoke_arn
      lambda_function_name = module.contents_lambda.function_name
      has_id_param         = true
    }
    "memberships" = {
      path_part            = "memberships"
      methods              = ["GET", "POST", "PUT", "DELETE"]
      lambda_invoke_arn    = module.memberships_lambda.invoke_arn
      lambda_function_name = module.memberships_lambda.function_name
      has_id_param         = true
    }
    "coupons" = {
      path_part            = "coupons"
      methods              = ["GET", "POST", "PUT", "DELETE"]
      lambda_invoke_arn    = module.coupons_lambda.invoke_arn
      lambda_function_name = module.coupons_lambda.function_name
      has_id_param         = true
    }
    "purchases" = {
      path_part            = "purchases"
      methods              = ["GET"]  # Admin can list all purchases
      lambda_invoke_arn    = module.purchases_lambda.invoke_arn
      lambda_function_name = module.purchases_lambda.function_name
      has_id_param         = true  # Admin can view specific purchase details
    }
  }

  # Enable Cognito auth for all endpoints
  enable_cognito_auth   = true
  cognito_user_pool_arn = module.cognito.user_pool_arn

  tags = local.common_tags
}

# HTTP API Gateway
module "api_gateway_http" {
  source = "./modules/api_gateway_http"

  api_name        = "${var.api_name}-http"
  api_description = "HTTP API for ${var.project_name}"
  stage_name      = var.api_stage_name

  lambda_integrations = {
    # Authenticated utility routes
    "signed-url" = {
      route_key            = "GET /signed-url"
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
    }
    "products-get" = {
      route_key            = "GET /products/{id}"
      lambda_invoke_arn    = module.products_lambda.invoke_arn
      lambda_function_name = module.products_lambda.function_name
    }
    # Courses - public read
    "courses-list" = {
      route_key            = "GET /courses"
      lambda_invoke_arn    = module.courses_lambda.invoke_arn
      lambda_function_name = module.courses_lambda.function_name
    }
    "courses-get" = {
      route_key            = "GET /courses/{id}"
      lambda_invoke_arn    = module.courses_lambda.invoke_arn
      lambda_function_name = module.courses_lambda.function_name
    }
    # Contents - public read
    "contents-list" = {
      route_key            = "GET /contents"
      lambda_invoke_arn    = module.contents_lambda.invoke_arn
      lambda_function_name = module.contents_lambda.function_name
    }
    "contents-get" = {
      route_key            = "GET /contents/{id}"
      lambda_invoke_arn    = module.contents_lambda.invoke_arn
      lambda_function_name = module.contents_lambda.function_name
    }
    # Memberships - public read
    "memberships-list" = {
      route_key            = "GET /memberships"
      lambda_invoke_arn    = module.memberships_lambda.invoke_arn
      lambda_function_name = module.memberships_lambda.function_name
    }
    "memberships-get" = {
      route_key            = "GET /memberships/{id}"
      lambda_invoke_arn    = module.memberships_lambda.invoke_arn
      lambda_function_name = module.memberships_lambda.function_name
    }
    # Coupons - public validation only (by code)
    "coupons-validate" = {
      route_key            = "GET /coupons/{code}"
      lambda_invoke_arn    = module.coupons_lambda.invoke_arn
      lambda_function_name = module.coupons_lambda.function_name
    }

    # ============================================
    # USER ROUTES (authenticated)
    # ============================================
    "user-purchases-list" = {
      route_key            = "GET /user/purchases"
      lambda_invoke_arn    = module.purchases_lambda.invoke_arn
      lambda_function_name = module.purchases_lambda.function_name
    }
    "user-memberships" = {
      route_key            = "GET /user/memberships"
      lambda_invoke_arn    = module.user_lambda.invoke_arn
      lambda_function_name = module.user_lambda.function_name
    }
    "user-access" = {
      route_key            = "GET /user/access/{id}"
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
    # Admin Purchases (read-only)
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
  }

  # Enable JWT auth for HTTP API
  enable_jwt_auth = true
  jwt_issuer      = "https://${module.cognito.user_pool_endpoint}"
  jwt_audience    = [module.cognito.web_client_id, module.cognito.mobile_client_id]

  tags = local.common_tags
}

# ============================================================================
# VPC & DATABASE INFRASTRUCTURE
# ============================================================================

# VPC for Aurora and Lambda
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

# Aurora Serverless v2 PostgreSQL
module "aurora" {
  source = "./modules/aurora"

  cluster_name    = "${var.project_name}-db"
  region          = var.aws_region
  vpc_id          = module.vpc.vpc_id
  subnet_ids      = module.vpc.private_subnet_ids
  database_name   = var.database_name
  master_username = var.database_master_username

  # Serverless v2 scaling
  min_capacity = var.aurora_min_capacity
  max_capacity = var.aurora_max_capacity

  # Allow Lambda security group to connect
  allowed_security_groups = [aws_security_group.lambda_db.id]
  allowed_cidr_blocks     = []

  # RDS Proxy for Lambda connection pooling
  create_rds_proxy       = var.create_rds_proxy
  lambda_security_groups = [aws_security_group.lambda_db.id]

  # Backup and maintenance
  backup_retention_period = var.aurora_backup_retention_days
  deletion_protection     = var.aurora_deletion_protection
  skip_final_snapshot     = var.environment != "prod"

  tags = local.common_tags
}
