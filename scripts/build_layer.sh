#!/bin/bash
# Build Lambda Layer
#
# This script packages Python dependencies into a Lambda Layer-compatible ZIP file.
# Lambda Layers require dependencies to be in a 'python' directory.
#
# Usage: ./scripts/build_layer.sh [layer_name]
# Example: ./scripts/build_layer.sh shared_deps

set -e

# Configuration
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
LAYERS_DIR="$PROJECT_ROOT/lambdas/layers"
LAYER_NAME="${1:-shared_deps}"
LAYER_PATH="$LAYERS_DIR/$LAYER_NAME"
REQUIREMENTS_FILE="$LAYER_PATH/requirements.txt"
OUTPUT_FILE="$LAYER_PATH/layer.zip"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${GREEN}Building Lambda Layer: $LAYER_NAME${NC}"
echo "======================================"

# Check if requirements file exists
if [ ! -f "$REQUIREMENTS_FILE" ]; then
    echo -e "${RED}Error: Requirements file not found at $REQUIREMENTS_FILE${NC}"
    exit 1
fi

# Create temporary directory
TEMP_DIR=$(mktemp -d)
PYTHON_DIR="$TEMP_DIR/python"
mkdir -p "$PYTHON_DIR"

echo -e "${YELLOW}Installing dependencies...${NC}"

# Install dependencies using pip
# Use --platform for cross-platform compatibility (Lambda runs on Amazon Linux)
pip3 install \
    --requirement "$REQUIREMENTS_FILE" \
    --target "$PYTHON_DIR" \
    --platform manylinux2014_x86_64 \
    --implementation cp \
    --python-version 3.11 \
    --only-binary=:all: \
    --upgrade \
    --quiet 2>/dev/null || \
pip3 install \
    --requirement "$REQUIREMENTS_FILE" \
    --target "$PYTHON_DIR" \
    --upgrade \
    --quiet

# Add shared Python code to the layer
echo -e "${YELLOW}Adding shared Python code...${NC}"
SHARED_CODE_DIR="$PROJECT_ROOT/lambdas/shared_code/contentpub_shared"
if [ -d "$SHARED_CODE_DIR" ]; then
    mkdir -p "$PYTHON_DIR/contentpub_shared"
    cp -r "$SHARED_CODE_DIR"/* "$PYTHON_DIR/contentpub_shared/"
    # Ensure __init__.py exists
    touch "$PYTHON_DIR/contentpub_shared/__init__.py"
    echo "  ✓ Added contentpub_shared package to layer"
else
    echo -e "${RED}Warning: Shared code directory not found at $SHARED_CODE_DIR${NC}"
fi

# Remove unnecessary files to reduce layer size
echo -e "${YELLOW}Optimizing layer size...${NC}"
find "$PYTHON_DIR" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
find "$PYTHON_DIR" -type d -name "*.dist-info" -exec rm -rf {} + 2>/dev/null || true
find "$PYTHON_DIR" -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
find "$PYTHON_DIR" -type f -name "*.pyc" -delete 2>/dev/null || true
find "$PYTHON_DIR" -type f -name "*.pyo" -delete 2>/dev/null || true

# Remove tests directories
find "$PYTHON_DIR" -type d -name "tests" -exec rm -rf {} + 2>/dev/null || true
find "$PYTHON_DIR" -type d -name "test" -exec rm -rf {} + 2>/dev/null || true

# Create ZIP file
echo -e "${YELLOW}Creating ZIP archive...${NC}"
cd "$TEMP_DIR"
zip -r "$OUTPUT_FILE" python -q

# Cleanup
rm -rf "$TEMP_DIR"

# Display results
LAYER_SIZE=$(du -h "$OUTPUT_FILE" | cut -f1)
echo ""
echo -e "${GREEN}Layer built successfully!${NC}"
echo "======================================"
echo "Output: $OUTPUT_FILE"
echo "Size: $LAYER_SIZE"
echo ""
echo -e "${YELLOW}Note: AWS Lambda Layers have a 50MB zipped / 250MB unzipped limit.${NC}"

# Warn if layer is too large
SIZE_BYTES=$(stat -f%z "$OUTPUT_FILE" 2>/dev/null || stat -c%s "$OUTPUT_FILE" 2>/dev/null)
if [ "$SIZE_BYTES" -gt 52428800 ]; then
    echo -e "${RED}Warning: Layer exceeds 50MB limit!${NC}"
    echo "Consider splitting dependencies into multiple layers or removing unused packages."
fi

