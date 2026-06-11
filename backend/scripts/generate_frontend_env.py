#!/usr/bin/env python3
"""Generate frontend/.env from config.py for VITE_ env vars."""
import logging
import os
import sys

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import config

script_dir = os.path.dirname(os.path.abspath(__file__))
repo_root = os.path.dirname(os.path.dirname(script_dir))
env_path = os.path.join(repo_root, "frontend", ".env")

lines = [
    f"VITE_AWS_REGION={config.AWS_REGION}",
    f"VITE_COGNITO_USER_POOL_ID={config.COGNITO_USER_POOL_ID}",
    f"VITE_COGNITO_USER_POOL_CLIENT_ID={config.COGNITO_USER_POOL_CLIENT_ID}",
    f"VITE_COGNITO_IDENTITY_POOL_ID={config.COGNITO_IDENTITY_POOL_ID}",
    f"VITE_USER_UPLOADS_BUCKET={config.USER_UPLOADS_BUCKET}",
    f"VITE_APPSYNC_ENDPOINT={config.APPSYNC_ENDPOINT}",
    f"VITE_CAPTURE_API_URL={config.CAPTURE_API_URL}",
    f"VITE_AMPLIFY_APP_ID={config.AMPLIFY_APP_ID}",
]

critical_vars = [
    "VITE_COGNITO_USER_POOL_ID",
    "VITE_COGNITO_IDENTITY_POOL_ID",
    "VITE_APPSYNC_ENDPOINT",
    "VITE_CAPTURE_API_URL",
]
env_dict = dict(l.split("=", 1) for l in lines)
for var in critical_vars:
    if not env_dict.get(var):
        logger.warning("WARNING: %s is empty — frontend may not work correctly", var)

existing_extra = []
if os.path.exists(env_path):
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                key = stripped.split("=", 1)[0]
                if key not in [l.split("=", 1)[0] for l in lines]:
                    existing_extra.append(stripped)

all_lines = existing_extra + lines

with open(env_path, "w", encoding="utf-8") as f:
    f.write("\n".join(all_lines) + "\n")

logger.info("Generated %s", env_path)
for line in all_lines:
    logger.info("  %s", line)
