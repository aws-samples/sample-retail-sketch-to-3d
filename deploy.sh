#!/bin/bash

set -e

echo "Deploying Sketch-to-3D"
echo ""

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

if ! aws sts get-caller-identity > /dev/null 2>&1; then
    echo "AWS credentials not configured. Please run 'aws configure' first."
    exit 1
fi

echo "AWS credentials configured"
echo ""

echo "${YELLOW}Step 1/4: Deploying CDK stacks (5 stacks)...${NC}"
cd backend
cdk deploy Sketch3D-Backend --require-approval never
echo "${GREEN}Backend deployed${NC}"

cdk deploy Sketch3D-ImageGeneration --require-approval never
echo "${GREEN}Image Generation deployed${NC}"

cdk deploy Sketch3D-3DGeneration --require-approval never
echo "${GREEN}3D Generation deployed${NC}"

cdk deploy Sketch3D-Capture --require-approval never
echo "${GREEN}Capture deployed${NC}"

cdk deploy Sketch3D-API --require-approval never
echo "${GREEN}API deployed${NC}"
echo ""

echo "${YELLOW}Step 2/4: Syncing config from deployed stacks...${NC}"
python3 scripts/sync_config.py
echo "${GREEN}Config synced${NC}"
echo ""

echo "${YELLOW}Step 3/4: Building React frontend...${NC}"
cd ../frontend

python3 ../backend/scripts/generate_frontend_env.py
echo "Frontend .env generated"

if [ ! -d "node_modules" ]; then
    echo "Installing dependencies..."
    npm install
fi

echo "Building..."
npm run build
echo "${GREEN}Frontend built${NC}"
echo ""

echo "${YELLOW}Step 4/4: Deploying frontend to Amplify...${NC}"
bash deploy-frontend.sh
echo ""

echo "${GREEN}Deployment Complete!${NC}"
