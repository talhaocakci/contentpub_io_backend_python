#!/bin/bash
# Script to upload placeholder index.html to S3 for testing

set -e

echo "🚀 Uploading placeholder to S3..."

# Get bucket name from Terraform output
BUCKET_NAME=$(cd ../terraform && terraform output -raw expo_web_bucket_name 2>/dev/null)

if [ -z "$BUCKET_NAME" ]; then
    echo "❌ Error: Could not get bucket name from Terraform"
    echo "Make sure you've run 'terraform apply' first"
    exit 1
fi

echo "📦 Target bucket: $BUCKET_NAME"

# Upload the placeholder
aws s3 cp placeholder-index.html s3://$BUCKET_NAME/index.html \
    --content-type "text/html" \
    --cache-control "public,max-age=0,must-revalidate" \
    --metadata "placeholder=true"

echo "✅ Placeholder uploaded successfully!"

# Get CloudFront distribution ID
DISTRIBUTION_ID=$(cd ../terraform && terraform output -raw expo_web_cloudfront_id 2>/dev/null)

if [ -n "$DISTRIBUTION_ID" ]; then
    echo "🔄 Creating CloudFront invalidation..."
    aws cloudfront create-invalidation \
        --distribution-id $DISTRIBUTION_ID \
        --paths "/*" \
        > /dev/null
    echo "✅ CloudFront cache invalidated"
fi

# Get the URL
URL=$(cd ../terraform && terraform output -raw expo_web_url 2>/dev/null)

if [ -n "$URL" ]; then
    echo ""
    echo "🌐 Your placeholder is now live at:"
    echo "   $URL"
    echo ""
    echo "Note: It may take 1-2 minutes for CloudFront to update"
else
    echo ""
    echo "🌐 Check your CloudFront distribution URL"
fi




