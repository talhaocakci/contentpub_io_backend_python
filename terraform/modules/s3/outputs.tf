output "bucket_name" {
  description = "Name of the S3 bucket"
  value       = aws_s3_bucket.bucket.id
}

output "bucket_arn" {
  description = "ARN of the S3 bucket"
  value       = aws_s3_bucket.bucket.arn
}

output "bucket_domain_name" {
  description = "Bucket domain name"
  value       = aws_s3_bucket.bucket.bucket_domain_name
}

output "bucket_regional_domain_name" {
  description = "Regional domain name of the bucket"
  value       = aws_s3_bucket.bucket.bucket_regional_domain_name
}

output "bucket_region" {
  description = "Region where the bucket is located"
  value       = aws_s3_bucket.bucket.region
}

output "public_access_block_id" {
  description = "ID of the public access block configuration"
  value       = aws_s3_bucket_public_access_block.public_access.id
}

