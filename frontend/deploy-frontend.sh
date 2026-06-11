#!/bin/bash
# Build and deploy the React frontend to AWS Amplify Hosting.
#
# Creates the Amplify app (and its main branch) on first run, then uploads
# a fresh build as a manual deployment. Safe to re-run.
#
# Required: frontend/.env generated from backend config.
#   Run `python3 backend/scripts/generate_frontend_env.py` first.

set -e

APP_NAME="${AMPLIFY_APP_NAME:-sketch-to-3d}"
BRANCH="main"
REGION="${VITE_AWS_REGION:-us-east-1}"
CONFIG_ENV="../backend/config.env"

# ── Load VITE_* from frontend/.env so we can read the expected App ID ──
if [ -f ".env" ]; then
    # shellcheck disable=SC2046
    set -a
    . ./.env
    set +a
else
    echo "❌ frontend/.env not found."
    echo "   Run: python3 ../backend/scripts/generate_frontend_env.py"
    exit 1
fi

APP_ID="${VITE_AMPLIFY_APP_ID:-}"

echo "🎨 Deploying Frontend to Amplify"
echo "================================="
echo "  Region:   $REGION"
echo "  App name: $APP_NAME"
echo ""

# ── Resolve or create the Amplify app ────────────────────────────────
if [ -z "$APP_ID" ]; then
    echo "🔍 VITE_AMPLIFY_APP_ID not set in .env — checking for existing app by name..."
    APP_ID=$(aws amplify list-apps \
        --region "$REGION" \
        --query "apps[?name=='$APP_NAME'].appId | [0]" \
        --output text 2>/dev/null || true)

    if [ "$APP_ID" = "None" ] || [ -z "$APP_ID" ]; then
        echo "✨ No app found. Creating '$APP_NAME' on $REGION..."
        APP_ID=$(aws amplify create-app \
            --name "$APP_NAME" \
            --platform WEB \
            --region "$REGION" \
            --query 'app.appId' \
            --output text)
        echo "  Created app: $APP_ID"
    else
        echo "  Found existing app: $APP_ID"
    fi

    # Persist the resolved ID back into config.env and .env so next runs
    # don't have to re-discover.
    if [ -f "$CONFIG_ENV" ]; then
        if grep -q "^AMPLIFY_APP_ID=" "$CONFIG_ENV"; then
            # macOS sed needs the empty -i argument
            sed -i.bak "s|^AMPLIFY_APP_ID=.*|AMPLIFY_APP_ID=$APP_ID|" "$CONFIG_ENV"
            rm -f "$CONFIG_ENV.bak"
        else
            echo "AMPLIFY_APP_ID=$APP_ID" >> "$CONFIG_ENV"
        fi
        echo "  Wrote AMPLIFY_APP_ID to $CONFIG_ENV"
    fi
    if grep -q "^VITE_AMPLIFY_APP_ID=" .env; then
        sed -i.bak "s|^VITE_AMPLIFY_APP_ID=.*|VITE_AMPLIFY_APP_ID=$APP_ID|" .env
        rm -f .env.bak
    else
        echo "VITE_AMPLIFY_APP_ID=$APP_ID" >> .env
    fi
fi

echo "  App ID:   $APP_ID"
echo ""

# ── SPA rewrite rules so /capture/:token and any React Router path
#    resolve to index.html instead of S3 404. Idempotent — safe to re-run.
CURRENT_RULES=$(aws amplify get-app --app-id "$APP_ID" --region "$REGION" \
    --query 'app.customRules[?target==`/index.html`] | length(@)' --output text 2>/dev/null || echo 0)
if [ "$CURRENT_RULES" = "0" ] || [ "$CURRENT_RULES" = "None" ]; then
    echo "🔀 Installing SPA rewrite rules on Amplify app..."
    aws amplify update-app --app-id "$APP_ID" --region "$REGION" \
        --custom-rules '[{"source":"</^[^.]+$|\\.(?!(css|gif|ico|jpg|js|png|txt|svg|woff|ttf|map|json|webp|avif|glb|mp4|wasm)$)([^.]+$)/>","target":"/index.html","status":"200"},{"source":"/<*>","target":"/index.html","status":"404-200"}]' \
        --query 'app.appId' --output text > /dev/null
    echo "  SPA rewrites applied"
else
    echo "  SPA rewrites already present"
fi
echo ""

# ── Ensure the main branch exists in the Amplify app ─────────────────
BRANCH_STATUS=$(aws amplify get-branch \
    --app-id "$APP_ID" \
    --branch-name "$BRANCH" \
    --region "$REGION" \
    --query 'branch.stage' \
    --output text 2>/dev/null || true)

if [ -z "$BRANCH_STATUS" ] || [ "$BRANCH_STATUS" = "None" ]; then
    echo "🌱 Creating branch '$BRANCH' on the Amplify app..."
    aws amplify create-branch \
        --app-id "$APP_ID" \
        --branch-name "$BRANCH" \
        --region "$REGION" \
        --query 'branch.branchArn' \
        --output text > /dev/null
    echo "  Branch created"
    echo ""
fi

# ── Build ─────────────────────────────────────────────────────────────
echo "🏗️  Building React app..."
npm run build
echo "✅ Build complete"
echo ""

# ── Package ──────────────────────────────────────────────────────────
echo "📦 Creating deployment package..."
rm -f deploy.zip
cd dist
zip -rq ../deploy.zip . -x "*.DS_Store"
cd ..
echo "✅ Package created ($(du -h deploy.zip | cut -f1))"
echo ""

# ── Deploy ───────────────────────────────────────────────────────────
echo "📤 Creating Amplify deployment..."
DEPLOYMENT=$(aws amplify create-deployment \
    --app-id "$APP_ID" \
    --branch-name "$BRANCH" \
    --region "$REGION" \
    --output json)

JOB_ID=$(echo "$DEPLOYMENT" | python3 -c "import sys, json; print(json.load(sys.stdin)['jobId'])")
UPLOAD_URL=$(echo "$DEPLOYMENT" | python3 -c "import sys, json; print(json.load(sys.stdin)['zipUploadUrl'])")

echo "  Job ID: $JOB_ID"
echo ""

echo "⬆️  Uploading build to S3..."
curl -s -X PUT -T deploy.zip -H "Content-Type: application/zip" "$UPLOAD_URL"
echo "✅ Upload complete"
echo ""

echo "🚀 Starting deployment..."
aws amplify start-deployment \
    --app-id "$APP_ID" \
    --branch-name "$BRANCH" \
    --job-id "$JOB_ID" \
    --region "$REGION" > /dev/null

echo "⏳ Waiting for deployment to complete..."
while true; do
    STATUS=$(aws amplify get-job \
        --app-id "$APP_ID" \
        --branch-name "$BRANCH" \
        --job-id "$JOB_ID" \
        --region "$REGION" \
        --query 'job.summary.status' \
        --output text)

    if [ "$STATUS" = "SUCCEED" ]; then
        echo "✅ Deployment successful!"
        break
    elif [ "$STATUS" = "FAILED" ]; then
        echo "❌ Deployment failed — check Amplify console for details."
        exit 1
    fi
    sleep 5
done

rm -f deploy.zip

DOMAIN=$(aws amplify get-app \
    --app-id "$APP_ID" \
    --region "$REGION" \
    --query 'app.defaultDomain' \
    --output text)

echo ""
echo "🌐 Frontend URL: https://$BRANCH.$DOMAIN/"
echo ""
echo "✨ Done!"
