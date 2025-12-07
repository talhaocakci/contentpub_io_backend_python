# REST API Gateway Module - Enhanced for CRUD APIs

# REST API
resource "aws_api_gateway_rest_api" "api" {
  name        = var.api_name
  description = var.api_description

  endpoint_configuration {
    types = [var.endpoint_type]
  }

  tags = var.tags
}

# Cognito Authorizer
resource "aws_api_gateway_authorizer" "cognito" {
  count = var.enable_cognito_auth ? 1 : 0

  name            = "${var.api_name}-cognito-authorizer"
  rest_api_id     = aws_api_gateway_rest_api.api.id
  type            = "COGNITO_USER_POOLS"
  provider_arns   = [var.cognito_user_pool_arn]
  identity_source = "method.request.header.Authorization"
}

# ============================================================================
# SIMPLE ROUTES (single path, single method)
# ============================================================================

resource "aws_api_gateway_resource" "simple" {
  for_each = var.lambda_integrations

  rest_api_id = aws_api_gateway_rest_api.api.id
  parent_id   = aws_api_gateway_rest_api.api.root_resource_id
  path_part   = each.value.resource_path
}

resource "aws_api_gateway_method" "simple" {
  for_each = var.lambda_integrations

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.simple[each.key].id
  http_method   = each.value.http_method
  authorization = var.enable_cognito_auth && lookup(each.value, "require_auth", true) ? "COGNITO_USER_POOLS" : "NONE"
  authorizer_id = var.enable_cognito_auth && lookup(each.value, "require_auth", true) ? aws_api_gateway_authorizer.cognito[0].id : null

  request_parameters = lookup(each.value, "request_parameters", null)
}

resource "aws_api_gateway_integration" "simple" {
  for_each = var.lambda_integrations

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.simple[each.key].id
  http_method             = aws_api_gateway_method.simple[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = each.value.lambda_invoke_arn
}

resource "aws_lambda_permission" "simple" {
  for_each = var.lambda_integrations

  statement_id  = "AllowAPIGatewayInvoke-${each.key}"
  action        = "lambda:InvokeFunction"
  function_name = each.value.lambda_function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.api.execution_arn}/*/*"
}

# ============================================================================
# CRUD ROUTES (entity/{id} pattern with multiple methods)
# ============================================================================

# Parent resource (e.g., /products)
resource "aws_api_gateway_resource" "crud_parent" {
  for_each = var.crud_routes

  rest_api_id = aws_api_gateway_rest_api.api.id
  parent_id   = aws_api_gateway_rest_api.api.root_resource_id
  path_part   = each.value.resource_path
}

# Child resource with path parameter (e.g., /products/{id})
resource "aws_api_gateway_resource" "crud_child" {
  for_each = { for k, v in var.crud_routes : k => v if lookup(v, "has_id_param", true) }

  rest_api_id = aws_api_gateway_rest_api.api.id
  parent_id   = aws_api_gateway_resource.crud_parent[each.key].id
  path_part   = "{id}"
}

# Methods for parent (LIST, CREATE)
resource "aws_api_gateway_method" "crud_list" {
  for_each = { for k, v in var.crud_routes : k => v if contains(v.methods, "GET") }

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.crud_parent[each.key].id
  http_method   = "GET"
  authorization = var.enable_cognito_auth && lookup(each.value, "list_requires_auth", false) ? "COGNITO_USER_POOLS" : "NONE"
  authorizer_id = var.enable_cognito_auth && lookup(each.value, "list_requires_auth", false) ? aws_api_gateway_authorizer.cognito[0].id : null
}

resource "aws_api_gateway_method" "crud_create" {
  for_each = { for k, v in var.crud_routes : k => v if contains(v.methods, "POST") }

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.crud_parent[each.key].id
  http_method   = "POST"
  authorization = var.enable_cognito_auth && lookup(each.value, "write_requires_auth", true) ? "COGNITO_USER_POOLS" : "NONE"
  authorizer_id = var.enable_cognito_auth && lookup(each.value, "write_requires_auth", true) ? aws_api_gateway_authorizer.cognito[0].id : null
}

# Methods for child with ID (GET, PUT, DELETE)
resource "aws_api_gateway_method" "crud_get" {
  for_each = { for k, v in var.crud_routes : k => v if lookup(v, "has_id_param", true) && contains(v.methods, "GET") }

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.crud_child[each.key].id
  http_method   = "GET"
  authorization = var.enable_cognito_auth && lookup(each.value, "read_requires_auth", false) ? "COGNITO_USER_POOLS" : "NONE"
  authorizer_id = var.enable_cognito_auth && lookup(each.value, "read_requires_auth", false) ? aws_api_gateway_authorizer.cognito[0].id : null
}

resource "aws_api_gateway_method" "crud_update" {
  for_each = { for k, v in var.crud_routes : k => v if lookup(v, "has_id_param", true) && contains(v.methods, "PUT") }

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.crud_child[each.key].id
  http_method   = "PUT"
  authorization = var.enable_cognito_auth && lookup(each.value, "write_requires_auth", true) ? "COGNITO_USER_POOLS" : "NONE"
  authorizer_id = var.enable_cognito_auth && lookup(each.value, "write_requires_auth", true) ? aws_api_gateway_authorizer.cognito[0].id : null
}

resource "aws_api_gateway_method" "crud_delete" {
  for_each = { for k, v in var.crud_routes : k => v if lookup(v, "has_id_param", true) && contains(v.methods, "DELETE") }

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.crud_child[each.key].id
  http_method   = "DELETE"
  authorization = var.enable_cognito_auth && lookup(each.value, "write_requires_auth", true) ? "COGNITO_USER_POOLS" : "NONE"
  authorizer_id = var.enable_cognito_auth && lookup(each.value, "write_requires_auth", true) ? aws_api_gateway_authorizer.cognito[0].id : null
}

# Integrations for parent resources
resource "aws_api_gateway_integration" "crud_list" {
  for_each = { for k, v in var.crud_routes : k => v if contains(v.methods, "GET") }

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.crud_parent[each.key].id
  http_method             = aws_api_gateway_method.crud_list[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = each.value.lambda_invoke_arn
}

resource "aws_api_gateway_integration" "crud_create" {
  for_each = { for k, v in var.crud_routes : k => v if contains(v.methods, "POST") }

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.crud_parent[each.key].id
  http_method             = aws_api_gateway_method.crud_create[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = each.value.lambda_invoke_arn
}

# Integrations for child resources
resource "aws_api_gateway_integration" "crud_get" {
  for_each = { for k, v in var.crud_routes : k => v if lookup(v, "has_id_param", true) && contains(v.methods, "GET") }

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.crud_child[each.key].id
  http_method             = aws_api_gateway_method.crud_get[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = each.value.lambda_invoke_arn
}

resource "aws_api_gateway_integration" "crud_update" {
  for_each = { for k, v in var.crud_routes : k => v if lookup(v, "has_id_param", true) && contains(v.methods, "PUT") }

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.crud_child[each.key].id
  http_method             = aws_api_gateway_method.crud_update[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = each.value.lambda_invoke_arn
}

resource "aws_api_gateway_integration" "crud_delete" {
  for_each = { for k, v in var.crud_routes : k => v if lookup(v, "has_id_param", true) && contains(v.methods, "DELETE") }

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.crud_child[each.key].id
  http_method             = aws_api_gateway_method.crud_delete[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = each.value.lambda_invoke_arn
}

# Lambda permissions for CRUD routes
resource "aws_lambda_permission" "crud" {
  for_each = var.crud_routes

  statement_id  = "AllowAPIGatewayInvoke-crud-${each.key}"
  action        = "lambda:InvokeFunction"
  function_name = each.value.lambda_function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.api.execution_arn}/*/*"
}

# ============================================================================
# USER ROUTES (authenticated user endpoints)
# ============================================================================

# User parent resource
resource "aws_api_gateway_resource" "user_parent" {
  count = length(var.user_routes) > 0 ? 1 : 0

  rest_api_id = aws_api_gateway_rest_api.api.id
  parent_id   = aws_api_gateway_rest_api.api.root_resource_id
  path_part   = "user"
}

# User sub-resources
resource "aws_api_gateway_resource" "user_routes" {
  for_each = var.user_routes

  rest_api_id = aws_api_gateway_rest_api.api.id
  parent_id   = aws_api_gateway_resource.user_parent[0].id
  path_part   = each.value.path_part
}

# User routes with optional ID parameter
resource "aws_api_gateway_resource" "user_routes_id" {
  for_each = { for k, v in var.user_routes : k => v if lookup(v, "has_id_param", false) }

  rest_api_id = aws_api_gateway_rest_api.api.id
  parent_id   = aws_api_gateway_resource.user_routes[each.key].id
  path_part   = "{id}"
}

# Methods for user routes (GET on parent)
resource "aws_api_gateway_method" "user_get" {
  for_each = { for k, v in var.user_routes : k => v if contains(v.methods, "GET") }

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.user_routes[each.key].id
  http_method   = "GET"
  authorization = var.enable_cognito_auth ? "COGNITO_USER_POOLS" : "NONE"
  authorizer_id = var.enable_cognito_auth ? aws_api_gateway_authorizer.cognito[0].id : null
}

# Methods for user routes (POST on parent)
resource "aws_api_gateway_method" "user_post" {
  for_each = { for k, v in var.user_routes : k => v if contains(v.methods, "POST") }

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.user_routes[each.key].id
  http_method   = "POST"
  authorization = var.enable_cognito_auth ? "COGNITO_USER_POOLS" : "NONE"
  authorizer_id = var.enable_cognito_auth ? aws_api_gateway_authorizer.cognito[0].id : null
}

# Methods for user routes with ID (GET, PUT)
resource "aws_api_gateway_method" "user_get_id" {
  for_each = { for k, v in var.user_routes : k => v if lookup(v, "has_id_param", false) && contains(v.methods, "GET") }

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.user_routes_id[each.key].id
  http_method   = "GET"
  authorization = var.enable_cognito_auth ? "COGNITO_USER_POOLS" : "NONE"
  authorizer_id = var.enable_cognito_auth ? aws_api_gateway_authorizer.cognito[0].id : null
}

resource "aws_api_gateway_method" "user_put_id" {
  for_each = { for k, v in var.user_routes : k => v if lookup(v, "has_id_param", false) && contains(v.methods, "PUT") }

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.user_routes_id[each.key].id
  http_method   = "PUT"
  authorization = var.enable_cognito_auth ? "COGNITO_USER_POOLS" : "NONE"
  authorizer_id = var.enable_cognito_auth ? aws_api_gateway_authorizer.cognito[0].id : null
}

# Integrations for user routes
resource "aws_api_gateway_integration" "user_get" {
  for_each = { for k, v in var.user_routes : k => v if contains(v.methods, "GET") }

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.user_routes[each.key].id
  http_method             = aws_api_gateway_method.user_get[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = each.value.lambda_invoke_arn
}

resource "aws_api_gateway_integration" "user_post" {
  for_each = { for k, v in var.user_routes : k => v if contains(v.methods, "POST") }

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.user_routes[each.key].id
  http_method             = aws_api_gateway_method.user_post[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = each.value.lambda_invoke_arn
}

resource "aws_api_gateway_integration" "user_get_id" {
  for_each = { for k, v in var.user_routes : k => v if lookup(v, "has_id_param", false) && contains(v.methods, "GET") }

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.user_routes_id[each.key].id
  http_method             = aws_api_gateway_method.user_get_id[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = each.value.lambda_invoke_arn
}

resource "aws_api_gateway_integration" "user_put_id" {
  for_each = { for k, v in var.user_routes : k => v if lookup(v, "has_id_param", false) && contains(v.methods, "PUT") }

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.user_routes_id[each.key].id
  http_method             = aws_api_gateway_method.user_put_id[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = each.value.lambda_invoke_arn
}

# Lambda permissions for user routes
resource "aws_lambda_permission" "user" {
  for_each = var.user_routes

  statement_id  = "AllowAPIGatewayInvoke-user-${each.key}"
  action        = "lambda:InvokeFunction"
  function_name = each.value.lambda_function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.api.execution_arn}/*/*"
}

# ============================================================================
# ADMIN ROUTES (full CRUD operations)
# ============================================================================

resource "aws_api_gateway_resource" "admin_parent" {
  count = length(var.admin_routes) > 0 ? 1 : 0

  rest_api_id = aws_api_gateway_rest_api.api.id
  parent_id   = aws_api_gateway_rest_api.api.root_resource_id
  path_part   = "admin"
}

# Admin sub-resources (e.g., /admin/products)
resource "aws_api_gateway_resource" "admin_routes" {
  for_each = var.admin_routes

  rest_api_id = aws_api_gateway_rest_api.api.id
  parent_id   = aws_api_gateway_resource.admin_parent[0].id
  path_part   = each.value.path_part
}

# Admin routes with ID parameter (e.g., /admin/products/{id})
resource "aws_api_gateway_resource" "admin_routes_id" {
  for_each = { for k, v in var.admin_routes : k => v if lookup(v, "has_id_param", true) }

  rest_api_id = aws_api_gateway_rest_api.api.id
  parent_id   = aws_api_gateway_resource.admin_routes[each.key].id
  path_part   = "{id}"
}

# Methods for admin parent (GET list, POST create)
resource "aws_api_gateway_method" "admin_get" {
  for_each = { for k, v in var.admin_routes : k => v if contains(v.methods, "GET") }

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.admin_routes[each.key].id
  http_method   = "GET"
  authorization = var.enable_cognito_auth ? "COGNITO_USER_POOLS" : "NONE"
  authorizer_id = var.enable_cognito_auth ? aws_api_gateway_authorizer.cognito[0].id : null
}

resource "aws_api_gateway_method" "admin_post" {
  for_each = { for k, v in var.admin_routes : k => v if contains(v.methods, "POST") }

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.admin_routes[each.key].id
  http_method   = "POST"
  authorization = var.enable_cognito_auth ? "COGNITO_USER_POOLS" : "NONE"
  authorizer_id = var.enable_cognito_auth ? aws_api_gateway_authorizer.cognito[0].id : null
}

# Methods for admin with ID (GET one, PUT update, DELETE)
resource "aws_api_gateway_method" "admin_get_id" {
  for_each = { for k, v in var.admin_routes : k => v if lookup(v, "has_id_param", true) && contains(v.methods, "GET") }

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.admin_routes_id[each.key].id
  http_method   = "GET"
  authorization = var.enable_cognito_auth ? "COGNITO_USER_POOLS" : "NONE"
  authorizer_id = var.enable_cognito_auth ? aws_api_gateway_authorizer.cognito[0].id : null
}

resource "aws_api_gateway_method" "admin_put" {
  for_each = { for k, v in var.admin_routes : k => v if lookup(v, "has_id_param", true) && contains(v.methods, "PUT") }

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.admin_routes_id[each.key].id
  http_method   = "PUT"
  authorization = var.enable_cognito_auth ? "COGNITO_USER_POOLS" : "NONE"
  authorizer_id = var.enable_cognito_auth ? aws_api_gateway_authorizer.cognito[0].id : null
}

resource "aws_api_gateway_method" "admin_delete" {
  for_each = { for k, v in var.admin_routes : k => v if lookup(v, "has_id_param", true) && contains(v.methods, "DELETE") }

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.admin_routes_id[each.key].id
  http_method   = "DELETE"
  authorization = var.enable_cognito_auth ? "COGNITO_USER_POOLS" : "NONE"
  authorizer_id = var.enable_cognito_auth ? aws_api_gateway_authorizer.cognito[0].id : null
}

# Integrations for admin parent resources
resource "aws_api_gateway_integration" "admin_get" {
  for_each = { for k, v in var.admin_routes : k => v if contains(v.methods, "GET") }

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.admin_routes[each.key].id
  http_method             = aws_api_gateway_method.admin_get[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = each.value.lambda_invoke_arn
}

resource "aws_api_gateway_integration" "admin_post" {
  for_each = { for k, v in var.admin_routes : k => v if contains(v.methods, "POST") }

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.admin_routes[each.key].id
  http_method             = aws_api_gateway_method.admin_post[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = each.value.lambda_invoke_arn
}

# Integrations for admin resources with ID
resource "aws_api_gateway_integration" "admin_get_id" {
  for_each = { for k, v in var.admin_routes : k => v if lookup(v, "has_id_param", true) && contains(v.methods, "GET") }

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.admin_routes_id[each.key].id
  http_method             = aws_api_gateway_method.admin_get_id[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = each.value.lambda_invoke_arn
}

resource "aws_api_gateway_integration" "admin_put" {
  for_each = { for k, v in var.admin_routes : k => v if lookup(v, "has_id_param", true) && contains(v.methods, "PUT") }

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.admin_routes_id[each.key].id
  http_method             = aws_api_gateway_method.admin_put[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = each.value.lambda_invoke_arn
}

resource "aws_api_gateway_integration" "admin_delete" {
  for_each = { for k, v in var.admin_routes : k => v if lookup(v, "has_id_param", true) && contains(v.methods, "DELETE") }

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.admin_routes_id[each.key].id
  http_method             = aws_api_gateway_method.admin_delete[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = each.value.lambda_invoke_arn
}

# Lambda permissions for admin routes
resource "aws_lambda_permission" "admin" {
  for_each = var.admin_routes

  statement_id  = "AllowAPIGatewayInvoke-admin-${each.key}"
  action        = "lambda:InvokeFunction"
  function_name = each.value.lambda_function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.api.execution_arn}/*/*"
}

# CORS for admin parent resources
resource "aws_api_gateway_method" "admin_options" {
  for_each = var.enable_cors ? var.admin_routes : {}

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.admin_routes[each.key].id
  http_method   = "OPTIONS"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "admin_options" {
  for_each = var.enable_cors ? var.admin_routes : {}

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = aws_api_gateway_resource.admin_routes[each.key].id
  http_method = aws_api_gateway_method.admin_options[each.key].http_method
  type        = "MOCK"

  request_templates = {
    "application/json" = "{\"statusCode\": 200}"
  }
}

resource "aws_api_gateway_method_response" "admin_options" {
  for_each = var.enable_cors ? var.admin_routes : {}

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = aws_api_gateway_resource.admin_routes[each.key].id
  http_method = aws_api_gateway_method.admin_options[each.key].http_method
  status_code = "200"

  response_models = { "application/json" = "Empty" }

  response_parameters = {
    "method.response.header.Access-Control-Allow-Headers" = true
    "method.response.header.Access-Control-Allow-Methods" = true
    "method.response.header.Access-Control-Allow-Origin"  = true
  }
}

resource "aws_api_gateway_integration_response" "admin_options" {
  for_each = var.enable_cors ? var.admin_routes : {}

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = aws_api_gateway_resource.admin_routes[each.key].id
  http_method = aws_api_gateway_method.admin_options[each.key].http_method
  status_code = "200"

  response_parameters = {
    "method.response.header.Access-Control-Allow-Headers" = "'Content-Type,X-Amz-Date,Authorization,X-Api-Key,X-Amz-Security-Token'"
    "method.response.header.Access-Control-Allow-Methods" = "'GET,OPTIONS,POST,PUT,DELETE'"
    "method.response.header.Access-Control-Allow-Origin"  = "'*'"
  }

  depends_on = [
    aws_api_gateway_method_response.admin_options,
    aws_api_gateway_integration.admin_options
  ]
}

# CORS for admin child resources (with ID)
resource "aws_api_gateway_method" "admin_id_options" {
  for_each = var.enable_cors ? { for k, v in var.admin_routes : k => v if lookup(v, "has_id_param", true) } : {}

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.admin_routes_id[each.key].id
  http_method   = "OPTIONS"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "admin_id_options" {
  for_each = var.enable_cors ? { for k, v in var.admin_routes : k => v if lookup(v, "has_id_param", true) } : {}

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = aws_api_gateway_resource.admin_routes_id[each.key].id
  http_method = aws_api_gateway_method.admin_id_options[each.key].http_method
  type        = "MOCK"

  request_templates = {
    "application/json" = "{\"statusCode\": 200}"
  }
}

resource "aws_api_gateway_method_response" "admin_id_options" {
  for_each = var.enable_cors ? { for k, v in var.admin_routes : k => v if lookup(v, "has_id_param", true) } : {}

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = aws_api_gateway_resource.admin_routes_id[each.key].id
  http_method = aws_api_gateway_method.admin_id_options[each.key].http_method
  status_code = "200"

  response_models = { "application/json" = "Empty" }

  response_parameters = {
    "method.response.header.Access-Control-Allow-Headers" = true
    "method.response.header.Access-Control-Allow-Methods" = true
    "method.response.header.Access-Control-Allow-Origin"  = true
  }
}

resource "aws_api_gateway_integration_response" "admin_id_options" {
  for_each = var.enable_cors ? { for k, v in var.admin_routes : k => v if lookup(v, "has_id_param", true) } : {}

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = aws_api_gateway_resource.admin_routes_id[each.key].id
  http_method = aws_api_gateway_method.admin_id_options[each.key].http_method
  status_code = "200"

  response_parameters = {
    "method.response.header.Access-Control-Allow-Headers" = "'Content-Type,X-Amz-Date,Authorization,X-Api-Key,X-Amz-Security-Token'"
    "method.response.header.Access-Control-Allow-Methods" = "'GET,OPTIONS,POST,PUT,DELETE'"
    "method.response.header.Access-Control-Allow-Origin"  = "'*'"
  }

  depends_on = [
    aws_api_gateway_method_response.admin_id_options,
    aws_api_gateway_integration.admin_id_options
  ]
}

# ============================================================================
# CORS (for all resources)
# ============================================================================

# CORS for simple resources
resource "aws_api_gateway_method" "simple_options" {
  for_each = var.enable_cors ? var.lambda_integrations : {}

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.simple[each.key].id
  http_method   = "OPTIONS"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "simple_options" {
  for_each = var.enable_cors ? var.lambda_integrations : {}

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = aws_api_gateway_resource.simple[each.key].id
  http_method = aws_api_gateway_method.simple_options[each.key].http_method
  type        = "MOCK"

  request_templates = {
    "application/json" = "{\"statusCode\": 200}"
  }
}

resource "aws_api_gateway_method_response" "simple_options" {
  for_each = var.enable_cors ? var.lambda_integrations : {}

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = aws_api_gateway_resource.simple[each.key].id
  http_method = aws_api_gateway_method.simple_options[each.key].http_method
  status_code = "200"

  response_models = {
    "application/json" = "Empty"
  }

  response_parameters = {
    "method.response.header.Access-Control-Allow-Headers" = true
    "method.response.header.Access-Control-Allow-Methods" = true
    "method.response.header.Access-Control-Allow-Origin"  = true
  }
}

resource "aws_api_gateway_integration_response" "simple_options" {
  for_each = var.enable_cors ? var.lambda_integrations : {}

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = aws_api_gateway_resource.simple[each.key].id
  http_method = aws_api_gateway_method.simple_options[each.key].http_method
  status_code = aws_api_gateway_method_response.simple_options[each.key].status_code

  response_parameters = {
    "method.response.header.Access-Control-Allow-Headers" = "'Content-Type,X-Amz-Date,Authorization,X-Api-Key,X-Amz-Security-Token'"
    "method.response.header.Access-Control-Allow-Methods" = "'GET,OPTIONS,POST,PUT,DELETE'"
    "method.response.header.Access-Control-Allow-Origin"  = "'*'"
  }
}

# CORS for CRUD parent resources
resource "aws_api_gateway_method" "crud_parent_options" {
  for_each = var.enable_cors ? var.crud_routes : {}

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.crud_parent[each.key].id
  http_method   = "OPTIONS"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "crud_parent_options" {
  for_each = var.enable_cors ? var.crud_routes : {}

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = aws_api_gateway_resource.crud_parent[each.key].id
  http_method = aws_api_gateway_method.crud_parent_options[each.key].http_method
  type        = "MOCK"

  request_templates = {
    "application/json" = "{\"statusCode\": 200}"
  }
}

resource "aws_api_gateway_method_response" "crud_parent_options" {
  for_each = var.enable_cors ? var.crud_routes : {}

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = aws_api_gateway_resource.crud_parent[each.key].id
  http_method = aws_api_gateway_method.crud_parent_options[each.key].http_method
  status_code = "200"

  response_models = { "application/json" = "Empty" }

  response_parameters = {
    "method.response.header.Access-Control-Allow-Headers" = true
    "method.response.header.Access-Control-Allow-Methods" = true
    "method.response.header.Access-Control-Allow-Origin"  = true
  }
}

resource "aws_api_gateway_integration_response" "crud_parent_options" {
  for_each = var.enable_cors ? var.crud_routes : {}

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = aws_api_gateway_resource.crud_parent[each.key].id
  http_method = aws_api_gateway_method.crud_parent_options[each.key].http_method
  status_code = "200"

  response_parameters = {
    "method.response.header.Access-Control-Allow-Headers" = "'Content-Type,X-Amz-Date,Authorization,X-Api-Key,X-Amz-Security-Token'"
    "method.response.header.Access-Control-Allow-Methods" = "'GET,OPTIONS,POST,PUT,DELETE'"
    "method.response.header.Access-Control-Allow-Origin"  = "'*'"
  }

  depends_on = [
    aws_api_gateway_method_response.crud_parent_options,
    aws_api_gateway_integration.crud_parent_options
  ]
}

# CORS for CRUD child resources
resource "aws_api_gateway_method" "crud_child_options" {
  for_each = var.enable_cors ? { for k, v in var.crud_routes : k => v if lookup(v, "has_id_param", true) } : {}

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = aws_api_gateway_resource.crud_child[each.key].id
  http_method   = "OPTIONS"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "crud_child_options" {
  for_each = var.enable_cors ? { for k, v in var.crud_routes : k => v if lookup(v, "has_id_param", true) } : {}

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = aws_api_gateway_resource.crud_child[each.key].id
  http_method = aws_api_gateway_method.crud_child_options[each.key].http_method
  type        = "MOCK"

  request_templates = {
    "application/json" = "{\"statusCode\": 200}"
  }
}

resource "aws_api_gateway_method_response" "crud_child_options" {
  for_each = var.enable_cors ? { for k, v in var.crud_routes : k => v if lookup(v, "has_id_param", true) } : {}

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = aws_api_gateway_resource.crud_child[each.key].id
  http_method = aws_api_gateway_method.crud_child_options[each.key].http_method
  status_code = "200"

  response_models = { "application/json" = "Empty" }

  response_parameters = {
    "method.response.header.Access-Control-Allow-Headers" = true
    "method.response.header.Access-Control-Allow-Methods" = true
    "method.response.header.Access-Control-Allow-Origin"  = true
  }
}

resource "aws_api_gateway_integration_response" "crud_child_options" {
  for_each = var.enable_cors ? { for k, v in var.crud_routes : k => v if lookup(v, "has_id_param", true) } : {}

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = aws_api_gateway_resource.crud_child[each.key].id
  http_method = aws_api_gateway_method.crud_child_options[each.key].http_method
  status_code = "200"

  response_parameters = {
    "method.response.header.Access-Control-Allow-Headers" = "'Content-Type,X-Amz-Date,Authorization,X-Api-Key,X-Amz-Security-Token'"
    "method.response.header.Access-Control-Allow-Methods" = "'GET,OPTIONS,POST,PUT,DELETE'"
    "method.response.header.Access-Control-Allow-Origin"  = "'*'"
  }

  depends_on = [
    aws_api_gateway_method_response.crud_child_options,
    aws_api_gateway_integration.crud_child_options
  ]
}

# ============================================================================
# DEPLOYMENT
# ============================================================================

resource "aws_api_gateway_deployment" "deployment" {
  rest_api_id = aws_api_gateway_rest_api.api.id

  triggers = {
    # Force redeployment when any resource changes
    redeployment = sha1(jsonencode([
      aws_api_gateway_resource.simple,
      aws_api_gateway_method.simple,
      aws_api_gateway_integration.simple,
      aws_api_gateway_resource.crud_parent,
      aws_api_gateway_resource.crud_child,
      aws_api_gateway_method.crud_list,
      aws_api_gateway_method.crud_create,
      aws_api_gateway_method.crud_get,
      aws_api_gateway_method.crud_update,
      aws_api_gateway_method.crud_delete,
      aws_api_gateway_integration.crud_list,
      aws_api_gateway_integration.crud_create,
      aws_api_gateway_integration.crud_get,
      aws_api_gateway_integration.crud_update,
      aws_api_gateway_integration.crud_delete,
      aws_api_gateway_resource.user_routes,
      aws_api_gateway_method.user_get,
      aws_api_gateway_method.user_post,
      aws_api_gateway_integration.user_get,
      aws_api_gateway_integration.user_post,
      aws_api_gateway_resource.admin_routes,
      aws_api_gateway_resource.admin_routes_id,
      aws_api_gateway_method.admin_get,
      aws_api_gateway_method.admin_post,
      aws_api_gateway_method.admin_get_id,
      aws_api_gateway_method.admin_put,
      aws_api_gateway_method.admin_delete,
      aws_api_gateway_integration.admin_get,
      aws_api_gateway_integration.admin_post,
      aws_api_gateway_integration.admin_get_id,
      aws_api_gateway_integration.admin_put,
      aws_api_gateway_integration.admin_delete,
      # CORS
      aws_api_gateway_method.crud_parent_options,
      aws_api_gateway_integration.crud_parent_options,
      aws_api_gateway_method.crud_child_options,
      aws_api_gateway_integration.crud_child_options,
      aws_api_gateway_method.admin_options,
      aws_api_gateway_integration.admin_options,
      aws_api_gateway_method.admin_id_options,
      aws_api_gateway_integration.admin_id_options,
    ]))
  }

  lifecycle {
    create_before_destroy = true
  }

  depends_on = [
    aws_api_gateway_method.simple,
    aws_api_gateway_integration.simple,
    aws_api_gateway_method.crud_list,
    aws_api_gateway_method.crud_create,
    aws_api_gateway_method.crud_get,
    aws_api_gateway_method.crud_update,
    aws_api_gateway_method.crud_delete,
    aws_api_gateway_integration.crud_list,
    aws_api_gateway_integration.crud_create,
    aws_api_gateway_integration.crud_get,
    aws_api_gateway_integration.crud_update,
    aws_api_gateway_integration.crud_delete,
    aws_api_gateway_method.user_get,
    aws_api_gateway_method.user_post,
    aws_api_gateway_method.user_get_id,
    aws_api_gateway_method.user_put_id,
    aws_api_gateway_integration.user_get,
    aws_api_gateway_integration.user_post,
    aws_api_gateway_integration.user_get_id,
    aws_api_gateway_integration.user_put_id,
    aws_api_gateway_method.admin_get,
    aws_api_gateway_method.admin_post,
    aws_api_gateway_method.admin_get_id,
    aws_api_gateway_method.admin_put,
    aws_api_gateway_method.admin_delete,
    aws_api_gateway_integration.admin_get,
    aws_api_gateway_integration.admin_post,
    aws_api_gateway_integration.admin_get_id,
    aws_api_gateway_integration.admin_put,
    aws_api_gateway_integration.admin_delete,
  ]
}

resource "aws_api_gateway_stage" "stage" {
  deployment_id = aws_api_gateway_deployment.deployment.id
  rest_api_id   = aws_api_gateway_rest_api.api.id
  stage_name    = var.stage_name

  dynamic "access_log_settings" {
    for_each = var.enable_access_logging ? [1] : []
    content {
      destination_arn = aws_cloudwatch_log_group.api_logs[0].arn
      format = jsonencode({
        requestId        = "$context.requestId"
        sourceIp         = "$context.identity.sourceIp"
        requestTime      = "$context.requestTime"
        protocol         = "$context.protocol"
        httpMethod       = "$context.httpMethod"
        resourcePath     = "$context.resourcePath"
        routeKey         = "$context.routeKey"
        status           = "$context.status"
        responseLength   = "$context.responseLength"
        integrationError = "$context.integrationErrorMessage"
      })
    }
  }

  tags = var.tags
}

resource "aws_cloudwatch_log_group" "api_logs" {
  count = var.enable_access_logging ? 1 : 0

  name              = "/aws/api-gateway/${var.api_name}"
  retention_in_days = var.log_retention_days

  tags = var.tags
}
