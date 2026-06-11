#!/usr/bin/env python3
"""Tear down all Sketch-to-3D resources — the symmetric counterpart of
setup_prerequisites.py + the CDK stacks.

`cdk destroy --all` only removes the five CDK stacks. A lot of the deployment
lives OUTSIDE CloudFormation: the SageMaker endpoints/configs/models (created
by scripts/create_endpoint.py), the S3 buckets and Cognito pools (created by
setup_prerequisites.py), the Cognito/SMS IAM roles, the ECR repos, and the
Amplify app. This script removes all of it so the account returns to a clean
slate.

A few stack resources use RemovalPolicy.RETAIN and therefore SURVIVE
`cdk destroy` (so the deployment's data is not lost on an accidental destroy):
the JobsTable (DynamoDB) and the backend "Sketch3DBucket" (S3). This script
sweeps those retained leftovers explicitly so the account returns to a truly
clean slate.

Order matters (dependencies):
  1. SageMaker endpoints  -> stops billing first
  2. SageMaker endpoint-configs + models
  3. cdk destroy --all     -> removes the 5 stacks (lambdas, AppSync, the
                              Capture raw-captures bucket, VPC, alarms, ...).
                              NOTE: the JobsTable and the backend Sketch3DBucket
                              are RETAIN and are NOT removed here -> see 4 & 7.
  4. DynamoDB JobsTable(s)  -> retained by cdk destroy; sweep Sketch3D-*JobsTable*
  5. S3 buckets created by setup_prerequisites (empty + delete)
  6. Cognito user pool + identity pool
  7. Backend Sketch3DBucket -> RETAIN + auto-named; empty + delete (incl. orphans)
  8. IAM roles/policies created by setup_prerequisites (+ any leftover
     Sketch3D-* role orphaned by cdk destroy, e.g. the API Gateway CloudWatch
     role)
  9. ECR repos (force-deleted; CDK leaves non-empty repos behind)
 10. Amplify app

Use --dry-run first to preview. Use --keep-ssm to preserve the HuggingFace SSM
parameters (so you don't have to re-store the token on the next deploy). The
SageMaker service quota is account-level and is never touched.
"""
import argparse
import logging
import os
import subprocess
import sys

import boto3
from botocore.exceptions import ClientError

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import config  # noqa: E402

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

STACKS = [
    "Sketch3D-Capture",
    "Sketch3D-API",
    "Sketch3D-ImageGeneration",
    "Sketch3D-3DGeneration",
    "Sketch3D-Backend",
]

# Buckets created by setup_prerequisites.py (NOT by CDK). The CDK bucket and the
# Capture raw-captures bucket are owned by the stacks and removed by cdk destroy.
SETUP_BUCKETS = [
    config.USER_UPLOADS_BUCKET,
    config.TRELLIS_INPUT_BUCKET,
    config.DISPLAY_BUCKET,
    config.MODELS_BUCKET,
    config.ASYNC_BUCKET,
    config.CODEBUILD_SOURCE_BUCKET,
]

ENDPOINTS = [config.ENDPOINT_NAME, config.TRELLIS_ENDPOINT_NAME]
ECR_REPOS = [config.ECR_REPO_NAME, config.TRELLIS_ECR_REPO_NAME]

IAM_ROLES = [
    "Sketch3DCognitoSmsRole",
    "Sketch3D-CognitoAuthRole",
    "Sketch3D-CognitoUnauthRole",
]

COGNITO_USER_POOL_NAME = "sketch-to-3d-users"
COGNITO_IDENTITY_POOL_NAME = "sketch-to-3d-identity"

SSM_PARAMS = [config.SSM_HF_TOKEN_PATH, config.SSM_HF_TOKEN_TRELLIS_PATH]


def _confirm(prompt: str) -> bool:
    try:
        return input(f"{prompt} [y/N] ").strip().lower() == "y"
    except EOFError:
        return False


def _try(fn, label, dry_run):
    if dry_run:
        logger.info(f"  [dry-run] Would delete {label}")
        return
    try:
        fn()
        logger.info(f"  Deleted {label}")
    except ClientError as e:
        logger.info(f"  {label}: {e.response['Error']['Code']}")


def _list_names(client, op, list_key, name_key):
    names = []
    try:
        paginator = client.get_paginator(op)
        for page in paginator.paginate():
            names += [i[name_key] for i in page.get(list_key, [])]
    except Exception:
        pass
    return names


def delete_endpoints(region, dry_run):
    logger.info("\n--- SageMaker endpoints + configs + models ---")
    sm = boto3.client("sagemaker", region_name=region)
    for ep in ENDPOINTS:
        try:
            sm.describe_endpoint(EndpointName=ep)
            _try(lambda: sm.delete_endpoint(EndpointName=ep), f"endpoint {ep}", dry_run)
        except ClientError:
            logger.info(f"  Endpoint {ep}: not present")

    for cfg in _list_names(sm, "list_endpoint_configs", "EndpointConfigs", "EndpointConfigName"):
        if any(t in cfg for t in ("sketch-to-3d", "trellis-3d", "sketch-to-image")):
            _try(lambda c=cfg: sm.delete_endpoint_config(EndpointConfigName=c),
                 f"endpoint-config {cfg}", dry_run)
    for mdl in _list_names(sm, "list_models", "Models", "ModelName"):
        if any(t in mdl for t in ("sketch-to-3d", "trellis-3d", "sketch-to-image")):
            _try(lambda m=mdl: sm.delete_model(ModelName=m), f"model {mdl}", dry_run)


def _stack_status(cfn, name):
    """Return a stack's status, or None if it does not exist."""
    try:
        return cfn.describe_stacks(StackName=name)["Stacks"][0]["StackStatus"]
    except ClientError:
        return None


def _cfn_delete_all(region, dry_run):
    """Fallback when `cdk destroy` fails: delete the stacks directly via
    CloudFormation, in dependency order (STACKS is already ordered Capture ->
    API -> 3D/Image -> Backend), waiting for each to reach DELETE_COMPLETE.
    Handles stacks stuck in ROLLBACK_FAILED/REVIEW_IN_PROGRESS (a plain
    delete-stack call clears those). This is what makes a repeated
    teardown/redeploy cycle reliable even after an interrupted deploy."""
    cfn = boto3.client("cloudformation", region_name=region)
    for name in STACKS:
        status = _stack_status(cfn, name)
        if status is None:
            logger.info(f"  Stack {name}: already gone")
            continue
        if dry_run:
            logger.info(f"  [dry-run] Would delete-stack {name} (status {status})")
            continue
        logger.info(f"  Deleting stack {name} (status {status})...")
        try:
            cfn.delete_stack(StackName=name)
            waiter = cfn.get_waiter("stack_delete_complete")
            waiter.wait(StackName=name,
                        WaiterConfig={"Delay": 15, "MaxAttempts": 80})
            logger.info(f"  Stack {name}: DELETE_COMPLETE")
        except ClientError as e:
            logger.info(f"  Stack {name}: {e.response['Error']['Code']} - {e.response['Error'].get('Message', '')[:120]}")


def _stacks_remaining(region):
    """Names of app stacks that still exist (any non-deleted status)."""
    cfn = boto3.client("cloudformation", region_name=region)
    return [s for s in STACKS if _stack_status(cfn, s) is not None]


def cdk_destroy(region, dry_run):
    logger.info("\n--- CDK stacks (cdk destroy --all) ---")
    if dry_run:
        logger.info(f"  [dry-run] Would run: cdk destroy --all ({', '.join(STACKS)})")
        logger.info("  [dry-run] Fallback path: aws cloudformation delete-stack per stack")
        return True
    env = {**os.environ, "JSII_SILENCE_WARNING_UNTESTED_NODE_VERSION": "1"}
    result = subprocess.run(["cdk", "destroy", "--all", "--force"],
                            cwd=BACKEND_DIR, env=env, check=False)
    # `cdk destroy` can fail silently (app fails to synth, or a stack is in a
    # non-destroyable state like REVIEW_IN_PROGRESS/ROLLBACK_FAILED). Verify the
    # stacks are actually gone; if not, fall back to direct CloudFormation
    # deletion. We MUST clear the stacks before delete_iam_roles() runs, or the
    # role sweep removes roles the stacks still need and wedges them in
    # DELETE_FAILED.
    remaining = _stacks_remaining(region)
    if result.returncode != 0 or remaining:
        logger.info(f"  cdk destroy did not remove all stacks (rc={result.returncode}, "
                    f"remaining={remaining or 'none'}); using CloudFormation fallback.")
        _cfn_delete_all(region, dry_run)
        still = _stacks_remaining(region)
        if still:
            logger.warning(f"  WARNING: stacks still present after fallback: {still}. "
                           f"NOT sweeping IAM roles (they may be needed to delete these). "
                           f"Re-run teardown once these are resolved.")
            return False
    return True


def delete_dynamodb_tables(region, dry_run):
    """Delete the JobsTable(s). The JobsTable is RemovalPolicy.RETAIN with a
    CDK auto-generated name (Sketch3D-API-JobsTable<hash>), so `cdk destroy`
    leaves it behind and stale copies accumulate across deploy/destroy cycles.
    We sweep every table named like the JobsTable. The Capture sessions table
    is part of a stack with DESTROY and is removed by cdk destroy; the
    sketch-to-3d-rate-limits table is also DESTROY-managed."""
    logger.info("\n--- DynamoDB JobsTable(s) (RETAIN, swept) ---")
    ddb = boto3.client("dynamodb", region_name=region)
    try:
        names = ddb.list_tables().get("TableNames", [])
    except ClientError as e:
        logger.info(f"  list_tables: {e.response['Error']['Code']}")
        return
    targets = [n for n in names if "JobsTable" in n and n.startswith("Sketch3D")]
    if not targets:
        logger.info("  No JobsTable found.")
        return
    for name in targets:
        _try(lambda n=name: ddb.delete_table(TableName=n), f"DynamoDB table {name}", dry_run)


def _empty_and_delete_bucket(s3, s3c, name, dry_run):
    try:
        s3c.head_bucket(Bucket=name)
    except ClientError:
        logger.info(f"  Bucket {name}: not present")
        return
    if dry_run:
        logger.info(f"  [dry-run] Would empty + delete bucket: {name}")
        return
    try:
        bucket = s3.Bucket(name)
        bucket.object_versions.delete()
        bucket.delete()
        logger.info(f"  Emptied + deleted bucket: {name}")
    except ClientError as e:
        logger.info(f"  Bucket {name}: {e.response['Error']['Code']}")


def empty_and_delete_buckets(region, dry_run):
    logger.info("\n--- S3 buckets (setup_prerequisites) ---")
    s3 = boto3.resource("s3", region_name=region)
    s3c = boto3.client("s3", region_name=region)
    for name in SETUP_BUCKETS:
        _empty_and_delete_bucket(s3, s3c, name, dry_run)


def delete_cdk_backend_buckets(region, dry_run):
    """Delete the backend stack's RETAIN, CDK auto-named buckets. The
    Sketch3D-Backend stack creates TWO such buckets that survive cdk destroy:
      - Sketch3DBucket      -> sketch3d-backend-sketch3dbucket<hash> (versioned)
      - the CloudTrail Trail logs bucket -> sketch3d-backend-sketch3dtrails3<hash>
    Both share the "sketch3d-backend-" prefix derived from the stack name. Sweep
    every bucket with that prefix so stale copies don't accumulate across
    deploy/destroy cycles. The bootstrap CDK assets bucket is named
    cdk-<qualifier>-assets-* and does NOT match this prefix, so it is untouched."""
    logger.info("\n--- Backend buckets (RETAIN, swept) ---")
    s3 = boto3.resource("s3", region_name=region)
    s3c = boto3.client("s3", region_name=region)
    try:
        all_buckets = [b["Name"] for b in s3c.list_buckets().get("Buckets", [])]
    except ClientError as e:
        logger.info(f"  list_buckets: {e.response['Error']['Code']}")
        return
    targets = [b for b in all_buckets if b.startswith("sketch3d-backend-")]
    if not targets:
        logger.info("  No backend buckets found.")
        return
    for name in targets:
        _empty_and_delete_bucket(s3, s3c, name, dry_run)


def delete_cognito(region, dry_run):
    logger.info("\n--- Cognito user + identity pools ---")
    idp = boto3.client("cognito-idp", region_name=region)
    ident = boto3.client("cognito-identity", region_name=region)
    pool_id = None
    try:
        paginator = idp.get_paginator("list_user_pools")
        for page in paginator.paginate(MaxResults=60):
            for p in page["UserPools"]:
                if p["Name"] == COGNITO_USER_POOL_NAME:
                    pool_id = p["Id"]
    except Exception:
        pass
    if pool_id:
        _try(lambda: idp.delete_user_pool(UserPoolId=pool_id), f"user pool {pool_id}", dry_run)
    else:
        logger.info("  User pool: not present")
    try:
        for p in ident.list_identity_pools(MaxResults=60).get("IdentityPools", []):
            if p["IdentityPoolName"] == COGNITO_IDENTITY_POOL_NAME:
                _try(lambda i=p: ident.delete_identity_pool(IdentityPoolId=i["IdentityPoolId"]),
                     f"identity pool {p['IdentityPoolId']}", dry_run)
    except Exception:
        logger.info("  Identity pool: not present")


def _delete_role(iam, role, dry_run):
    if dry_run:
        logger.info(f"  [dry-run] Would delete role: {role}")
        return
    try:
        for p in iam.list_attached_role_policies(RoleName=role).get("AttachedPolicies", []):
            iam.detach_role_policy(RoleName=role, PolicyArn=p["PolicyArn"])
        for pn in iam.list_role_policies(RoleName=role).get("PolicyNames", []):
            iam.delete_role_policy(RoleName=role, PolicyName=pn)
        iam.delete_role(RoleName=role)
        logger.info(f"  Deleted role: {role}")
    except ClientError as e:
        logger.info(f"  Role {role}: {e.response['Error']['Code']}")


def delete_iam_roles(dry_run):
    logger.info("\n--- IAM roles ---")
    iam = boto3.client("iam")
    # Named roles created by setup_prerequisites.
    for role in IAM_ROLES:
        try:
            iam.get_role(RoleName=role)
        except ClientError:
            logger.info(f"  Role {role}: not present")
            continue
        _delete_role(iam, role, dry_run)
    # Sweep any leftover Sketch3D-* roles orphaned by cdk destroy (e.g. the API
    # Gateway account CloudWatch role, which is created outside the stack).
    leftovers = [r["RoleName"] for r in _list_names_full(iam)
                 if r["RoleName"].startswith("Sketch3D")]
    for role in leftovers:
        _delete_role(iam, role, dry_run)


def _list_names_full(iam):
    roles = []
    try:
        paginator = iam.get_paginator("list_roles")
        for page in paginator.paginate():
            roles += page.get("Roles", [])
    except Exception:
        pass
    return roles


def delete_ecr_repos(region, dry_run):
    logger.info("\n--- ECR repositories ---")
    ecr = boto3.client("ecr", region_name=region)
    for repo in ECR_REPOS:
        try:
            ecr.describe_repositories(repositoryNames=[repo])
        except ClientError:
            logger.info(f"  ECR repo {repo}: not present")
            continue
        # force=True removes the repo even when it still holds images.
        _try(lambda r=repo: ecr.delete_repository(repositoryName=r, force=True),
             f"ECR repo {repo}", dry_run)


def delete_amplify(region, dry_run):
    logger.info("\n--- Amplify app ---")
    amp = boto3.client("amplify", region_name=region)
    try:
        for app in amp.list_apps(maxResults=50).get("apps", []):
            if "sketch-to-3d" in app.get("name", "").lower():
                _try(lambda a=app: amp.delete_app(appId=a["appId"]),
                     f"amplify app {app['name']} ({app['appId']})", dry_run)
    except Exception:
        logger.info("  Amplify app: not present")


def delete_ssm(region, dry_run):
    logger.info("\n--- SSM HuggingFace parameters ---")
    ssm = boto3.client("ssm", region_name=region)
    for name in SSM_PARAMS:
        _try(lambda n=name: ssm.delete_parameter(Name=n), f"SSM param {name}", dry_run)


def main():
    parser = argparse.ArgumentParser(description="Tear down all Sketch-to-3D resources.")
    parser.add_argument("--dry-run", action="store_true", help="Preview without deleting.")
    parser.add_argument("--keep-ssm", action="store_true",
                        help="Preserve the HuggingFace SSM token parameters.")
    parser.add_argument("--yes", action="store_true", help="Skip the confirmation prompt.")
    args = parser.parse_args()

    region = config.AWS_REGION

    logger.info("=" * 60)
    logger.info("SKETCH-TO-3D TEARDOWN")
    logger.info("=" * 60)
    logger.info(f"  Region: {region}  Account: {config.AWS_ACCOUNT_ID}")
    logger.info(f"  Mode: {'DRY-RUN' if args.dry_run else 'DESTROY'}")
    logger.info(f"  SSM HF token: {'KEEP' if args.keep_ssm else 'DELETE'}")
    logger.info("  (SageMaker service quota is account-level and is NOT touched.)")

    if not args.dry_run and not args.yes:
        if not _confirm("\nThis permanently deletes the deployment. Continue?"):
            logger.info("Aborted.")
            return

    delete_endpoints(region, args.dry_run)
    stacks_gone = cdk_destroy(region, args.dry_run)
    delete_dynamodb_tables(region, args.dry_run)
    empty_and_delete_buckets(region, args.dry_run)
    delete_cdk_backend_buckets(region, args.dry_run)
    delete_cognito(region, args.dry_run)
    # Only sweep IAM roles once the stacks are confirmed gone. If stacks remain
    # (cdk destroy AND the CloudFormation fallback both failed), deleting their
    # roles would wedge them in DELETE_FAILED — so we skip the sweep and tell
    # the user to re-run. dry-run reports stacks_gone is True (nothing deleted).
    if stacks_gone:
        delete_iam_roles(args.dry_run)
    else:
        logger.info("\n--- IAM roles ---")
        logger.info("  SKIPPED (stacks still present; re-run teardown after they delete).")
    delete_ecr_repos(region, args.dry_run)
    delete_amplify(region, args.dry_run)
    if not args.keep_ssm:
        delete_ssm(region, args.dry_run)
    else:
        logger.info("\n--- SSM HuggingFace parameters ---")
        logger.info("  Kept (--keep-ssm)")

    logger.info("\n" + "=" * 60)
    if args.dry_run:
        logger.info("Dry run complete.")
    elif stacks_gone:
        logger.info("Teardown complete.")
    else:
        logger.info("Teardown INCOMPLETE — stacks remain. Re-run teardown.py.")
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
