output "cluster_id" {
  description = "ID of the Aurora cluster"
  value       = aws_rds_cluster.main.id
}

output "cluster_arn" {
  description = "ARN of the Aurora cluster"
  value       = aws_rds_cluster.main.arn
}

output "cluster_endpoint" {
  description = "Writer endpoint of the Aurora cluster"
  value       = aws_rds_cluster.main.endpoint
}

output "cluster_reader_endpoint" {
  description = "Reader endpoint of the Aurora cluster"
  value       = aws_rds_cluster.main.reader_endpoint
}

output "cluster_port" {
  description = "Port of the Aurora cluster"
  value       = aws_rds_cluster.main.port
}

output "database_name" {
  description = "Name of the default database"
  value       = aws_rds_cluster.main.database_name
}

output "master_username" {
  description = "Master username"
  value       = aws_rds_cluster.main.master_username
}

output "security_group_id" {
  description = "ID of the Aurora security group"
  value       = aws_security_group.aurora.id
}

# Secrets Manager
output "credentials_secret_arn" {
  description = "ARN of the Secrets Manager secret containing DB credentials"
  value       = aws_secretsmanager_secret.db_credentials.arn
}

output "credentials_secret_name" {
  description = "Name of the Secrets Manager secret"
  value       = aws_secretsmanager_secret.db_credentials.name
}

# RDS Proxy outputs
output "proxy_endpoint" {
  description = "Endpoint of the RDS Proxy (use this for Lambda connections)"
  value       = var.create_rds_proxy ? aws_db_proxy.main[0].endpoint : null
}

output "proxy_arn" {
  description = "ARN of the RDS Proxy"
  value       = var.create_rds_proxy ? aws_db_proxy.main[0].arn : null
}

output "proxy_security_group_id" {
  description = "ID of the RDS Proxy security group"
  value       = var.create_rds_proxy ? aws_security_group.rds_proxy[0].id : null
}

# Connection strings
output "connection_string" {
  description = "PostgreSQL connection string (direct to Aurora)"
  value       = "postgresql://${aws_rds_cluster.main.master_username}@${aws_rds_cluster.main.endpoint}:${aws_rds_cluster.main.port}/${aws_rds_cluster.main.database_name}"
  sensitive   = true
}

output "proxy_connection_string" {
  description = "PostgreSQL connection string (via RDS Proxy)"
  value       = var.create_rds_proxy ? "postgresql://${aws_rds_cluster.main.master_username}@${aws_db_proxy.main[0].endpoint}:${aws_rds_cluster.main.port}/${aws_rds_cluster.main.database_name}" : null
  sensitive   = true
}

