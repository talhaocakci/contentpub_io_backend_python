# Expo Web App Frontend Infrastructure
# S3 + CloudFront + ACM for hosting React Native Web app

# S3 bucket for hosting Expo web build
resource "aws_s3_bucket" "expo_web" {
  bucket = var.expo_web_bucket_name
  
  tags = local.common_tags
}

# Enable versioning for rollback capability
resource "aws_s3_bucket_versioning" "expo_web" {
  bucket = aws_s3_bucket.expo_web.id
  
  versioning_configuration {
    status = "Enabled"
  }
}

# Block public access (CloudFront will access via OAI)
resource "aws_s3_bucket_public_access_block" "expo_web" {
  bucket = aws_s3_bucket.expo_web.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# CloudFront Origin Access Identity
resource "aws_cloudfront_origin_access_identity" "expo_web" {
  comment = "OAI for ${var.project_name} Expo web app"
}

# S3 bucket policy to allow CloudFront access
resource "aws_s3_bucket_policy" "expo_web" {
  bucket = aws_s3_bucket.expo_web.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "AllowCloudFrontOAI"
        Effect = "Allow"
        Principal = {
          AWS = aws_cloudfront_origin_access_identity.expo_web.iam_arn
        }
        Action   = "s3:GetObject"
        Resource = "${aws_s3_bucket.expo_web.arn}/*"
      }
    ]
  })
}

# ACM Certificate for custom domain (must be in us-east-1 for CloudFront)
resource "aws_acm_certificate" "expo_web" {
  provider = aws.us_east_1  # CloudFront requires us-east-1

  domain_name       = var.expo_web_domain
  validation_method = "DNS"

  tags = local.common_tags

  lifecycle {
    create_before_destroy = true
  }
}

# Output validation records (you need to add these to your DNS)
output "acm_validation_records" {
  description = "Add these DNS records to validate the ACM certificate"
  value = {
    for dvo in aws_acm_certificate.expo_web.domain_validation_options : dvo.domain_name => {
      name   = dvo.resource_record_name
      type   = dvo.resource_record_type
      value  = dvo.resource_record_value
    }
  }
}

# ACM Certificate Validation (waits for DNS validation)
# NOTE: This will timeout after 75 minutes if DNS records are not added
resource "aws_acm_certificate_validation" "expo_web" {
  provider = aws.us_east_1

  certificate_arn = aws_acm_certificate.expo_web.arn

  timeouts {
    create = "75m"
  }
}

# CloudFront distribution
resource "aws_cloudfront_distribution" "expo_web" {
  enabled             = true
  is_ipv6_enabled     = true
  default_root_object = "index.html"
  aliases             = [var.expo_web_domain]
  price_class         = "PriceClass_100"  # US, Canada, Europe
  comment             = "${var.project_name} Expo Web App"

  origin {
    domain_name = aws_s3_bucket.expo_web.bucket_regional_domain_name
    origin_id   = "S3-${aws_s3_bucket.expo_web.id}"

    s3_origin_config {
      origin_access_identity = aws_cloudfront_origin_access_identity.expo_web.cloudfront_access_identity_path
    }
  }

  default_cache_behavior {
    allowed_methods  = ["GET", "HEAD", "OPTIONS"]
    cached_methods   = ["GET", "HEAD"]
    target_origin_id = "S3-${aws_s3_bucket.expo_web.id}"

    forwarded_values {
      query_string = false
      cookies {
        forward = "none"
      }
    }

    viewer_protocol_policy = "redirect-to-https"
    min_ttl                = 0
    default_ttl            = 3600
    max_ttl                = 86400
    compress               = true
  }

  # Custom error response for SPA routing
  custom_error_response {
    error_code         = 404
    response_code      = 200
    response_page_path = "/index.html"
  }

  custom_error_response {
    error_code         = 403
    response_code      = 200
    response_page_path = "/index.html"
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    acm_certificate_arn      = aws_acm_certificate_validation.expo_web.certificate_arn
    ssl_support_method       = "sni-only"
    minimum_protocol_version = "TLSv1.2_2021"
  }

  tags = local.common_tags

  depends_on = [aws_acm_certificate_validation.expo_web]
}

# Outputs
output "expo_web_bucket_name" {
  description = "S3 bucket name for Expo web app"
  value       = aws_s3_bucket.expo_web.id
}

output "expo_web_cloudfront_id" {
  description = "CloudFront distribution ID"
  value       = aws_cloudfront_distribution.expo_web.id
}

output "expo_web_cloudfront_domain" {
  description = "CloudFront domain name"
  value       = aws_cloudfront_distribution.expo_web.domain_name
}

output "expo_web_domain" {
  description = "Custom domain for Expo web app"
  value       = var.expo_web_domain
}

output "expo_web_url" {
  description = "Full URL to Expo web app"
  value       = "https://${var.expo_web_domain}"
}

output "acm_certificate_arn" {
  description = "ARN of the ACM certificate"
  value       = aws_acm_certificate.expo_web.arn
}

