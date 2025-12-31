/**
 * DynamoDB Tables for ContentPub
 *
 * 10 tables with embedded relations per the optimized design.
 */

locals {
  dynamodb_table_prefix = "contentpub-${var.environment}-"
}

# 1. USERS TABLE
module "users_table" {
  source = "./modules/dynamodb"
  
  table_name   = "${local.dynamodb_table_prefix}users"
  hash_key     = "id"
  billing_mode = "PAY_PER_REQUEST"
  
  attributes = [
    { name = "id", type = "S" },
    { name = "email", type = "S" },
    { name = "contributor", type = "S" }
  ]
  
  global_secondary_indexes = [
    {
      name     = "email-index"
      hash_key = "email"
    },
    {
      name     = "contributor-index"
      hash_key = "contributor"
    }
  ]
  
  tags = local.common_tags
}

# 2. APPLICATIONS TABLE
module "applications_table" {
  source = "./modules/dynamodb"
  
  table_name   = "${local.dynamodb_table_prefix}applications"
  hash_key     = "id"
  billing_mode = "PAY_PER_REQUEST"
  
  attributes = [
    { name = "id", type = "S" },
    { name = "slug", type = "S" }
  ]
  
  global_secondary_indexes = [
    {
      name     = "slug-index"
      hash_key = "slug"
    }
  ]
  
  tags = local.common_tags
}

# 3. PRODUCTS TABLE
module "products_table" {
  source = "./modules/dynamodb"
  
  table_name   = "${local.dynamodb_table_prefix}products"
  hash_key     = "id"
  billing_mode = "PAY_PER_REQUEST"
  
  attributes = [
    { name = "id", type = "S" },
    { name = "application_id", type = "S" },
    { name = "slug", type = "S" }
  ]
  
  global_secondary_indexes = [
    {
      name     = "application_id-index"
      hash_key = "application_id"
    },
    {
      name      = "application_id-slug-index"
      hash_key  = "application_id"
      range_key = "slug"
    }
  ]
  
  tags = local.common_tags
}

# 4. CONTENTS TABLE
module "contents_table" {
  source = "./modules/dynamodb"
  
  table_name   = "${local.dynamodb_table_prefix}contents"
  hash_key     = "id"
  billing_mode = "PAY_PER_REQUEST"
  
  attributes = [
    { name = "id", type = "S" },
    { name = "application_id", type = "S" },
    { name = "status", type = "S" }
  ]
  
  global_secondary_indexes = [
    {
      name     = "application_id-index"
      hash_key = "application_id"
    },
    {
      name      = "application_id-status-index"
      hash_key  = "application_id"
      range_key = "status"
    }
  ]
  
  tags = local.common_tags
}

# 5. COURSES TABLE
module "courses_table" {
  source = "./modules/dynamodb"
  
  table_name   = "${local.dynamodb_table_prefix}courses"
  hash_key     = "id"
  billing_mode = "PAY_PER_REQUEST"
  
  attributes = [
    { name = "id", type = "S" },
    { name = "application_id", type = "S" },
    { name = "content_id", type = "S" }
  ]
  
  global_secondary_indexes = [
    {
      name     = "application_id-index"
      hash_key = "application_id"
    },
    {
      name     = "content_id-index"
      hash_key = "content_id"
    }
  ]
  
  tags = local.common_tags
}

# 6. MEMBERSHIPS TABLE
module "memberships_table" {
  source = "./modules/dynamodb"
  
  table_name   = "${local.dynamodb_table_prefix}memberships"
  hash_key     = "id"
  billing_mode = "PAY_PER_REQUEST"
  
  attributes = [
    { name = "id", type = "S" },
    { name = "application_id", type = "S" },
    { name = "slug", type = "S" }
  ]
  
  global_secondary_indexes = [
    {
      name     = "application_id-index"
      hash_key = "application_id"
    },
    {
      name      = "application_id-slug-index"
      hash_key  = "application_id"
      range_key = "slug"
    }
  ]
  
  tags = local.common_tags
}

# 7. COUPONS TABLE
module "coupons_table" {
  source = "./modules/dynamodb"
  
  table_name   = "${local.dynamodb_table_prefix}coupons"
  hash_key     = "id"
  billing_mode = "PAY_PER_REQUEST"
  
  attributes = [
    { name = "id", type = "S" },
    { name = "application_id", type = "S" },
    { name = "code", type = "S" }
  ]
  
  global_secondary_indexes = [
    {
      name     = "application_id-index"
      hash_key = "application_id"
    },
    {
      name      = "application_id-code-index"
      hash_key  = "application_id"
      range_key = "code"
    }
  ]
  
  tags = local.common_tags
}

# 8. TRANSACTIONS TABLE (formerly purchases)
module "transactions_table" {
  source = "./modules/dynamodb"
  
  table_name   = "${local.dynamodb_table_prefix}transactions"
  hash_key     = "id"
  billing_mode = "PAY_PER_REQUEST"
  
  attributes = [
    { name = "id", type = "S" },
    { name = "user_id", type = "S" },
    { name = "application_id", type = "S" },
    { name = "stripe_payment_intent_id", type = "S" }
  ]
  
  global_secondary_indexes = [
    {
      name     = "user_id-index"
      hash_key = "user_id"
    },
    {
      name     = "application_id-index"
      hash_key = "application_id"
    },
    {
      name     = "stripe_payment_intent_id-index"
      hash_key = "stripe_payment_intent_id"
    }
  ]
  
  tags = local.common_tags
}

# 9. USER CONTENT PROGRESS TABLE
module "user_progress_table" {
  source = "./modules/dynamodb"
  
  table_name   = "${local.dynamodb_table_prefix}user-content-progress"
  hash_key     = "user_id"
  range_key    = "content_id"
  billing_mode = "PAY_PER_REQUEST"
  
  attributes = [
    { name = "user_id", type = "S" },
    { name = "content_id", type = "S" }
  ]
  
  tags = local.common_tags
}

# 10. UPLOADS TABLE
module "uploads_table" {
  source = "./modules/dynamodb"
  
  table_name   = "${local.dynamodb_table_prefix}uploads"
  hash_key     = "id"
  billing_mode = "PAY_PER_REQUEST"
  
  attributes = [
    { name = "id", type = "S" },
    { name = "application_id", type = "S" },
    { name = "user_id", type = "S" }
  ]
  
  global_secondary_indexes = [
    {
      name     = "application_id-index"
      hash_key = "application_id"
    },
    {
      name     = "user_id-index"
      hash_key = "user_id"
    }
  ]
  
  tags = local.common_tags
}

# Outputs
output "dynamodb_table_names" {
  description = "Names of all DynamoDB tables"
  value = {
    users         = module.users_table.table_name
    applications  = module.applications_table.table_name
    products      = module.products_table.table_name
    contents      = module.contents_table.table_name
    courses       = module.courses_table.table_name
    memberships   = module.memberships_table.table_name
    coupons       = module.coupons_table.table_name
    transactions  = module.transactions_table.table_name
    user_progress = module.user_progress_table.table_name
    uploads       = module.uploads_table.table_name
  }
}

output "dynamodb_table_arns" {
  description = "ARNs of all DynamoDB tables"
  value = {
    users         = module.users_table.table_arn
    applications  = module.applications_table.table_arn
    products      = module.products_table.table_arn
    contents      = module.contents_table.table_arn
    courses       = module.courses_table.table_arn
    memberships   = module.memberships_table.table_arn
    coupons       = module.coupons_table.table_arn
    transactions  = module.transactions_table.table_arn
    user_progress = module.user_progress_table.table_arn
    uploads       = module.uploads_table.table_arn
  }
}

