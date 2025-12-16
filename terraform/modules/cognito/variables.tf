variable "user_pool_name" {
  description = "Name of the Cognito user pool"
  type        = string
}

# Username and verification
variable "username_attributes" {
  description = "Attributes that can be used as username (email, phone_number)"
  type        = list(string)
  default     = ["email"]
}

variable "auto_verified_attributes" {
  description = "Attributes to auto-verify"
  type        = list(string)
  default     = ["email"]
}

# Password policy
variable "password_minimum_length" {
  description = "Minimum password length"
  type        = number
  default     = 8
}

variable "password_require_lowercase" {
  description = "Require lowercase characters in password"
  type        = bool
  default     = true
}

variable "password_require_uppercase" {
  description = "Require uppercase characters in password"
  type        = bool
  default     = true
}

variable "password_require_numbers" {
  description = "Require numbers in password"
  type        = bool
  default     = true
}

variable "password_require_symbols" {
  description = "Require symbols in password"
  type        = bool
  default     = false
}

variable "temporary_password_validity_days" {
  description = "Temporary password validity in days"
  type        = number
  default     = 7
}

# MFA
variable "mfa_configuration" {
  description = "MFA configuration (OFF, ON, OPTIONAL)"
  type        = string
  default     = "OPTIONAL"
}

# Email configuration
variable "email_sending_account" {
  description = "Email sending account (COGNITO_DEFAULT or DEVELOPER)"
  type        = string
  default     = "COGNITO_DEFAULT"
}

variable "from_email_address" {
  description = "From email address (when using DEVELOPER)"
  type        = string
  default     = null
}

variable "ses_email_identity_arn" {
  description = "SES email identity ARN (when using DEVELOPER)"
  type        = string
  default     = null
}

# Schema attributes
variable "schema_attributes" {
  description = "Custom schema attributes"
  type = list(object({
    name                     = string
    attribute_data_type      = string
    mutable                  = optional(bool, true)
    required                 = optional(bool, false)
    developer_only_attribute = optional(bool, false)
    min_length               = optional(number)
    max_length               = optional(number)
    min_value                = optional(number)
    max_value                = optional(number)
  }))
  default = []
}

# Verification messages
variable "verification_email_option" {
  description = "Default email verification option (CONFIRM_WITH_CODE or CONFIRM_WITH_LINK)"
  type        = string
  default     = "CONFIRM_WITH_CODE"
}

variable "verification_email_message" {
  description = "Email verification message"
  type        = string
  default     = "Your verification code is {####}"
}

variable "verification_email_message_by_link" {
  description = "Email verification message with link"
  type        = string
  default     = "Please click the link below to verify your email address. {##Verify Email##}"
}

variable "verification_email_subject" {
  description = "Email verification subject"
  type        = string
  default     = "Your verification code"
}

variable "verification_email_subject_by_link" {
  description = "Email verification subject with link"
  type        = string
  default     = "Your verification link"
}

# Admin create user
variable "allow_admin_create_user_only" {
  description = "Only allow admins to create users"
  type        = bool
  default     = false
}

variable "invite_email_message" {
  description = "Invite email message"
  type        = string
  default     = "Your username is {username} and temporary password is {####}."
}

variable "invite_email_subject" {
  description = "Invite email subject"
  type        = string
  default     = "Your temporary password"
}

variable "invite_sms_message" {
  description = "Invite SMS message"
  type        = string
  default     = "Your username is {username} and temporary password is {####}."
}

# Advanced security
variable "advanced_security_mode" {
  description = "Advanced security mode (OFF, AUDIT, ENFORCED)"
  type        = string
  default     = null
}

# Common Client Settings
variable "supported_identity_providers" {
  description = "Supported identity providers"
  type        = list(string)
  default     = ["COGNITO"]
}

variable "allowed_oauth_scopes" {
  description = "Allowed OAuth scopes"
  type        = list(string)
  default     = ["email", "openid", "profile"]
}

variable "read_attributes" {
  description = "Read attributes for the clients"
  type        = list(string)
  default     = ["email", "email_verified", "name", "phone_number", "phone_number_verified"]
}

variable "write_attributes" {
  description = "Write attributes for the clients"
  type        = list(string)
  default     = ["email", "name", "phone_number"]
}

# Web Client Configuration
variable "web_callback_urls" {
  description = "Callback URLs for web client OAuth"
  type        = list(string)
  default     = ["https://localhost:3000/callback"]
}

variable "web_logout_urls" {
  description = "Logout URLs for web client OAuth"
  type        = list(string)
  default     = ["https://localhost:3000/logout"]
}

variable "web_access_token_validity" {
  description = "Access token validity for web client (in hours)"
  type        = number
  default     = 1
}

variable "web_id_token_validity" {
  description = "ID token validity for web client (in hours)"
  type        = number
  default     = 1
}

variable "web_refresh_token_validity" {
  description = "Refresh token validity for web client (in days)"
  type        = number
  default     = 7
}

# Mobile Client Configuration
variable "mobile_callback_urls" {
  description = "Callback URLs for mobile client OAuth (deep links)"
  type        = list(string)
  default     = ["contentpub://callback"]
}

variable "mobile_logout_urls" {
  description = "Logout URLs for mobile client OAuth (deep links)"
  type        = list(string)
  default     = ["contentpub://logout"]
}

variable "mobile_access_token_validity" {
  description = "Access token validity for mobile client (in hours)"
  type        = number
  default     = 1
}

variable "mobile_id_token_validity" {
  description = "ID token validity for mobile client (in hours)"
  type        = number
  default     = 1
}

variable "mobile_refresh_token_validity" {
  description = "Refresh token validity for mobile client (in days, typically longer for mobile)"
  type        = number
  default     = 30
}

# User Pool Domain
variable "user_pool_domain" {
  description = "Domain prefix for the user pool"
  type        = string
  default     = null
}

# Identity Pool
variable "create_identity_pool" {
  description = "Create an identity pool"
  type        = bool
  default     = false
}

variable "allow_unauthenticated_identities" {
  description = "Allow unauthenticated identities"
  type        = bool
  default     = false
}

variable "allow_classic_flow" {
  description = "Allow classic flow"
  type        = bool
  default     = false
}

variable "tags" {
  description = "Tags to apply to resources"
  type        = map(string)
  default     = {}
}

# Lambda Triggers
variable "pre_token_generation_lambda_arn" {
  description = "ARN of Lambda function for Pre Token Generation trigger"
  type        = string
  default     = null
}

