#!/bin/bash
# Test API Gateway with Cognito Authentication
#
# Usage: ./scripts/test_api.sh

set -e

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}  API Gateway Test with Cognito Auth   ${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""

# Configuration - Update these values!
CLIENT_ID="${COGNITO_CLIENT_ID:-YOUR_WEB_CLIENT_ID}"
USERNAME="${COGNITO_USERNAME:-your-email@example.com}"
PASSWORD="${COGNITO_PASSWORD:-YourPassword123!}"
API_URL="${API_GATEWAY_URL:-https://YOUR-API-GATEWAY-URL/v1}"
REGION="${AWS_REGION:-us-east-1}"

# Check if configuration is set
if [[ "$CLIENT_ID" == "YOUR_WEB_CLIENT_ID" ]]; then
    echo -e "${YELLOW}Please set environment variables:${NC}"
    echo "  export COGNITO_CLIENT_ID=your-client-id"
    echo "  export COGNITO_USERNAME=your-email@example.com"
    echo "  export COGNITO_PASSWORD=your-password"
    echo "  export API_GATEWAY_URL=https://xxx.execute-api.us-east-1.amazonaws.com/v1"
    echo ""
    echo "Or edit this script directly."
    exit 1
fi

echo -e "${YELLOW}Step 1: Authenticating with Cognito...${NC}"
echo "Client ID: $CLIENT_ID"
echo "Username: $USERNAME"
echo ""

# Authenticate with Cognito
AUTH_RESULT=$(aws cognito-idp initiate-auth \
    --auth-flow USER_PASSWORD_AUTH \
    --client-id "$CLIENT_ID" \
    --auth-parameters USERNAME="$USERNAME",PASSWORD="$PASSWORD" \
    --region "$REGION" \
    2>&1)

if [[ $? -ne 0 ]]; then
    echo -e "${RED}Authentication failed:${NC}"
    echo "$AUTH_RESULT"
    exit 1
fi

# Extract ID token
ID_TOKEN=$(echo "$AUTH_RESULT" | jq -r '.AuthenticationResult.IdToken')

if [[ "$ID_TOKEN" == "null" || -z "$ID_TOKEN" ]]; then
    echo -e "${RED}Failed to get ID token. Response:${NC}"
    echo "$AUTH_RESULT"
    exit 1
fi

echo -e "${GREEN}✓ Authentication successful!${NC}"
echo ""

# Show token info (first 50 chars)
echo -e "${BLUE}ID Token (truncated):${NC} ${ID_TOKEN:0:50}..."
echo ""

echo -e "${YELLOW}Step 2: Testing API endpoints...${NC}"
echo ""

# Test example endpoint
echo -e "${BLUE}Testing GET /example${NC}"
RESPONSE=$(curl -s -w "\n%{http_code}" "$API_URL/example" \
    -H "Authorization: Bearer $ID_TOKEN")

HTTP_CODE=$(echo "$RESPONSE" | tail -n1)
BODY=$(echo "$RESPONSE" | sed '$d')

if [[ "$HTTP_CODE" == "200" ]]; then
    echo -e "${GREEN}✓ Status: $HTTP_CODE${NC}"
else
    echo -e "${RED}✗ Status: $HTTP_CODE${NC}"
fi
echo "Response: $BODY"
echo ""

# Test signed-url endpoint
echo -e "${BLUE}Testing GET /signed-url${NC}"
RESPONSE=$(curl -s -w "\n%{http_code}" "$API_URL/signed-url?bucket=private&object_name=test.pdf&operation=get" \
    -H "Authorization: Bearer $ID_TOKEN")

HTTP_CODE=$(echo "$RESPONSE" | tail -n1)
BODY=$(echo "$RESPONSE" | sed '$d')

if [[ "$HTTP_CODE" == "200" ]]; then
    echo -e "${GREEN}✓ Status: $HTTP_CODE${NC}"
else
    echo -e "${RED}✗ Status: $HTTP_CODE${NC}"
fi
echo "Response: $BODY"
echo ""

# Test without auth (should fail)
echo -e "${BLUE}Testing GET /signed-url without auth (should return 401)${NC}"
RESPONSE=$(curl -s -w "\n%{http_code}" "$API_URL/signed-url?bucket=private&object_name=test.pdf")

HTTP_CODE=$(echo "$RESPONSE" | tail -n1)
BODY=$(echo "$RESPONSE" | sed '$d')

if [[ "$HTTP_CODE" == "401" ]]; then
    echo -e "${GREEN}✓ Status: $HTTP_CODE (expected - unauthorized)${NC}"
else
    echo -e "${YELLOW}⚠ Status: $HTTP_CODE (expected 401)${NC}"
fi
echo "Response: $BODY"
echo ""

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  Tests completed!                     ${NC}"
echo -e "${GREEN}========================================${NC}"

