output "api_id" {
  description = "ID of the HTTP API"
  value       = aws_apigatewayv2_api.api.id
}

output "api_arn" {
  description = "ARN of the HTTP API"
  value       = aws_apigatewayv2_api.api.arn
}

output "api_endpoint" {
  description = "Endpoint URL of the HTTP API"
  value       = aws_apigatewayv2_stage.stage.invoke_url
}

output "execution_arn" {
  description = "Execution ARN of the HTTP API"
  value       = aws_apigatewayv2_api.api.execution_arn
}

output "stage_name" {
  description = "Name of the deployed stage"
  value       = aws_apigatewayv2_stage.stage.name
}

output "stage_id" {
  description = "ID of the deployed stage"
  value       = aws_apigatewayv2_stage.stage.id
}

