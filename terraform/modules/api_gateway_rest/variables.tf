variable "api_name" {
  description = "Name of the REST API"
  type        = string
}

variable "api_description" {
  description = "Description of the REST API"
  type        = string
  default     = ""
}

variable "stage_name" {
  description = "Name of the API Gateway stage"
  type        = string
  default     = "v1"
}

variable "endpoint_type" {
  description = "Endpoint type for the API (REGIONAL, EDGE, PRIVATE)"
  type        = string
  default     = "REGIONAL"
}

variable "lambda_integrations" {
  description = "Map of Lambda integrations"
  type = map(object({
    http_method          = string
    resource_path        = string
    lambda_invoke_arn    = string
    lambda_function_name = string
    request_parameters   = optional(map(bool))
  }))
  default = {}
}

variable "enable_cognito_auth" {
  description = "Enable Cognito user pool authorization"
  type        = bool
  default     = false
}

variable "cognito_user_pool_arn" {
  description = "ARN of the Cognito user pool for authorization"
  type        = string
  default     = null
}

variable "enable_cors" {
  description = "Enable CORS for all endpoints"
  type        = bool
  default     = true
}

variable "enable_access_logging" {
  description = "Enable CloudWatch access logging (requires account-level CloudWatch role)"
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

