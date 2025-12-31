#!/bin/bash
# Build all Lambda handlers for deployment

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
HANDLERS_DIR="$PROJECT_ROOT/lambdas/handlers"

echo "Building Lambda handlers..."

# List of handlers to build
HANDLERS=(
    "signed_url"
    "products"
    "courses"
    "contents"
    "memberships"
    "coupons"
    "purchases"
    "user"
    "applications"
    "uploads"
    "migrate"
    "storefront"
    "pre_token"
)

# Clean up any old shared directories (legacy from previous architecture)
for handler in "${HANDLERS[@]}"; do
    handler_path="$HANDLERS_DIR/$handler"
    
    if [ -d "$handler_path" ]; then
        echo "Processing $handler..."
        
        # Remove legacy shared directory if it exists
        if [ -d "$handler_path/shared" ]; then
            echo "  Removing legacy shared directory..."
        rm -rf "$handler_path/shared"
        fi
        
        # Clean up any pycache in the handler
        find "$handler_path" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
        
        echo "  ✓ $handler ready"
    else
        echo "  ⚠ Handler directory not found: $handler_path"
    fi
done

# Build the Lambda layer
echo ""
echo "Building Lambda layer..."
"$SCRIPT_DIR/build_layer.sh"

echo ""
echo "All handlers built successfully!"
echo ""
echo "To deploy, run: cd terraform && terraform apply"
