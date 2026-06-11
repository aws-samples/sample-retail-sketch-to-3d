#!/usr/bin/env python3
"""Setup prerequisites (S3 buckets, Cognito, SSM params, config.env). Idempotent."""

import argparse
import getpass
import importlib
import json
import logging
import os
import shutil
import sys
from collections import OrderedDict
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# Import config with validation suppressed (we may not have a config.env yet on a
# fresh clone), then restore the original env var.
_orig = os.environ.get("SKIP_CONFIG_VALIDATION")
os.environ["SKIP_CONFIG_VALIDATION"] = "1"
import config  # noqa: E402
if _orig is None:
    os.environ.pop("SKIP_CONFIG_VALIDATION", None)
else:
    os.environ["SKIP_CONFIG_VALIDATION"] = _orig

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_ENV = PROJECT_ROOT / "config.env"
CONFIG_ENV_EXAMPLE = PROJECT_ROOT / "config.env.example"


def _wait_for_role_propagation(iam_client, role_name: str, max_attempts: int = 5):
    """Poll until an IAM role is assumable (eventual consistency workaround).

    After creating a role, IAM needs a few seconds before other services
    (like Cognito) can assume it. This avoids a fixed sleep by retrying.
    """
    from threading import Event

    _delay = Event()

    for attempt in range(max_attempts):
        try:
            iam_client.get_role(RoleName=role_name)
            return
        except ClientError:
            if attempt < max_attempts - 1:
                _delay.wait(timeout=2)


def _load_config_env_values() -> dict[str, str]:
    """Read config.env (if it exists) into a dict without touching os.environ."""
    vals: dict[str, str] = {}
    if CONFIG_ENV.is_file():
        with open(CONFIG_ENV, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                key, _, val = line.partition("=")
                key = key.strip()
                val = val.strip()
                if key:
                    vals[key] = val
    return vals


def resolve_aws_context() -> tuple[str, str]:
    """Return (region, account_id) from config.env, env vars, or STS."""
    env_vals = _load_config_env_values()

    region = (
        os.environ.get("AWS_REGION")
        or env_vals.get("AWS_REGION")
        or os.environ.get("AWS_DEFAULT_REGION")
        or "us-east-1"
    )

    account_id = (
        os.environ.get("AWS_ACCOUNT_ID")
        or env_vals.get("AWS_ACCOUNT_ID")
        or ""
    )

    if not account_id:
        logger.info("  Querying STS for account ID...")
        sts = boto3.client("sts", region_name=region)
        account_id = sts.get_caller_identity()["Account"]

    return region, account_id




CREATED = "created"
EXISTED = "already exists"
SKIPPED = "skipped (dry-run)"
FAILED = "FAILED"


def _status_symbol(status: str) -> str:
    if status == CREATED:
        return "+"
    if status == EXISTED:
        return "="
    if status == SKIPPED:
        return "~"
    return "!"


class Summary:
    """Collects per-resource outcomes for the final report."""


    def __init__(self):
        self.items: list[tuple[str, str, str]] = []

    def add(self, category: str, name: str, status: str):
        self.items.append((category, name, status))

    def print(self):
        logger.info("\n" + "=" * 60)
        logger.info("SUMMARY")
        logger.info("=" * 60)
        created = [i for i in self.items if i[2] == CREATED]
        existed = [i for i in self.items if i[2] == EXISTED]
        skipped = [i for i in self.items if i[2] == SKIPPED]
        failed = [i for i in self.items if i[2] == FAILED]

        for item in self.items:
            cat, name, status = item
            sym = _status_symbol(status)
            logger.info(f"  [{sym}] {cat}: {name} -- {status}")

        logger.info("-" * 60)
        logger.info(f"  Created: {len(created)}  |  Already existed: {len(existed)}  "
                    f"|  Skipped: {len(skipped)}  |  Failed: {len(failed)}")
        logger.info("=" * 60)



USER_FACING_BUCKET_SUFFIXES = {
    # Buckets that the frontend calls directly via signed requests and
    # therefore need a CORS config matching the Amplify Hosting origin.
    # Others (async, codebuild, trellis-input) are only touched server-side.
    "user-uploads",
    "display",
    "models",
    "raw-captures",
}


def _put_bucket_cors(s3_client, bucket: str, allowed_origins: list[str]):
    """Apply a permissive-but-scoped CORS config so the Amplify frontend
    can PUT/GET objects directly. Safe to re-run — overwrites prior config."""
    s3_client.put_bucket_cors(
        Bucket=bucket,
        CORSConfiguration={
            "CORSRules": [
                {
                    "AllowedOrigins": allowed_origins,
                    "AllowedMethods": ["GET", "PUT", "POST", "DELETE", "HEAD"],
                    "AllowedHeaders": ["*"],
                    "ExposeHeaders": ["ETag", "x-amz-server-side-encryption"],
                    "MaxAgeSeconds": 3000,
                }
            ]
        },
    )


def _derive_cors_origins(region: str, account_id: str) -> list[str]:
    """Build the list of origins allowed to call S3 buckets directly.

    Always includes localhost for dev. Best-effort discovers any Amplify
    Hosting app named like sketch-to-3d so first-time setups
    automatically pick up the deployed frontend domain.
    """
    origins = [
        "http://localhost:3000",
        "http://localhost:5173",
        "https://localhost:3000",
    ]

    try:
        amplify = boto3.client("amplify", region_name=region)
        apps = amplify.list_apps(maxResults=50).get("apps", [])
        for app in apps:
            if "sketch-to-3d" in app.get("name", "").lower():
                app_id = app.get("appId", "")
                if app_id:
                    origins.append(f"https://main.{app_id}.amplifyapp.com")
                    origins.append(f"https://*.{app_id}.amplifyapp.com")
    except ClientError:
        pass

    return origins


def create_s3_buckets(
    s3_client,
    bucket_names: list[str],
    region: str,
    account_id: str,
    dry_run: bool,
    summary: Summary,
):
    logger.info("\n--- S3 Buckets ---")

    cors_origins = _derive_cors_origins(region, account_id)
    if not dry_run:
        logger.info(f"  CORS origins: {', '.join(cors_origins)}")

    for bucket in bucket_names:
        label = f"S3 Bucket"
        if dry_run:
            logger.info(f"  [dry-run] Would create bucket: {bucket}")
            summary.add(label, bucket, SKIPPED)
            continue

        # Whether this bucket is called by the browser -> CORS required.
        needs_cors = any(s in bucket for s in USER_FACING_BUCKET_SUFFIXES)

        try:
            create_args: dict = {"Bucket": bucket}
            if region != "us-east-1":
                create_args["CreateBucketConfiguration"] = {
                    "LocationConstraint": region,
                }

            status = CREATED
            try:
                s3_client.create_bucket(**create_args)
            except ClientError as e:
                if e.response["Error"]["Code"] in (
                    "BucketAlreadyOwnedByYou", "BucketAlreadyExists"
                ):
                    status = EXISTED
                else:
                    raise

            s3_client.put_bucket_encryption(
                Bucket=bucket,
                ServerSideEncryptionConfiguration={
                    "Rules": [
                        {
                            "ApplyServerSideEncryptionByDefault": {
                                "SSEAlgorithm": "AES256",
                            },
                            "BucketKeyEnabled": True,
                        }
                    ]
                },
            )

            s3_client.put_public_access_block(
                Bucket=bucket,
                PublicAccessBlockConfiguration={
                    "BlockPublicAcls": True,
                    "IgnorePublicAcls": True,
                    "BlockPublicPolicy": True,
                    "RestrictPublicBuckets": True,
                },
            )

            # Apply CORS on every run (idempotent) so existing buckets
            # pick up new Amplify origins added after first creation.
            if needs_cors:
                _put_bucket_cors(s3_client, bucket, cors_origins)
                logger.info(
                    f"  CORS applied to {bucket} ({len(cors_origins)} origin(s))"
                )

            suffix = "created" if status == CREATED else "already exists"
            logger.info(f"  S3 bucket {bucket}... done ({suffix})")
            summary.add(label, bucket, status)

        except ClientError as e:
            logger.error(f"  S3 bucket {bucket}... FAILED: {e}")
            summary.add(label, bucket, FAILED)



def _ensure_cognito_sms_role(region: str, dry_run: bool, summary: Summary) -> tuple[str, str]:
    """Create the IAM role + inline policy Cognito uses to publish SMS OTPs.

    The role is assumed by cognito-idp.amazonaws.com under a fixed
    ExternalId (required by Cognito). Returns (role_arn, external_id)
    or ("", "") when unavailable. Idempotent: if the role already exists,
    reuse it and its prior ExternalId from the trust policy.
    """
    role_name = "Sketch3DCognitoSmsRole"
    external_id = f"Sketch3DSms-{region}"

    if dry_run:
        logger.info(f"  [dry-run] Would create IAM role: {role_name}")
        summary.add("IAM Role", role_name, SKIPPED)
        return "", ""

    iam = boto3.client("iam")

    try:
        resp = iam.get_role(RoleName=role_name)
        role_arn = resp["Role"]["Arn"]
        trust = resp["Role"].get("AssumeRolePolicyDocument", {})
        for stmt in trust.get("Statement", []):
            cond = stmt.get("Condition", {}).get("StringEquals", {})
            if "sts:ExternalId" in cond:
                external_id = cond["sts:ExternalId"]
                break
        logger.info(f"  Creating IAM role '{role_name}'... done (already exists)")
        summary.add("IAM Role", role_name, EXISTED)
        return role_arn, external_id
    except ClientError as e:
        if e.response["Error"]["Code"] != "NoSuchEntity":
            logger.error(f"  Creating IAM role '{role_name}'... FAILED: {e}")
            summary.add("IAM Role", role_name, FAILED)
            return "", ""

    try:
        trust_doc = {
            "Version": "2012-10-17",
            "Statement": [{
                "Effect": "Allow",
                "Principal": {"Service": "cognito-idp.amazonaws.com"},
                "Action": "sts:AssumeRole",
                "Condition": {"StringEquals": {"sts:ExternalId": external_id}},
            }],
        }
        resp = iam.create_role(
            RoleName=role_name,
            AssumeRolePolicyDocument=json.dumps(trust_doc),
            Description="Cognito uses this role to publish SMS OTPs via SNS",
        )
        role_arn = resp["Role"]["Arn"]

        iam.put_role_policy(
            RoleName=role_name,
            PolicyName="CognitoSmsPublish",
            PolicyDocument=json.dumps({
                "Version": "2012-10-17",
                "Statement": [{
                    "Effect": "Allow",
                    "Action": "sns:Publish",
                    "Resource": "*",
                }],
            }),
        )

        # IAM roles need a few seconds to become assumable by other
        # services. We use a waiter-style retry instead of a fixed sleep
        # so the script proceeds as soon as the role is ready.
        _wait_for_role_propagation(iam, role_name)

        logger.info(f"  Creating IAM role '{role_name}'... done (created)")
        summary.add("IAM Role", role_name, CREATED)
        return role_arn, external_id
    except ClientError as e:
        logger.error(f"  Creating IAM role '{role_name}'... FAILED: {e}")
        summary.add("IAM Role", role_name, FAILED)
        return "", ""


def _find_user_pool_by_name(cognito_client, pool_name: str) -> str | None:
    """Return the pool ID if a User Pool with the given name exists."""
    paginator = cognito_client.get_paginator("list_user_pools")
    for page in paginator.paginate(MaxResults=60):
        for pool in page["UserPools"]:
            if pool["Name"] == pool_name:
                return pool["Id"]
    return None


def _find_user_pool_client_by_name(
    cognito_client, pool_id: str, client_name: str
) -> str | None:
    """Return the client ID if a client with the given name exists."""
    paginator = cognito_client.get_paginator("list_user_pool_clients")
    for page in paginator.paginate(UserPoolId=pool_id, MaxResults=60):
        for client in page["UserPoolClients"]:
            if client["ClientName"] == client_name:
                return client["ClientId"]
    return None


def _ensure_identity_pool_roles(
    region: str,
    identity_pool_id: str,
    user_uploads_bucket: str,
    appsync_api_id: str = "",
    dry_run: bool = False,
    summary: Summary = None,
):
    """Create and attach authenticated/unauthenticated IAM roles to the Identity Pool.

    Without roles, Cognito can't hand out temporary AWS credentials, so
    AppSync requests fail with NoSignedUser. This is the fix for the common
    "I can sign in but nothing works" state on fresh deployments.
    """
    iam = boto3.client("iam", region_name=region)
    cognito_identity = boto3.client("cognito-identity", region_name=region)

    auth_role_name = "Sketch3D-CognitoAuthRole"
    unauth_role_name = "Sketch3D-CognitoUnauthRole"

    trust_policy = lambda authed: {
        "Version": "2012-10-17",
        "Statement": [{
            "Effect": "Allow",
            "Principal": {"Federated": "cognito-identity.amazonaws.com"},
            "Action": "sts:AssumeRoleWithWebIdentity",
            "Condition": {
                "StringEquals": {
                    "cognito-identity.amazonaws.com:aud": identity_pool_id
                },
                "ForAnyValue:StringLike": {
                    "cognito-identity.amazonaws.com:amr": "authenticated" if authed else "unauthenticated"
                }
            }
        }]
    }

    if dry_run:
        logger.info(f"  [dry-run] Would create IAM roles: {auth_role_name}, {unauth_role_name}")
        if summary:
            summary.add("Identity Pool Roles", "auth + unauth", SKIPPED)
        return None, None

    def _upsert_role(role_name, trust):
        try:
            iam.get_role(RoleName=role_name)
            logger.info(f"  IAM role '{role_name}'... already exists")
            return iam.get_role(RoleName=role_name)["Role"]["Arn"]
        except iam.exceptions.NoSuchEntityException:
            resp = iam.create_role(
                RoleName=role_name,
                AssumeRolePolicyDocument=json.dumps(trust),
                Description="Cognito Identity Pool role for Sketch-to-3D",
            )
            logger.info(f"  IAM role '{role_name}'... created")
            return resp["Role"]["Arn"]

    auth_role_arn = _upsert_role(auth_role_name, trust_policy(True))
    unauth_role_arn = _upsert_role(unauth_role_name, trust_policy(False))

    # Attach scoped permissions to the authenticated role so signed-in
    # users can call AppSync and access their own S3 prefix.
    # After `cdk deploy Sketch3D-API`, run scripts/update_identity_pool_policy.py
    # to swap the AppSync wildcard below for the actual API ARN.
    auth_policy_doc = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "AppSyncInvokeBootstrap",
                "Effect": "Allow",
                "Action": ["appsync:GraphQL"],
                # Bootstrap-only scope: the AppSync API ARN doesn't exist
                # until the AppSync stack is deployed. The AppSync API
                # itself enforces per-user auth via the Cognito User Pool.
                # update_identity_pool_policy.py narrows this to the exact
                # API ARN after the stack is up.
                "Resource": f"arn:aws:appsync:{region}:{config.AWS_ACCOUNT_ID}:apis/*"
            },
            {
                "Sid": "UserOwnedS3Prefix",
                "Effect": "Allow",
                "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
                "Resource": [
                    f"arn:aws:s3:::{user_uploads_bucket}/public/users/${{cognito-identity.amazonaws.com:sub}}/*"
                ]
            },
            {
                "Sid": "ListBucketForOwnPrefix",
                "Effect": "Allow",
                "Action": "s3:ListBucket",
                "Resource": f"arn:aws:s3:::{user_uploads_bucket}",
                "Condition": {
                    "StringLike": {
                        "s3:prefix": ["public/users/${cognito-identity.amazonaws.com:sub}/*"]
                    }
                }
            }
        ]
    }
    iam.put_role_policy(
        RoleName=auth_role_name,
        PolicyName="Sketch3DAuthPolicy",
        PolicyDocument=json.dumps(auth_policy_doc),
    )
    logger.info(f"  Inline policy attached to '{auth_role_name}'")

    # Minimal deny-all for unauthenticated identities (we don't use them
    # but Cognito requires both roles when AllowUnauthenticatedIdentities
    # is false — it's valid to only attach a restrictive policy).
    iam.put_role_policy(
        RoleName=unauth_role_name,
        PolicyName="Sketch3DUnauthDenyAll",
        PolicyDocument=json.dumps({
            "Version": "2012-10-17",
            "Statement": [{"Effect": "Deny", "Action": "*", "Resource": "*"}]
        }),
    )

    cognito_identity.set_identity_pool_roles(
        IdentityPoolId=identity_pool_id,
        Roles={
            "authenticated": auth_role_arn,
            "unauthenticated": unauth_role_arn,
        },
    )
    logger.info(f"  Roles attached to Identity Pool '{identity_pool_id}'")
    if summary:
        summary.add("Identity Pool Roles", "auth + unauth", CREATED)

    return auth_role_arn, unauth_role_arn


def _find_identity_pool_by_name(
    cognito_identity_client, pool_name: str
) -> str | None:
    """Return the identity pool ID if one with the given name exists."""
    paginator = cognito_identity_client.get_paginator("list_identity_pools")
    for page in paginator.paginate(MaxResults=60):
        for pool in page["IdentityPools"]:
            if pool["IdentityPoolName"] == pool_name:
                return pool["IdentityPoolId"]
    return None


def create_cognito_resources(
    region: str,
    dry_run: bool,
    summary: Summary,
) -> dict[str, str]:
    """Create Cognito User Pool, Client, and Identity Pool."""
    logger.info("\n--- Cognito ---")

    result = {
        "COGNITO_USER_POOL_ID": "",
        "COGNITO_USER_POOL_CLIENT_ID": "",
        "COGNITO_IDENTITY_POOL_ID": "",
    }

    cognito_idp = boto3.client("cognito-idp", region_name=region)
    cognito_identity = boto3.client("cognito-identity", region_name=region)

    user_pool_name = "sketch-to-3d-users"
    client_name = "sketch-to-3d-web-client"
    identity_pool_name = "sketch-to-3d-identity"

    if dry_run:
        logger.info(f"  [dry-run] Would create User Pool: {user_pool_name}")
        summary.add("Cognito User Pool", user_pool_name, SKIPPED)
        logger.info(f"  [dry-run] Would create User Pool Client: {client_name}")
        summary.add("Cognito Client", client_name, SKIPPED)
        logger.info(f"  [dry-run] Would create Identity Pool: {identity_pool_name}")
        summary.add("Cognito Identity Pool", identity_pool_name, SKIPPED)
        return result

    # SMS role is a prerequisite for enabling phone_number as an auto-verified
    # attribute on the user pool (Cognito requires SmsConfiguration in that case).
    sms_role_arn, sms_external_id = _ensure_cognito_sms_role(region, dry_run, summary)

    pool_id = _find_user_pool_by_name(cognito_idp, user_pool_name)
    if pool_id:
        logger.info(f"  Creating User Pool '{user_pool_name}'... done (already exists: {pool_id})")
        summary.add("Cognito User Pool", user_pool_name, EXISTED)
    else:
        try:
            create_args = {
                "PoolName": user_pool_name,
                "Policies": {
                    "PasswordPolicy": {
                        "MinimumLength": 12,
                        "RequireUppercase": True,
                        "RequireLowercase": True,
                        "RequireNumbers": True,
                        "RequireSymbols": True,
                        "TemporaryPasswordValidityDays": 3,
                    }
                },
                "AutoVerifiedAttributes": ["email"],
                "Schema": [
                    {
                        "Name": "email",
                        "Required": True,
                        "Mutable": True,
                        "AttributeDataType": "String",
                    }
                ],
                "UsernameAttributes": ["email"],
                "SmsVerificationMessage": "Sketch-to-3D verification: {####}",
            }
            # Opt in to SMS verification for phone_number if we have an SMS role
            if sms_role_arn and sms_external_id:
                create_args["AutoVerifiedAttributes"] = ["email", "phone_number"]
                create_args["SmsConfiguration"] = {
                    "SnsCallerArn": sms_role_arn,
                    "ExternalId": sms_external_id,
                    "SnsRegion": region,
                }
            # A freshly-created SMS IAM role is not immediately usable by Cognito
            # (cross-service IAM propagation lags ~5-15s). Polling get_role does
            # NOT help — only Cognito validates it at CreateUserPool time, and it
            # surfaces the lag as TWO distinct errors depending on which part has
            # not propagated yet: the trust relationship (can Cognito assume the
            # role?) or the access policy (can the role publish to SNS?). Retry
            # CreateUserPool on both.
            _SMS_ROLE_PROPAGATION_ERRORS = (
                "InvalidSmsRoleTrustRelationshipException",
                "InvalidSmsRoleAccessPolicyException",
            )
            from threading import Event as _Event
            _retry = _Event()
            resp = None
            for _attempt in range(6):
                try:
                    resp = cognito_idp.create_user_pool(**create_args)
                    break
                except ClientError as _ce:
                    if (_ce.response["Error"]["Code"] in _SMS_ROLE_PROPAGATION_ERRORS
                            and _attempt < 5):
                        logger.info(
                            f"  SMS role not yet propagated to Cognito "
                            f"({_ce.response['Error']['Code']}), retrying "
                            f"({_attempt + 1}/6)..."
                        )
                        _retry.wait(timeout=5)
                        continue
                    raise
            pool_id = resp["UserPool"]["Id"]
            logger.info(f"  Creating User Pool '{user_pool_name}'... done (created: {pool_id})")
            summary.add("Cognito User Pool", user_pool_name, CREATED)
        except ClientError as e:
            logger.error(f"  Creating User Pool '{user_pool_name}'... FAILED: {e}")
            summary.add("Cognito User Pool", user_pool_name, FAILED)
            return result

    result["COGNITO_USER_POOL_ID"] = pool_id

    client_id = _find_user_pool_client_by_name(cognito_idp, pool_id, client_name)
    if client_id:
        logger.info(f"  Creating User Pool Client '{client_name}'... done (already exists: {client_id})")
        summary.add("Cognito Client", client_name, EXISTED)
    else:
        try:
            resp = cognito_idp.create_user_pool_client(
                UserPoolId=pool_id,
                ClientName=client_name,
                GenerateSecret=False,
                ExplicitAuthFlows=[
                    "ALLOW_USER_SRP_AUTH",
                    "ALLOW_USER_PASSWORD_AUTH",
                    "ALLOW_REFRESH_TOKEN_AUTH",
                ],
            )
            client_id = resp["UserPoolClient"]["ClientId"]
            logger.info(f"  Creating User Pool Client '{client_name}'... done (created: {client_id})")
            summary.add("Cognito Client", client_name, CREATED)
        except ClientError as e:
            logger.error(f"  Creating User Pool Client '{client_name}'... FAILED: {e}")
            summary.add("Cognito Client", client_name, FAILED)
            return result

    result["COGNITO_USER_POOL_CLIENT_ID"] = client_id

    identity_pool_id = _find_identity_pool_by_name(cognito_identity, identity_pool_name)
    if identity_pool_id:
        logger.info(f"  Creating Identity Pool '{identity_pool_name}'... done (already exists: {identity_pool_id})")
        summary.add("Cognito Identity Pool", identity_pool_name, EXISTED)
    else:
        try:
            provider_name = f"cognito-idp.{region}.amazonaws.com/{pool_id}"
            resp = cognito_identity.create_identity_pool(
                IdentityPoolName=identity_pool_name,
                AllowUnauthenticatedIdentities=False,
                CognitoIdentityProviders=[
                    {
                        "ProviderName": provider_name,
                        "ClientId": client_id,
                        "ServerSideTokenCheck": False,
                    }
                ],
            )
            identity_pool_id = resp["IdentityPoolId"]
            logger.info(f"  Creating Identity Pool '{identity_pool_name}'... done (created: {identity_pool_id})")
            summary.add("Cognito Identity Pool", identity_pool_name, CREATED)
        except ClientError as e:
            logger.error(f"  Creating Identity Pool '{identity_pool_name}'... FAILED: {e}")
            summary.add("Cognito Identity Pool", identity_pool_name, FAILED)
            return result

    result["COGNITO_IDENTITY_POOL_ID"] = identity_pool_id

    # Attach IAM roles to the Identity Pool so signed-in users actually
    # get temporary AWS credentials. Without this step, the frontend fails
    # with "NoSignedUser" on any AppSync call.
    _ensure_identity_pool_roles(
        region=region,
        identity_pool_id=identity_pool_id,
        user_uploads_bucket=config.USER_UPLOADS_BUCKET,
        dry_run=False,
        summary=None,  # status already reflected by the pool summary entry
    )

    return result



def _ssm_parameter_exists(ssm_client, name: str) -> bool:
    """Return True if an SSM parameter exists at the given path."""
    try:
        ssm_client.get_parameter(Name=name, WithDecryption=False)
        return True
    except ssm_client.exceptions.ParameterNotFound:
        return False
    except ClientError as e:
        logger.debug("SSM check failed for %s: %s", name, e)
        return False


def create_ssm_parameters(
    region: str,
    dry_run: bool,
    summary: Summary,
    skip: bool = False,
    hf_token_override: str = "",
):
    logger.info("\n--- SSM Parameters (HuggingFace token) ---")

    ssm = boto3.client("ssm", region_name=region)

    param_paths = [
        config.SSM_HF_TOKEN_PATH,           # FLUX.2 Klein 4B (optional, Apache 2.0)
        config.SSM_HF_TOKEN_TRELLIS_PATH,   # TRELLIS.2-4B (required for model download)
    ]

    all_exist = True
    for path in param_paths:
        if not _ssm_parameter_exists(ssm, path):
            all_exist = False
            break

    if all_exist:
        for path in param_paths:
            logger.info(f"  SSM parameter '{path}'... done (already exists)")
            summary.add("SSM Parameter", path, EXISTED)
        return

    if dry_run:
        for path in param_paths:
            exists = _ssm_parameter_exists(ssm, path)
            if exists:
                logger.info(f"  SSM parameter '{path}'... done (already exists)")
                summary.add("SSM Parameter", path, EXISTED)
            else:
                logger.info(f"  [dry-run] Would create SSM parameter: {path}")
                summary.add("SSM Parameter", path, SKIPPED)
        return

    if skip:
        logger.info("  Skipping SSM parameter creation (--skip-ssm).")
        logger.info("  If you want to set them later, run:")
        for path in param_paths:
            logger.info(
                f"    aws ssm put-parameter --name {path} "
                f"--type SecureString --value hf_xxx --region {region}"
            )
            summary.add("SSM Parameter", path, SKIPPED)
        return

    hf_token = hf_token_override or os.environ.get("HF_TOKEN", "")

    if not hf_token:
        logger.info("")
        logger.info("  A HuggingFace token is REQUIRED for TRELLIS.2-4B.")
        logger.info("  (FLUX.2 Klein 4B is Apache 2.0 and does not strictly require a token,")
        logger.info("   but the scripts use the same token for simplicity.)")
        logger.info("  Get one at: https://huggingface.co/settings/tokens")
        logger.info("  A read-only token is enough.")
        logger.info("")
        logger.info("  Tip: export HF_TOKEN=hf_xxx before running to skip this prompt,")
        logger.info("       or re-run with --skip-ssm and create the params manually.")
        logger.info("")
        try:
            hf_token = getpass.getpass("  Enter your HuggingFace token (empty = skip): ")
        except (EOFError, KeyboardInterrupt):
            logger.warning("\n  Skipping SSM parameters (no token provided).")
            for path in param_paths:
                if not _ssm_parameter_exists(ssm, path):
                    summary.add("SSM Parameter", path, SKIPPED)
            return

    hf_token = hf_token.strip()

    if not hf_token:
        logger.warning("  Skipping SSM parameters (empty token).")
        logger.warning("  TRELLIS.2 endpoint will fail without /sketch-to-3d/hf-token-trellis.")
        for path in param_paths:
            if not _ssm_parameter_exists(ssm, path):
                summary.add("SSM Parameter", path, SKIPPED)
        return

    for path in param_paths:
        if _ssm_parameter_exists(ssm, path):
            logger.info(f"  SSM parameter '{path}'... done (already exists)")
            summary.add("SSM Parameter", path, EXISTED)
            continue

        try:
            ssm.put_parameter(
                Name=path,
                Value=hf_token,
                Type="SecureString",
                Description="HuggingFace API token for Sketch-to-3D",
            )
            logger.info(f"  SSM parameter '{path}'... done (created)")
            summary.add("SSM Parameter", path, CREATED)
        except ClientError as e:
            logger.error(f"  SSM parameter '{path}'... FAILED: {e}")
            summary.add("SSM Parameter", path, FAILED)



def read_env_file(path: Path) -> OrderedDict[str, str]:
    """Parse config.env into an ordered dict."""
    entries = OrderedDict()
    if not path.is_file():
        return entries
    with open(path, encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            key, _, val = stripped.partition("=")
            key = key.strip()
            val = val.strip()
            if key:
                entries[key] = val
    return entries


def write_env_file(path: Path, entries: OrderedDict[str, str]) -> None:
    """Write entries to config.env, preserving comments and structure."""
    existing_lines: list[str] = []
    keys_written: set[str] = set()

    if path.is_file():
        with open(path, encoding="utf-8") as f:
            existing_lines = f.readlines()

    with open(path, "w", encoding="utf-8") as f:
        for line in existing_lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                f.write(line)
                continue
            key, _, _ = stripped.partition("=")
            key = key.strip()
            if key in entries:
                f.write(f"{key}={entries[key]}\n")
                keys_written.add(key)
            else:
                f.write(line)

        new_keys = [k for k in entries if k not in keys_written]
        if new_keys:
            f.write("\n# === Auto-populated by setup_prerequisites.py ===\n")
            for key in new_keys:
                f.write(f"{key}={entries[key]}\n")


def update_config_env(
    cognito_values: dict[str, str],
    region: str,
    account_id: str,
    dry_run: bool,
    summary: Summary,
):
    logger.info("\n--- config.env ---")

    if dry_run:
        logger.info(f"  [dry-run] Would update {CONFIG_ENV} with Cognito resource IDs")
        summary.add("Config", str(CONFIG_ENV), SKIPPED)
        return

    if not CONFIG_ENV.is_file():
        if CONFIG_ENV_EXAMPLE.is_file():
            shutil.copy2(CONFIG_ENV_EXAMPLE, CONFIG_ENV)
            logger.info(f"  Copied {CONFIG_ENV_EXAMPLE.name} -> {CONFIG_ENV.name}")
        else:
            with open(CONFIG_ENV, "w") as f:
                f.write("# Sketch-to-3D - Configuration\n")
                f.write("# Generated by setup_prerequisites.py\n\n")
                f.write("# === Required ===\n")
                f.write(f"AWS_ACCOUNT_ID={account_id}\n")
                f.write(f"AWS_REGION={region}\n\n")
                f.write("# === Cognito ===\n")
                f.write("COGNITO_USER_POOL_ID=\n")
                f.write("COGNITO_USER_POOL_CLIENT_ID=\n")
                f.write("COGNITO_IDENTITY_POOL_ID=\n")
            logger.info(f"  Created new {CONFIG_ENV.name} (no example template found)")

    existing = read_env_file(CONFIG_ENV)

    # Substitute the resolved account/region even when config.env was copied
    # from config.env.example, which ships the literal placeholder
    # "YOUR_AWS_ACCOUNT_ID" (a truthy value, so a bare `not existing.get(...)`
    # would leave the placeholder in place and break every derived name).
    _acct_placeholders = {"", "YOUR_AWS_ACCOUNT_ID", "000000000000"}
    if existing.get("AWS_ACCOUNT_ID", "") in _acct_placeholders:
        existing["AWS_ACCOUNT_ID"] = account_id
    if not existing.get("AWS_REGION"):
        existing["AWS_REGION"] = region

    updated_keys = []
    for key, val in cognito_values.items():
        if val and (not existing.get(key) or existing.get(key) != val):
            existing[key] = val
            updated_keys.append(key)

    write_env_file(CONFIG_ENV, existing)

    if updated_keys:
        logger.info(f"  Updated {CONFIG_ENV.name} with: {', '.join(updated_keys)}")
        summary.add("Config", str(CONFIG_ENV), CREATED)
    else:
        logger.info(f"  {CONFIG_ENV.name} already up to date")
        summary.add("Config", str(CONFIG_ENV), EXISTED)



def main():
    parser = argparse.ArgumentParser(
        description="Setup prerequisites for Sketch-to-3D CDK deployment.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python scripts/setup_prerequisites.py            # create everything\n"
            "  python scripts/setup_prerequisites.py --dry-run  # preview only\n"
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be created without making any changes.",
    )
    parser.add_argument(
        "--skip-ssm",
        action="store_true",
        help="Skip creation of SSM HuggingFace token parameters (create them manually later).",
    )
    args = parser.parse_args()

    logger.info("=" * 60)
    logger.info("Sketch-to-3D - Prerequisites Setup")
    if args.dry_run:
        logger.info("  *** DRY RUN -- no resources will be created ***")
    logger.info("=" * 60)

    logger.info("\nResolving AWS context...")
    try:
        region, account_id = resolve_aws_context()
    except Exception as e:
        logger.error(f"\nERROR: Could not determine AWS identity. Is AWS CLI configured?\n  {e}")
        sys.exit(1)

    logger.info(f"  Region:     {region}")
    logger.info(f"  Account ID: {account_id}")

    # On a fresh clone there is no config.env yet, so config.py was imported with
    # AWS_ACCOUNT_ID unset and froze the derived resource names to the placeholder
    # account "000000000000". Now that STS has resolved the real account/region,
    # publish them to the environment and reload config so every derived name
    # (bucket names, ECR URIs, ...) uses the real account. This is what lets a
    # first-time user run this script with zero manual config.env editing.
    os.environ["AWS_ACCOUNT_ID"] = account_id
    os.environ["AWS_REGION"] = region
    importlib.reload(config)

    summary = Summary()

    bucket_names = [
        config.USER_UPLOADS_BUCKET,
        config.TRELLIS_INPUT_BUCKET,
        config.DISPLAY_BUCKET,
        config.MODELS_BUCKET,
        config.ASYNC_BUCKET,
        config.CODEBUILD_SOURCE_BUCKET,
    ]

    s3 = boto3.client("s3", region_name=region)
    create_s3_buckets(s3, bucket_names, region, account_id, args.dry_run, summary)

    cognito_values = create_cognito_resources(region, args.dry_run, summary)
    create_ssm_parameters(region, args.dry_run, summary, skip=args.skip_ssm)
    update_config_env(cognito_values, region, account_id, args.dry_run, summary)

    summary.print()

    if args.dry_run:
        logger.info("\nDry run complete. Re-run without --dry-run to create resources.\n")
    else:
        logger.info("\nPrerequisites setup complete. You can now run: cdk deploy\n")


if __name__ == "__main__":
    main()
