variable "api_name" {
  description = "Name of the HTTP API"
  type        = string
}

variable "api_description" {
  description = "Description of the HTTP API"
  type        = string
  default     = ""
}

variable "stage_name" {
  description = "Name of the API Gateway stage"
  type        = string
  default     = "v1"
}

variable "auto_deploy" {
  description = "Enable auto-deploy for the stage"
  type        = bool
  default     = true
}

variable "lambda_integrations" {
  description = "Map of Lambda integrations"
  type = map(object({
    route_key            = string
    lambda_invoke_arn    = string
    lambda_function_name = string
    requires_auth        = optional(bool, true)  # Defaults to true, set false for public routes
  }))
  default = {}
}

# JWT Authorization
variable "enable_jwt_auth" {
  description = "Enable JWT authorization"
  type        = bool
  default     = false
}

variable "jwt_audience" {
  description = "List of JWT audience values"
  type        = list(string)
  default     = []
}

variable "jwt_issuer" {
  description = "JWT issuer URL (e.g., Cognito user pool endpoint)"
  type        = string
  default     = ""
}

# CORS Configuration
variable "cors_allow_credentials" {
  description = "Allow credentials in CORS requests"
  type        = bool
  default     = false
}

variable "cors_allow_headers" {
  description = "Allowed headers in CORS requests"
  type        = list(string)
  default     = ["Content-Type", "Authorization", "X-Amz-Date", "X-Api-Key", "X-Amz-Security-Token", "X-Application-Id", "X-Content-Id"]
}

variable "cors_allow_methods" {
  description = "Allowed methods in CORS requests"
  type        = list(string)
  default     = ["GET", "POST", "PUT", "DELETE", "OPTIONS"]
}

variable "cors_allow_origins" {
  description = "Allowed origins in CORS requests"
  type        = list(string)
  default     = ["*"]
}

variable "cors_expose_headers" {
  description = "Exposed headers in CORS responses"
  type        = list(string)
  default     = []
}

variable "cors_max_age" {
  description = "Max age for CORS preflight cache (seconds)"
  type        = number
  default     = 300
}

# Throttling
variable "throttling_burst_limit" {
  description = "Throttling burst limit"
  type        = number
  default     = 100
}

variable "throttling_rate_limit" {
  description = "Throttling rate limit"
  type        = number
  default     = 50
}

# Logging
variable "enable_access_logging" {
  description = "Enable CloudWatch access logging"
  type        = bool
  default     = false
}

variable "log_retention_days" {
  description = "Number of days to retain CloudWatch logs"
  type        = number
  default     = 14
}

variable "tags" {
  description = "Tags to apply to resources"
  type        = map(string)
  default     = {}
}

