# HTTP API Gateway Module (API Gateway v2)

# HTTP API
resource "aws_apigatewayv2_api" "api" {
  name          = var.api_name
  description   = var.api_description
  protocol_type = "HTTP"

  cors_configuration {
    allow_credentials = var.cors_allow_credentials
    allow_headers     = var.cors_allow_headers
    allow_methods     = var.cors_allow_methods
    allow_origins     = var.cors_allow_origins
    expose_headers    = var.cors_expose_headers
    max_age           = var.cors_max_age
  }

  tags = var.tags
}

# Lambda Integrations
resource "aws_apigatewayv2_integration" "integrations" {
  for_each = var.lambda_integrations

  api_id                 = aws_apigatewayv2_api.api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = each.value.lambda_invoke_arn
  integration_method     = "POST"
  payload_format_version = "2.0"
}

# Routes
resource "aws_apigatewayv2_route" "routes" {
  for_each = var.lambda_integrations

  api_id    = aws_apigatewayv2_api.api.id
  route_key = each.value.route_key
  target    = "integrations/${aws_apigatewayv2_integration.integrations[each.key].id}"

  # Per-route authorization: use JWT if auth is enabled globally AND route requires auth
  authorization_type = (var.enable_jwt_auth && lookup(each.value, "requires_auth", true)) ? "JWT" : "NONE"
  authorizer_id      = (var.enable_jwt_auth && lookup(each.value, "requires_auth", true)) ? aws_apigatewayv2_authorizer.jwt[0].id : null
}

# Lambda Permissions for HTTP API Gateway
resource "aws_lambda_permission" "api_gateway_permissions" {
  for_each = var.lambda_integrations

  statement_id  = "AllowHTTPAPIGatewayInvoke-${each.key}"
  action        = "lambda:InvokeFunction"
  function_name = each.value.lambda_function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.api.execution_arn}/*/*"
}

# JWT Authorizer (optional - for Cognito or other JWT providers)
resource "aws_apigatewayv2_authorizer" "jwt" {
  count = var.enable_jwt_auth ? 1 : 0

  api_id           = aws_apigatewayv2_api.api.id
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]
  name             = "${var.api_name}-jwt-authorizer"

  jwt_configuration {
    audience = var.jwt_audience
    issuer   = var.jwt_issuer
  }
}

# Stage
resource "aws_apigatewayv2_stage" "stage" {
  api_id      = aws_apigatewayv2_api.api.id
  name        = var.stage_name
  auto_deploy = var.auto_deploy

  dynamic "access_log_settings" {
    for_each = var.enable_access_logging ? [1] : []
    content {
      destination_arn = aws_cloudwatch_log_group.api_logs[0].arn
      format = jsonencode({
        requestId         = "$context.requestId"
        sourceIp          = "$context.identity.sourceIp"
        requestTime       = "$context.requestTime"
        protocol          = "$context.protocol"
        httpMethod        = "$context.httpMethod"
        resourcePath      = "$context.resourcePath"
        routeKey          = "$context.routeKey"
        status            = "$context.status"
        responseLength    = "$context.responseLength"
        integrationError  = "$context.integrationErrorMessage"
      })
    }
  }

  default_route_settings {
    throttling_burst_limit = var.throttling_burst_limit
    throttling_rate_limit  = var.throttling_rate_limit
  }

  tags = var.tags
}

# CloudWatch Log Group for HTTP API Gateway (only if logging enabled)
resource "aws_cloudwatch_log_group" "api_logs" {
  count = var.enable_access_logging ? 1 : 0

  name              = "/aws/api-gateway/${var.api_name}"
  retention_in_days = var.log_retention_days

  tags = var.tags
}

