#!/bin/bash
# Helper script to run terraform with secrets

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Check if secrets.tfvars exists
if [ ! -f "secrets.tfvars" ]; then
    echo "❌ Error: secrets.tfvars not found!"
    echo ""
    echo "Please create it from the example:"
    echo "  cp secrets.tfvars.example secrets.tfvars"
    echo ""
    echo "Then fill in your Stripe keys in secrets.tfvars"
    exit 1
fi

# Check if terraform.tfvars exists
if [ ! -f "terraform.tfvars" ]; then
    echo "❌ Error: terraform.tfvars not found!"
    echo ""
    echo "Please create it from the example:"
    echo "  cp terraform.tfvars.example terraform.tfvars"
    exit 1
fi

# Run terraform with both var files
echo "🚀 Running terraform $1 with terraform.tfvars and secrets.tfvars..."
terraform "$@" -var-file="terraform.tfvars" -var-file="secrets.tfvars"

