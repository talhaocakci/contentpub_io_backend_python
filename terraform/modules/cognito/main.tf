# Cognito User Pool Module

resource "aws_cognito_user_pool" "pool" {
  name = var.user_pool_name

  # Username configuration
  username_attributes      = var.username_attributes
  auto_verified_attributes = var.auto_verified_attributes

  # Password policy
  password_policy {
    minimum_length                   = var.password_minimum_length
    require_lowercase                = var.password_require_lowercase
    require_uppercase                = var.password_require_uppercase
    require_numbers                  = var.password_require_numbers
    require_symbols                  = var.password_require_symbols
    temporary_password_validity_days = var.temporary_password_validity_days
  }

  # MFA configuration
  mfa_configuration = var.mfa_configuration

  dynamic "software_token_mfa_configuration" {
    for_each = var.mfa_configuration != "OFF" ? [1] : []
    content {
      enabled = true
    }
  }

  # Account recovery
  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
    recovery_mechanism {
      name     = "verified_phone_number"
      priority = 2
    }
  }

  # Email configuration
  email_configuration {
    email_sending_account = var.email_sending_account
    from_email_address    = var.from_email_address
    source_arn            = var.ses_email_identity_arn
  }

  # Schema attributes
  dynamic "schema" {
    for_each = var.schema_attributes
    content {
      name                     = schema.value.name
      attribute_data_type      = schema.value.attribute_data_type
      mutable                  = schema.value.mutable
      required                 = schema.value.required
      developer_only_attribute = schema.value.developer_only_attribute

      dynamic "string_attribute_constraints" {
        for_each = schema.value.attribute_data_type == "String" ? [1] : []
        content {
          min_length = schema.value.min_length
          max_length = schema.value.max_length
        }
      }

      dynamic "number_attribute_constraints" {
        for_each = schema.value.attribute_data_type == "Number" ? [1] : []
        content {
          min_value = schema.value.min_value
          max_value = schema.value.max_value
        }
      }
    }
  }

  # User verification
  verification_message_template {
    default_email_option  = var.verification_email_option
    email_message         = var.verification_email_message
    email_message_by_link = var.verification_email_message_by_link
    email_subject         = var.verification_email_subject
    email_subject_by_link = var.verification_email_subject_by_link
  }

  # Admin create user config
  admin_create_user_config {
    allow_admin_create_user_only = var.allow_admin_create_user_only

    invite_message_template {
      email_message = var.invite_email_message
      email_subject = var.invite_email_subject
      sms_message   = var.invite_sms_message
    }
  }

  # User pool add-ons (advanced security)
  dynamic "user_pool_add_ons" {
    for_each = var.advanced_security_mode != null ? [1] : []
    content {
      advanced_security_mode = var.advanced_security_mode
    }
  }

  # Lambda triggers
  dynamic "lambda_config" {
    for_each = var.pre_token_generation_lambda_arn != null ? [1] : []
    content {
      pre_token_generation = var.pre_token_generation_lambda_arn
    }
  }

  tags = var.tags
}

# Web Client (for browser-based applications)
resource "aws_cognito_user_pool_client" "web_client" {
  name         = "${var.user_pool_name}-web-client"
  user_pool_id = aws_cognito_user_pool.pool.id

  # Web clients should NOT have a secret (public client)
  generate_secret = false

  explicit_auth_flows = [
    "ALLOW_USER_SRP_AUTH",
    "ALLOW_REFRESH_TOKEN_AUTH",
    "ALLOW_USER_PASSWORD_AUTH"
  ]

  supported_identity_providers         = var.supported_identity_providers
  allowed_oauth_flows                  = ["code", "implicit"]
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_scopes                 = var.allowed_oauth_scopes
  callback_urls                        = var.web_callback_urls
  logout_urls                          = var.web_logout_urls

  # Token validity for web
  access_token_validity  = var.web_access_token_validity
  id_token_validity      = var.web_id_token_validity
  refresh_token_validity = var.web_refresh_token_validity

  token_validity_units {
    access_token  = "hours"
    id_token      = "hours"
    refresh_token = "days"
  }

  # Prevent user existence errors
  prevent_user_existence_errors = "ENABLED"

  read_attributes  = var.read_attributes
  write_attributes = var.write_attributes
}

# Mobile Client (for iOS/Android applications)
resource "aws_cognito_user_pool_client" "mobile_client" {
  name         = "${var.user_pool_name}-mobile-client"
  user_pool_id = aws_cognito_user_pool.pool.id

  # Mobile clients should NOT have a secret (public client for native apps)
  generate_secret = false

  explicit_auth_flows = [
    "ALLOW_USER_SRP_AUTH",
    "ALLOW_REFRESH_TOKEN_AUTH",
    "ALLOW_USER_PASSWORD_AUTH",
    "ALLOW_CUSTOM_AUTH"
  ]

  supported_identity_providers         = var.supported_identity_providers
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_scopes                 = var.allowed_oauth_scopes
  callback_urls                        = var.mobile_callback_urls
  logout_urls                          = var.mobile_logout_urls

  # Token validity for mobile (typically longer refresh tokens)
  access_token_validity  = var.mobile_access_token_validity
  id_token_validity      = var.mobile_id_token_validity
  refresh_token_validity = var.mobile_refresh_token_validity

  token_validity_units {
    access_token  = "hours"
    id_token      = "hours"
    refresh_token = "days"
  }

  # Prevent user existence errors
  prevent_user_existence_errors = "ENABLED"

  read_attributes  = var.read_attributes
  write_attributes = var.write_attributes
}

# User Pool Domain (optional)
resource "aws_cognito_user_pool_domain" "domain" {
  count = var.user_pool_domain != null ? 1 : 0

  domain       = var.user_pool_domain
  user_pool_id = aws_cognito_user_pool.pool.id
}

# Identity Pool (optional)
resource "aws_cognito_identity_pool" "identity_pool" {
  count = var.create_identity_pool ? 1 : 0

  identity_pool_name               = "${var.user_pool_name}-identity-pool"
  allow_unauthenticated_identities = var.allow_unauthenticated_identities
  allow_classic_flow               = var.allow_classic_flow

  # Web client provider
  cognito_identity_providers {
    client_id               = aws_cognito_user_pool_client.web_client.id
    provider_name           = aws_cognito_user_pool.pool.endpoint
    server_side_token_check = true
  }

  # Mobile client provider
  cognito_identity_providers {
    client_id               = aws_cognito_user_pool_client.mobile_client.id
    provider_name           = aws_cognito_user_pool.pool.endpoint
    server_side_token_check = true
  }

  tags = var.tags
}

# IAM Role for authenticated users (when using identity pool)
resource "aws_iam_role" "authenticated" {
  count = var.create_identity_pool ? 1 : 0

  name = "${var.user_pool_name}-cognito-authenticated"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Federated = "cognito-identity.amazonaws.com"
        }
        Action = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "cognito-identity.amazonaws.com:aud" = aws_cognito_identity_pool.identity_pool[0].id
          }
          "ForAnyValue:StringLike" = {
            "cognito-identity.amazonaws.com:amr" = "authenticated"
          }
        }
      }
    ]
  })

  tags = var.tags
}

# IAM Role for unauthenticated users (when using identity pool)
resource "aws_iam_role" "unauthenticated" {
  count = var.create_identity_pool && var.allow_unauthenticated_identities ? 1 : 0

  name = "${var.user_pool_name}-cognito-unauthenticated"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Federated = "cognito-identity.amazonaws.com"
        }
        Action = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "cognito-identity.amazonaws.com:aud" = aws_cognito_identity_pool.identity_pool[0].id
          }
          "ForAnyValue:StringLike" = {
            "cognito-identity.amazonaws.com:amr" = "unauthenticated"
          }
        }
      }
    ]
  })

  tags = var.tags
}

# Identity Pool Role Attachment
resource "aws_cognito_identity_pool_roles_attachment" "roles" {
  count = var.create_identity_pool ? 1 : 0

  identity_pool_id = aws_cognito_identity_pool.identity_pool[0].id

  roles = {
    authenticated   = aws_iam_role.authenticated[0].arn
    unauthenticated = var.allow_unauthenticated_identities ? aws_iam_role.unauthenticated[0].arn : null
  }
}

