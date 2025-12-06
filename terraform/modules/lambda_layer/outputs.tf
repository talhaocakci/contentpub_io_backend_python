output "layer_arn" {
  description = "ARN of the Lambda layer (includes version)"
  value       = aws_lambda_layer_version.layer.arn
}

output "layer_name" {
  description = "Name of the Lambda layer"
  value       = aws_lambda_layer_version.layer.layer_name
}

output "layer_version" {
  description = "Version of the Lambda layer"
  value       = aws_lambda_layer_version.layer.version
}

output "layer_arn_without_version" {
  description = "ARN of the Lambda layer (without version)"
  value       = aws_lambda_layer_version.layer.layer_arn
}

