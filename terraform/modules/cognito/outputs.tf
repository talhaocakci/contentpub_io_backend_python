output "user_pool_id" {
  description = "ID of the Cognito user pool"
  value       = aws_cognito_user_pool.pool.id
}

output "user_pool_arn" {
  description = "ARN of the Cognito user pool"
  value       = aws_cognito_user_pool.pool.arn
}

output "user_pool_endpoint" {
  description = "Endpoint of the Cognito user pool"
  value       = aws_cognito_user_pool.pool.endpoint
}

# Web Client Outputs
output "web_client_id" {
  description = "ID of the Cognito web client"
  value       = aws_cognito_user_pool_client.web_client.id
}

output "web_client_name" {
  description = "Name of the Cognito web client"
  value       = aws_cognito_user_pool_client.web_client.name
}

# Mobile Client Outputs
output "mobile_client_id" {
  description = "ID of the Cognito mobile client"
  value       = aws_cognito_user_pool_client.mobile_client.id
}

output "mobile_client_name" {
  description = "Name of the Cognito mobile client"
  value       = aws_cognito_user_pool_client.mobile_client.name
}

# Legacy output for backwards compatibility
output "user_pool_client_id" {
  description = "ID of the Cognito web client (deprecated, use web_client_id)"
  value       = aws_cognito_user_pool_client.web_client.id
}

output "user_pool_domain" {
  description = "Domain of the Cognito user pool"
  value       = var.user_pool_domain != null ? aws_cognito_user_pool_domain.domain[0].domain : null
}

output "identity_pool_id" {
  description = "ID of the Cognito identity pool"
  value       = var.create_identity_pool ? aws_cognito_identity_pool.identity_pool[0].id : null
}

output "authenticated_role_arn" {
  description = "ARN of the authenticated IAM role"
  value       = var.create_identity_pool ? aws_iam_role.authenticated[0].arn : null
}

output "unauthenticated_role_arn" {
  description = "ARN of the unauthenticated IAM role"
  value       = var.create_identity_pool && var.allow_unauthenticated_identities ? aws_iam_role.unauthenticated[0].arn : null
}

