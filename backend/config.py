"""
Centralized configuration for Sketch-to-3D.
Override via environment variables or a config.env file next to this file.
"""

import os
import sys
from pathlib import Path

# Load config.env (if present) without overriding existing env vars.
_env_file = Path(__file__).resolve().parent / "config.env"
if _env_file.is_file():
    with open(_env_file, encoding="utf-8") as _f:
        for _line in _f:
            _line = _line.strip()
            if not _line or _line.startswith("#"):
                continue
            _key, _, _val = _line.partition("=")
            _key = _key.strip()
            _val = _val.strip()
            if _key and _key not in os.environ:
                os.environ[_key] = _val

# Setup
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
AWS_ACCOUNT_ID = os.environ.get("AWS_ACCOUNT_ID", "")

# Cognito
COGNITO_USER_POOL_ID = os.environ.get("COGNITO_USER_POOL_ID", "")
COGNITO_USER_POOL_CLIENT_ID = os.environ.get("COGNITO_USER_POOL_CLIENT_ID", "")
COGNITO_IDENTITY_POOL_ID = os.environ.get("COGNITO_IDENTITY_POOL_ID", "")

# Stack names
STACK_NAME = os.environ.get("STACK_NAME", "Sketch3D-Backend")
APPSYNC_STACK_NAME = os.environ.get("APPSYNC_STACK_NAME", "Sketch3D-API")

# Resource names
#
# S3 bucket names are GLOBALLY UNIQUE across all AWS accounts. We suffix
# them with the AWS account ID so the same codebase can deploy on
# multiple accounts without collisions. Override via env var if you want
# to use a pre-existing bucket with a different name.
#
# Note: we use account ID only (not region) to stay under the S3 63-char
# bucket name limit. Account IDs are globally unique, so this is enough
# to avoid cross-account collisions. Single-account multi-region deployments
# would need a different strategy (e.g. manual overrides per region).
_acct = AWS_ACCOUNT_ID if AWS_ACCOUNT_ID and AWS_ACCOUNT_ID != "YOUR_AWS_ACCOUNT_ID" else "000000000000"
if _acct == "000000000000":
    print(
        "[config] WARNING: AWS_ACCOUNT_ID is not set; derived resource "
        "names use placeholder '000000000000'",
        file=sys.stderr,
    )
_bucket_suffix = _acct

USER_UPLOADS_BUCKET = os.environ.get("USER_UPLOADS_BUCKET", f"sketch-to-3d-user-uploads-{_bucket_suffix}")
TRELLIS_INPUT_BUCKET = os.environ.get("TRELLIS_INPUT_BUCKET", f"sketch-to-3d-trellis-input-{_bucket_suffix}")
DISPLAY_BUCKET = os.environ.get("DISPLAY_BUCKET", f"sketch-to-3d-display-{_bucket_suffix}")
MODELS_BUCKET = os.environ.get("MODELS_BUCKET", f"sketch-to-3d-models-{_bucket_suffix}")

ENDPOINT_NAME = os.environ.get("ENDPOINT_NAME", "sketch-to-3d-flux")
INSTANCE_TYPE = os.environ.get("INSTANCE_TYPE", "ml.g7e.12xlarge")
ECR_REPO_NAME = os.environ.get("ECR_REPO_NAME", "sketch-to-3d-flux")

TRELLIS_ENDPOINT_NAME = os.environ.get("TRELLIS_ENDPOINT_NAME", "sketch-to-3d-trellis")
TRELLIS_INSTANCE_TYPE = os.environ.get("TRELLIS_INSTANCE_TYPE", "ml.g7e.12xlarge")  # Blackwell (RTX PRO 6000)
TRELLIS_ECR_REPO_NAME = os.environ.get("TRELLIS_ECR_REPO_NAME", "sketch-to-3d-trellis")
TRELLIS_USE_SAGEMAKER = os.environ.get("TRELLIS_USE_SAGEMAKER", "true").lower() == "true"
TRELLIS_MAX_CONCURRENT = int(os.environ.get("TRELLIS_MAX_CONCURRENT", "4"))  # Concurrent TRELLIS workers per instance

# Phone Capture
RAW_CAPTURES_BUCKET = os.environ.get("RAW_CAPTURES_BUCKET", f"sketch-to-3d-raw-captures-{_bucket_suffix}")
CAPTURE_API_URL = os.environ.get("CAPTURE_API_URL", "")

# CodeBuild
CODEBUILD_SOURCE_BUCKET = os.environ.get("CODEBUILD_SOURCE_BUCKET", f"sketch-to-3d-codebuild-{_bucket_suffix}")
CODEBUILD_TRELLIS_PROJECT = os.environ.get("CODEBUILD_TRELLIS_PROJECT", "sketch-to-3d-trellis-build")
CODEBUILD_SKETCH_PROJECT = os.environ.get("CODEBUILD_SKETCH_PROJECT", "sketch-to-3d-flux-build")

STARTUP_TIMEOUT = int(os.environ.get("STARTUP_TIMEOUT", "600"))
INFERENCE_TIMEOUT = int(os.environ.get("INFERENCE_TIMEOUT", "3600"))
MAX_CONCURRENT_INVOCATIONS = int(os.environ.get("MAX_CONCURRENT_INVOCATIONS", "8"))

SSM_HF_TOKEN_PATH = os.environ.get("SSM_HF_TOKEN_PATH", "/sketch-to-3d/hf-token")
SSM_HF_TOKEN_TRELLIS_PATH = os.environ.get("SSM_HF_TOKEN_TRELLIS_PATH", "/sketch-to-3d/hf-token-trellis")

# Post-deploy (populated by scripts/sync_config.py)
CDK_BUCKET = os.environ.get("CDK_BUCKET", "")
AMPLIFY_APP_ID = os.environ.get("AMPLIFY_APP_ID", "")
APPSYNC_ENDPOINT = os.environ.get("APPSYNC_ENDPOINT", "")
ALERT_EMAIL = os.environ.get("ALERT_EMAIL", "ops@example.com")

# Derived
ASYNC_BUCKET = f"sketch-to-3d-async-{_bucket_suffix}"
ECR_REPO_URI = f"{_acct}.dkr.ecr.{AWS_REGION}.amazonaws.com/{ECR_REPO_NAME}"
TRELLIS_ECR_REPO_URI = f"{_acct}.dkr.ecr.{AWS_REGION}.amazonaws.com/{TRELLIS_ECR_REPO_NAME}"

# CORS allow-list. On first-ever deploy, AMPLIFY_APP_ID is empty because
# the Amplify app is created *after* the backend stacks (see deploy-frontend.sh).
# We fall back to "*" so the frontend can call APIs on day 1. Once the app
# id is populated in config.env, re-running `cdk deploy --all` tightens the
# list to the exact Amplify origin.
if AMPLIFY_APP_ID:
    AMPLIFY_DOMAIN = f"main.{AMPLIFY_APP_ID}.amplifyapp.com"
    # Keep this in sync with scripts/setup_prerequisites._derive_cors_origins:
    # include the per-branch wildcard (preview branches) and https-localhost so
    # the CDK-managed buckets (e.g. raw-captures) and the script-managed buckets
    # expose the same allowed origins.
    CORS_ORIGINS = [
        f"https://{AMPLIFY_DOMAIN}",
        f"https://*.{AMPLIFY_APP_ID}.amplifyapp.com",
        "http://localhost:3000",
        "http://localhost:5173",
        "https://localhost:3000",
    ]
else:
    AMPLIFY_DOMAIN = ""
    CORS_ORIGINS = ["*"]


def validate():
    """Check that critical config values are present and sensible."""
    errors = []

    if not AWS_ACCOUNT_ID or AWS_ACCOUNT_ID == "YOUR_AWS_ACCOUNT_ID":
        errors.append(
            "AWS_ACCOUNT_ID is not set (or still the placeholder 'YOUR_AWS_ACCOUNT_ID')."
        )

    if not AWS_REGION:
        errors.append("AWS_REGION is not set.")

    if errors:
        print("\n[config] *** Configuration errors ***", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        print(
            "\n  To fix: copy config.env.example to config.env and fill in required values,\n"
            "  or run: python scripts/setup_prerequisites.py\n"
            "\n"
            "    cp config.env.example config.env\n"
            "    # then edit config.env with your AWS account ID\n",
            file=sys.stderr,
        )
        raise SystemExit(1)

    if not COGNITO_USER_POOL_ID:
        print(
            "[config] WARNING: COGNITO_USER_POOL_ID is not set. "
            "The AppSync stack requires it; other stacks will work without it.",
            file=sys.stderr,
        )


if not os.environ.get("SKIP_CONFIG_VALIDATION"):
    validate()
