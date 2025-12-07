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
  description = "Map of simple Lambda integrations (single path, single method)"
  type = map(object({
    http_method          = string
    resource_path        = string
    lambda_invoke_arn    = string
    lambda_function_name = string
    request_parameters   = optional(map(bool))
    require_auth         = optional(bool, true)
  }))
  default = {}
}

variable "crud_routes" {
  description = "Map of CRUD routes with entity/{id} pattern"
  type = map(object({
    resource_path        = string
    methods              = list(string)  # e.g., ["GET", "POST", "PUT", "DELETE"]
    lambda_invoke_arn    = string
    lambda_function_name = string
    has_id_param         = optional(bool, true)
    list_requires_auth   = optional(bool, false)  # GET /entity (list)
    read_requires_auth   = optional(bool, false)  # GET /entity/{id}
    write_requires_auth  = optional(bool, true)   # POST, PUT, DELETE
  }))
  default = {}
}

variable "user_routes" {
  description = "Map of authenticated user routes under /user prefix"
  type = map(object({
    path_part            = string
    methods              = list(string)
    lambda_invoke_arn    = string
    lambda_function_name = string
    has_id_param         = optional(bool, false)
  }))
  default = {}
}

variable "admin_routes" {
  description = "Map of admin routes under /admin prefix with full CRUD support"
  type = map(object({
    path_part            = string
    methods              = list(string)  # e.g., ["GET", "POST", "PUT", "DELETE"]
    lambda_invoke_arn    = string
    lambda_function_name = string
    has_id_param         = optional(bool, true)  # Whether to create /{id} child resource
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
