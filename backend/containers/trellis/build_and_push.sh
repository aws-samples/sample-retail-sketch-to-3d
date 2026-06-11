#!/bin/bash
# Build and push TRELLIS container to ECR (local Docker or CodeBuild).
# Usage: ./build_and_push.sh [tag] [--codebuild] [--wait] [--profile name]
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REGION="${AWS_REGION:-us-east-1}"
AWS_PROFILE_ARG=""

# Keep in sync with buildspec.yml
CODEBUILD_SOURCE_FILES="handler.py serve.py gpu_pool.py entrypoint.sh Dockerfile buildspec.yml build_and_push.sh"

IMAGE_TAG="latest"
USE_CODEBUILD=false
CODEBUILD_WAIT=false
while [[ $# -gt 0 ]]; do
    case "$1" in
        --codebuild)
            USE_CODEBUILD=true
            shift
            ;;
        --wait)
            CODEBUILD_WAIT=true
            shift
            ;;
        --profile)
            AWS_PROFILE_ARG="--profile $2"
            shift 2
            ;;
        --*)
            echo "Unknown option: $1"
            exit 1
            ;;
        *)
            IMAGE_TAG="$1"
            shift
            ;;
    esac
done

if [ "$USE_CODEBUILD" = true ]; then
    # Resolve from config.py so CODEBUILD_SOURCE_BUCKET need not be exported.
    if [ -z "$CODEBUILD_SOURCE_BUCKET" ]; then
        CONFIG_PY="$SCRIPT_DIR/../../config.py"
        if [ -f "$CONFIG_PY" ]; then
            CODEBUILD_SOURCE_BUCKET=$(SKIP_CONFIG_VALIDATION=1 python3 -c "
import sys; sys.path.insert(0, '$SCRIPT_DIR/../..')
import config; print(config.CODEBUILD_SOURCE_BUCKET)
" 2>/dev/null)
        fi
    fi
    S3_BUCKET="${CODEBUILD_SOURCE_BUCKET:-sketch-to-3d-codebuild-source}"
    S3_KEY="trellis-source.zip"
    CODEBUILD_PROJECT="${CODEBUILD_TRELLIS_PROJECT:-sketch-to-3d-trellis-build}"
    ZIP_FILE="/tmp/trellis-source.zip"

    cd "$SCRIPT_DIR"
    for f in $CODEBUILD_SOURCE_FILES; do
        if [ ! -f "$f" ]; then
            echo "ERROR: Missing source file: $SCRIPT_DIR/$f"
            exit 1
        fi
    done

    # zip appends by default — remove any previous archive first.
    rm -f "$ZIP_FILE"
    zip "$ZIP_FILE" $CODEBUILD_SOURCE_FILES
    aws s3 cp "$ZIP_FILE" "s3://$S3_BUCKET/$S3_KEY" $AWS_PROFILE_ARG

    BUILD_RESP=$(aws codebuild start-build \
        --project-name "$CODEBUILD_PROJECT" \
        --region "$REGION" \
        $AWS_PROFILE_ARG)
    BUILD_ID=$(echo "$BUILD_RESP" | python3 -c "import sys,json; print(json.load(sys.stdin)['build']['id'])")
    echo "  Build ID: $BUILD_ID"

    if [ "$CODEBUILD_WAIT" = true ]; then
        echo "Waiting for build to complete (this may take 20-40 min) ..."
        aws codebuild batch-get-builds --ids "$BUILD_ID" $AWS_PROFILE_ARG --query 'builds[0].buildStatus' --output text >/dev/null 2>&1
        while true; do
            STATUS=$(aws codebuild batch-get-builds \
                --ids "$BUILD_ID" \
                --region "$REGION" \
                $AWS_PROFILE_ARG \
                --query 'builds[0].buildStatus' --output text)
            echo "  Status: $STATUS ($(date +%H:%M:%S))"
            case "$STATUS" in
                SUCCEEDED)
                    echo "Build succeeded!"
                    break
                    ;;
                FAILED|FAULT|STOPPED|TIMED_OUT)
                    echo "Build ended with status: $STATUS"
                    echo "Check logs: aws codebuild batch-get-builds --ids $BUILD_ID"
                    exit 1
                    ;;
                *)
                    sleep 30
                    ;;
            esac
        done
    else
        echo ""
        echo "Build started. Monitor with:"
        echo "  aws codebuild batch-get-builds --ids $BUILD_ID --query 'builds[0].buildStatus'"
        echo ""
        echo "Or re-run with --wait to block until completion:"
        echo "  ./build_and_push.sh --codebuild --wait"
    fi

    exit 0
fi

# Local Docker build (fallback)
cd "$SCRIPT_DIR"

ACCOUNT_ID=$(aws sts get-caller-identity $AWS_PROFILE_ARG --query Account --output text)
ECR_REGISTRY="$ACCOUNT_ID.dkr.ecr.$REGION.amazonaws.com"
ECR_REPO_NAME="${TRELLIS_ECR_REPO_NAME:-sketch-to-3d-trellis}"
ECR_REPO="$ECR_REGISTRY/$ECR_REPO_NAME"

if [ -z "$HF_TOKEN" ]; then
    SSM_PATH="${SSM_HF_TOKEN_TRELLIS_PATH:-/sketch-to-3d/hf-token-trellis}"
    HF_TOKEN=$(aws ssm get-parameter --name "$SSM_PATH" --with-decryption --query "Parameter.Value" --output text $AWS_PROFILE_ARG 2>/dev/null || true)
fi

if [ -z "$HF_TOKEN" ]; then
    echo "WARNING: HF_TOKEN is not set. Gated model downloads may fail at build time."
else
    echo "HF_TOKEN is set."
fi

aws ecr describe-repositories --repository-names "$ECR_REPO_NAME" --region $REGION $AWS_PROFILE_ARG >/dev/null 2>&1 || \
    aws ecr create-repository --repository-name "$ECR_REPO_NAME" --region $REGION $AWS_PROFILE_ARG --image-scanning-configuration scanOnPush=true

docker build --platform linux/amd64 --provenance=false --build-arg HF_TOKEN="$HF_TOKEN" -t "$ECR_REPO_NAME:$IMAGE_TAG" .

aws ecr get-login-password --region $REGION $AWS_PROFILE_ARG | docker login --username AWS --password-stdin $ECR_REGISTRY

docker tag "$ECR_REPO_NAME:$IMAGE_TAG" "$ECR_REPO:$IMAGE_TAG"
docker push "$ECR_REPO:$IMAGE_TAG"

echo "Done: $ECR_REPO:$IMAGE_TAG"
