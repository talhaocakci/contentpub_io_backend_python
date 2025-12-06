#!/bin/bash
# Build all Lambda handlers
#
# This script zips each Lambda handler for deployment.
# The Terraform Lambda module handles this automatically using archive_file,
# but this script is useful for local testing or CI/CD pipelines.
#
# Usage: ./scripts/build_all_handlers.sh

set -e

# Configuration
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
HANDLERS_DIR="$PROJECT_ROOT/lambdas/handlers"
OUTPUT_DIR="$PROJECT_ROOT/lambdas/dist"

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${GREEN}Building Lambda Handlers${NC}"
echo "======================================"

# Create output directory
mkdir -p "$OUTPUT_DIR"

# Build each handler
for handler_dir in "$HANDLERS_DIR"/*/; do
    if [ -d "$handler_dir" ]; then
        handler_name=$(basename "$handler_dir")
        output_file="$OUTPUT_DIR/${handler_name}.zip"
        
        echo -e "${YELLOW}Building: $handler_name${NC}"
        
        # Create zip file
        cd "$handler_dir"
        zip -r "$output_file" . -x "*.pyc" -x "__pycache__/*" -q
        
        echo "  Output: $output_file"
    fi
done

echo ""
echo -e "${GREEN}All handlers built successfully!${NC}"

