# Root Terraform Module
# This file orchestrates all the infrastructure modules

locals {
  common_tags = {
    Project     = var.project_name
    Environment = var.environment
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

# Example Lambda Function
module "example_lambda" {
  source = "./modules/lambda"

  function_name = "${var.project_name}-example-handler"
  description   = "Example Lambda function for ${var.project_name}"
  handler       = "handler.handler"
  runtime       = var.lambda_runtime
  memory_size   = var.lambda_memory_size
  timeout       = var.lambda_timeout
  source_path   = "${path.root}/../lambdas/handlers/example_handler"

  layers = [module.lambda_layer.layer_arn]

  environment_variables = {
    ENVIRONMENT = var.environment
    PROJECT     = var.project_name
  }

  tags = local.common_tags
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
    ENVIRONMENT        = var.environment
    PROJECT            = var.project_name
    PUBLIC_BUCKET      = module.s3_public.bucket_name
    PRIVATE_BUCKET     = module.s3_private.bucket_name
    SIGNED_URL_EXPIRY  = var.signed_url_expiry_seconds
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

# Cognito User Pool
module "cognito" {
  source = "./modules/cognito"

  user_pool_name          = var.cognito_user_pool_name
  password_minimum_length = var.cognito_password_minimum_length

  tags = local.common_tags
}

# REST API Gateway
module "api_gateway_rest" {
  source = "./modules/api_gateway_rest"

  api_name        = "${var.api_name}-rest"
  api_description = "REST API for ${var.project_name}"
  stage_name      = var.api_stage_name

  lambda_integrations = {
    "example" = {
      http_method          = "GET"
      resource_path        = "example"
      lambda_invoke_arn    = module.example_lambda.invoke_arn
      lambda_function_name = module.example_lambda.function_name
    }
    "signed-url" = {
      http_method          = "GET"
      resource_path        = "signed-url"
      lambda_invoke_arn    = module.signed_url_lambda.invoke_arn
      lambda_function_name = module.signed_url_lambda.function_name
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
    "example" = {
      route_key            = "GET /example"
      lambda_invoke_arn    = module.example_lambda.invoke_arn
      lambda_function_name = module.example_lambda.function_name
    }
    "signed-url" = {
      route_key            = "GET /signed-url"
      lambda_invoke_arn    = module.signed_url_lambda.invoke_arn
      lambda_function_name = module.signed_url_lambda.function_name
    }
  }

  # Enable JWT auth for HTTP API
  enable_jwt_auth = true
  jwt_issuer      = "https://${module.cognito.user_pool_endpoint}"
  jwt_audience    = [module.cognito.web_client_id, module.cognito.mobile_client_id]

  tags = local.common_tags
}

