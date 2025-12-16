# S3 Outputs - Public Bucket
output "s3_public_bucket_name" {
  description = "Name of the public S3 bucket"
  value       = module.s3_public.bucket_name
}

output "s3_public_bucket_arn" {
  description = "ARN of the public S3 bucket"
  value       = module.s3_public.bucket_arn
}

output "s3_public_bucket_domain" {
  description = "Domain name of the public S3 bucket"
  value       = module.s3_public.bucket_domain_name
}

# S3 Outputs - Private Bucket
output "s3_private_bucket_name" {
  description = "Name of the private S3 bucket"
  value       = module.s3_private.bucket_name
}

output "s3_private_bucket_arn" {
  description = "ARN of the private S3 bucket"
  value       = module.s3_private.bucket_arn
}

# Cognito Outputs
output "cognito_user_pool_id" {
  description = "ID of the Cognito user pool"
  value       = module.cognito.user_pool_id
}

output "cognito_web_client_id" {
  description = "ID of the Cognito web client"
  value       = module.cognito.web_client_id
}

output "cognito_mobile_client_id" {
  description = "ID of the Cognito mobile client"
  value       = module.cognito.mobile_client_id
}

output "cognito_user_pool_endpoint" {
  description = "Endpoint of the Cognito user pool"
  value       = module.cognito.user_pool_endpoint
}

# API Gateway REST Outputs
output "rest_api_endpoint" {
  description = "REST API Gateway endpoint URL"
  value       = module.api_gateway_rest.api_endpoint
}

output "rest_api_id" {
  description = "REST API Gateway ID"
  value       = module.api_gateway_rest.api_id
}

# API Gateway HTTP Outputs
output "http_api_endpoint" {
  description = "HTTP API Gateway endpoint URL"
  value       = module.api_gateway_http.api_endpoint
}

output "http_api_id" {
  description = "HTTP API Gateway ID"
  value       = module.api_gateway_http.api_id
}

# Lambda Outputs
output "lambda_layer_arn" {
  description = "ARN of the shared Lambda layer"
  value       = module.lambda_layer.layer_arn
}

output "signed_url_lambda_function_name" {
  description = "Name of the signed URL Lambda function"
  value       = module.signed_url_lambda.function_name
}

output "signed_url_lambda_function_arn" {
  description = "ARN of the signed URL Lambda function"
  value       = module.signed_url_lambda.function_arn
}

# CRUD Lambda Functions
output "products_lambda_function_name" {
  description = "Name of the products Lambda function"
  value       = module.products_lambda.function_name
}

output "courses_lambda_function_name" {
  description = "Name of the courses Lambda function"
  value       = module.courses_lambda.function_name
}

output "contents_lambda_function_name" {
  description = "Name of the contents Lambda function"
  value       = module.contents_lambda.function_name
}

output "memberships_lambda_function_name" {
  description = "Name of the memberships Lambda function"
  value       = module.memberships_lambda.function_name
}

output "coupons_lambda_function_name" {
  description = "Name of the coupons Lambda function"
  value       = module.coupons_lambda.function_name
}

output "purchases_lambda_function_name" {
  description = "Name of the purchases Lambda function"
  value       = module.purchases_lambda.function_name
}

output "user_lambda_function_name" {
  description = "Name of the user Lambda function"
  value       = module.user_lambda.function_name
}

output "storefront_lambda_function_name" {
  description = "Name of the storefront Lambda function"
  value       = module.storefront_lambda.function_name
}

# VPC Outputs
output "vpc_id" {
  description = "ID of the VPC"
  value       = module.vpc.vpc_id
}

output "private_subnet_ids" {
  description = "IDs of private subnets"
  value       = module.vpc.private_subnet_ids
}

output "public_subnet_ids" {
  description = "IDs of public subnets"
  value       = module.vpc.public_subnet_ids
}

# Aurora Database Outputs
output "aurora_cluster_endpoint" {
  description = "Writer endpoint for Aurora cluster"
  value       = module.aurora.cluster_endpoint
}

output "aurora_cluster_reader_endpoint" {
  description = "Reader endpoint for Aurora cluster"
  value       = module.aurora.cluster_reader_endpoint
}

output "aurora_database_name" {
  description = "Name of the database"
  value       = module.aurora.database_name
}

output "aurora_credentials_secret_arn" {
  description = "ARN of Secrets Manager secret containing database credentials"
  value       = module.aurora.credentials_secret_arn
}

output "aurora_proxy_endpoint" {
  description = "RDS Proxy endpoint (use this for Lambda connections)"
  value       = module.aurora.proxy_endpoint
}

output "lambda_db_security_group_id" {
  description = "Security group ID for Lambda functions accessing the database"
  value       = aws_security_group.lambda_db.id
}

