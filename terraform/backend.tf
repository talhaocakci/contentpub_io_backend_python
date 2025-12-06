# Terraform Backend Configuration
# Uncomment and configure this block to use S3 as the backend for state storage
# 
# terraform {
#   backend "s3" {
#     bucket         = "your-terraform-state-bucket"
#     key            = "contentpub/terraform.tfstate"
#     region         = "us-east-1"
#     encrypt        = true
#     dynamodb_table = "terraform-state-lock"
#   }
# }

# For local development, Terraform will use local state by default
# To set up remote state:
# 1. Create an S3 bucket for state storage
# 2. Create a DynamoDB table for state locking (optional but recommended)
# 3. Uncomment and update the backend block above

