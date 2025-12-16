output "function_name" {
  description = "Name of the Lambda function"
  value       = aws_lambda_function.function.function_name
}

output "function_arn" {
  description = "ARN of the Lambda function"
  value       = aws_lambda_function.function.arn
}

output "invoke_arn" {
  description = "Invoke ARN of the Lambda function (for API Gateway)"
  value       = aws_lambda_function.function.invoke_arn
}

output "qualified_arn" {
  description = "Qualified ARN of the Lambda function"
  value       = aws_lambda_function.function.qualified_arn
}

output "role_arn" {
  description = "ARN of the Lambda execution role"
  value       = aws_iam_role.lambda_execution_role.arn
}

output "role_name" {
  description = "Name of the Lambda execution role"
  value       = aws_iam_role.lambda_execution_role.name
}

output "log_group_name" {
  description = "Name of the CloudWatch log group"
  value       = aws_cloudwatch_log_group.lambda_log_group.name
}

output "log_group_arn" {
  description = "ARN of the CloudWatch log group"
  value       = aws_cloudwatch_log_group.lambda_log_group.arn
}

output "function_url" {
  description = "Lambda function URL (if created)"
  value       = var.create_function_url ? aws_lambda_function_url.function_url[0].function_url : null
}

output "alias_arn" {
  description = "ARN of the Lambda alias (if provisioned concurrency is enabled)"
  value       = var.provisioned_concurrent_executions > 0 ? aws_lambda_alias.live[0].arn : null
}

output "alias_invoke_arn" {
  description = "Invoke ARN of the Lambda alias (for use with provisioned concurrency)"
  value       = var.provisioned_concurrent_executions > 0 ? aws_lambda_alias.live[0].invoke_arn : aws_lambda_function.function.invoke_arn
}

