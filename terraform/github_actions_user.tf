# GitHub Actions OIDC Authentication for Expo Web Deployment
# Uses OpenID Connect for secure, keyless authentication

# OIDC provider for GitHub Actions
resource "aws_iam_openid_connect_provider" "github_actions" {
  url = "https://token.actions.githubusercontent.com"

  client_id_list = [
    "sts.amazonaws.com"
  ]

  thumbprint_list = [
    "6938fd4d98bab03faadb97b34396831e3780aea1",
    "1c58a3a8518e8759bf075b76b750d4f2df264fcd"
  ]

  tags = local.common_tags
}

# IAM role for GitHub Actions to assume
resource "aws_iam_role" "github_actions_expo" {
  name = "${var.project_name}-github-actions-expo-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Federated = aws_iam_openid_connect_provider.github_actions.arn
        }
        Action = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          }
          StringLike = {
            # Replace with your GitHub org/repo
            # Format: "repo:OWNER/REPO:*" or "repo:OWNER/REPO:ref:refs/heads/main"
            "token.actions.githubusercontent.com:sub" = "repo:${var.github_repo}:*"
          }
        }
      }
    ]
  })

  tags = local.common_tags
}

# Policy for S3 upload and CloudFront invalidation
resource "aws_iam_role_policy" "github_actions_expo_deploy" {
  name = "ExpoWebDeploymentPolicy"
  role = aws_iam_role.github_actions_expo.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "S3Upload"
        Effect = "Allow"
        Action = [
          "s3:PutObject",
          "s3:PutObjectAcl",
          "s3:GetObject",
          "s3:DeleteObject",
          "s3:ListBucket"
        ]
        Resource = [
          aws_s3_bucket.expo_web.arn,
          "${aws_s3_bucket.expo_web.arn}/*"
        ]
      },
      {
        Sid    = "CloudFrontInvalidation"
        Effect = "Allow"
        Action = [
          "cloudfront:CreateInvalidation",
          "cloudfront:GetInvalidation",
          "cloudfront:ListInvalidations"
        ]
        Resource = aws_cloudfront_distribution.expo_web.arn
      }
    ]
  })
}

# Outputs for GitHub Actions configuration
output "github_actions_role_arn" {
  description = "IAM Role ARN for GitHub Actions OIDC (add to GitHub workflow)"
  value       = aws_iam_role.github_actions_expo.arn
}

