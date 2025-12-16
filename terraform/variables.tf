variable "aws_region" {
  description = "AWS region to deploy resources"
  type        = string
  default     = "us-east-1"
}

variable "project_name" {
  description = "Name of the project"
  type        = string
  default     = "contentpub"
}

variable "environment" {
  description = "Environment name (dev, staging, prod)"
  type        = string
  default     = "dev"
}

# S3 Configuration
variable "s3_bucket_name" {
  description = "Base name for S3 buckets (will create -public and -private suffixed buckets)"
  type        = string
}

variable "enable_s3_versioning" {
  description = "Enable versioning for S3 buckets"
  type        = bool
  default     = true
}

variable "signed_url_expiry_seconds" {
  description = "Expiry time for signed URLs in seconds"
  type        = number
  default     = 3600
}

# Cognito Configuration
variable "cognito_user_pool_name" {
  description = "Name of the Cognito user pool"
  type        = string
  default     = "contentpub-users"
}

variable "cognito_password_minimum_length" {
  description = "Minimum password length for Cognito"
  type        = number
  default     = 8
}

# API Gateway Configuration
variable "api_name" {
  description = "Name of the API Gateway"
  type        = string
  default     = "contentpub-api"
}

variable "api_stage_name" {
  description = "Stage name for API Gateway deployment"
  type        = string
  default     = "v1"
}

# Lambda Configuration
variable "lambda_runtime" {
  description = "Python runtime version for Lambda functions"
  type        = string
  default     = "python3.11"
}

variable "lambda_memory_size" {
  description = "Default memory size for Lambda functions (MB)"
  type        = number
  default     = 256
}

variable "lambda_timeout" {
  description = "Default timeout for Lambda functions (seconds)"
  type        = number
  default     = 30
}

# VPC Configuration
variable "vpc_cidr" {
  description = "CIDR block for VPC"
  type        = string
  default     = "10.0.0.0/16"
}

variable "enable_nat_gateway" {
  description = "Enable NAT Gateway for private subnets (required for Lambda to access internet)"
  type        = bool
  default     = true
}

# Aurora Database Configuration
variable "database_name" {
  description = "Name of the default database"
  type        = string
  default     = "contentpub"
}

variable "database_master_username" {
  description = "Master username for the database"
  type        = string
  default     = "postgres"
}

variable "aurora_min_capacity" {
  description = "Minimum ACU capacity for Aurora Serverless v2 (0.5 = minimum)"
  type        = number
  default     = 0.5
}

variable "aurora_max_capacity" {
  description = "Maximum ACU capacity for Aurora Serverless v2"
  type        = number
  default     = 4
}

variable "aurora_backup_retention_days" {
  description = "Number of days to retain Aurora backups"
  type        = number
  default     = 7
}

variable "aurora_deletion_protection" {
  description = "Enable deletion protection for Aurora cluster"
  type        = bool
  default     = true
}

variable "create_rds_proxy" {
  description = "Create RDS Proxy for Lambda connection pooling"
  type        = bool
  default     = true
}

# Stripe Configuration
variable "stripe_secret_key" {
  description = "Stripe secret API key (sk_live_xxx or sk_test_xxx)"
  type        = string
  sensitive   = true
  default     = ""
}

variable "stripe_webhook_secret" {
  description = "Stripe webhook signing secret (whsec_xxx)"
  type        = string
  sensitive   = true
  default     = ""
}

variable "stripe_platform_fee_percent" {
  description = "Platform fee percentage to charge on each transaction"
  type        = string
  default     = "10"
}
