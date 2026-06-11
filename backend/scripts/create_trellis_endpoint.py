#!/usr/bin/env python3
"""Create SageMaker async endpoint for TRELLIS.2-4B 3D generation.

Requires SageMaker endpoint quota for the configured instance type
(see TRELLIS_INSTANCE_TYPE in config.env). Request via Service Quotas console.

CLI:
    --tag TAG              ECR image tag to deploy (default: latest pushed)
    --instance-type NAME   Override TRELLIS_INSTANCE_TYPE
"""
import argparse
import boto3
import logging
import os
import sys
import time
from datetime import datetime

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import config

REGION = config.AWS_REGION
STACK_NAME = config.STACK_NAME
ENDPOINT_NAME = config.TRELLIS_ENDPOINT_NAME
INSTANCE_TYPE = config.TRELLIS_INSTANCE_TYPE


def check_quota(instance_type: str):
    """Check if the account has quota for the configured endpoint instance.

    Looks up the quota by name ('{instance_type} for endpoint usage') so this
    works for any GPU SKU (g5, g7e, g6, ...) without hardcoding a quota code.
    """
    quota_name = f"{instance_type} for endpoint usage"
    try:
        sq = boto3.client("service-quotas", region_name=REGION)
        paginator = sq.get_paginator("list_service_quotas")
        for page in paginator.paginate(ServiceCode="sagemaker"):
            for q in page["Quotas"]:
                if q["QuotaName"] == quota_name:
                    if q["Value"] < 1:
                        logger.warning("WARNING: Your %s quota is %s.", quota_name, q["Value"])
                        logger.warning("  Request an increase in the Service Quotas console:")
                        logger.warning("  Service: Amazon SageMaker")
                        logger.warning("  Quota: %s", quota_name)
                    return
        logger.warning("WARNING: Quota '%s' not found in this region — verify manually.", quota_name)
    except Exception as e:
        logger.warning("WARNING: Could not check SageMaker quota: %s", e)
        logger.warning("  Ensure you have quota for %s endpoint instances.", instance_type)
        logger.warning("")


def get_stack_outputs():
    """Get outputs from CloudFormation stack."""
    cf = boto3.client("cloudformation", region_name=REGION)
    response = cf.describe_stacks(StackName=STACK_NAME)
    outputs = {}
    for output in response["Stacks"][0]["Outputs"]:
        outputs[output["OutputKey"]] = output["OutputValue"]
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default=None,
                        help="ECR tag to deploy (default: latest pushed image)")
    parser.add_argument("--instance-type", default=None,
                        help="Override TRELLIS_INSTANCE_TYPE")
    args = parser.parse_args()

    instance_type = args.instance_type or INSTANCE_TYPE

    check_quota(instance_type)

    sm = boto3.client("sagemaker", region_name=REGION)
    ecr = boto3.client("ecr", region_name=REGION)

    logger.info("=" * 60)
    logger.info("TRELLIS.2-4B - Endpoint Creation")
    logger.info("=" * 60)

    logger.info("\nGetting stack outputs...")
    outputs = get_stack_outputs()
    role_arn = outputs["SageMakerRoleArn"]

    # Use @digest instead of :tag -- SageMaker caches by tag, so :latest
    # won't pick up new pushes during rolling updates.
    ecr_repo = config.TRELLIS_ECR_REPO_NAME
    if args.tag:
        images_resp = ecr.describe_images(
            repositoryName=ecr_repo,
            imageIds=[{"imageTag": args.tag}],
        )
    else:
        images_resp = ecr.describe_images(
            repositoryName=ecr_repo,
            filter={"tagStatus": "TAGGED"},
        )
    image_details = images_resp.get("imageDetails", [])
    if not image_details:
        logger.error("No tagged images found in ECR repository '%s'.", ecr_repo)
        logger.error("Push a TRELLIS container image first. Example:")
        logger.error("  docker build -t %s .", ecr_repo)
        logger.error("  docker tag %s:latest %s:latest", ecr_repo, config.TRELLIS_ECR_REPO_URI)
        logger.error("  docker push %s:latest", config.TRELLIS_ECR_REPO_URI)
        sys.exit(1)
    if args.tag:
        target_digest = image_details[0]["imageDigest"]
    else:
        sorted_images = sorted(image_details, key=lambda x: x["imagePushedAt"])
        target_digest = sorted_images[-1]["imageDigest"]
    ecr_uri = f"{config.TRELLIS_ECR_REPO_URI}@{target_digest}"

    logger.info("  ECR: %s", ecr_uri)
    logger.info("  Role: %s", role_arn)
    logger.info("  Instance: %s", instance_type)
    logger.info("  Max concurrent: %s", config.TRELLIS_MAX_CONCURRENT)
    logger.info("  Timeout: 600s (10 min)")

    hf_token = ""
    try:
        ssm = boto3.client("ssm", region_name=REGION)
        resp = ssm.get_parameter(Name=config.SSM_HF_TOKEN_TRELLIS_PATH, WithDecryption=True)
        hf_token = resp["Parameter"]["Value"]
        logger.info("  HF_TOKEN: loaded from SSM Parameter Store")
    except Exception:
        hf_token = os.environ.get("HF_TOKEN", "")
        if hf_token:
            logger.info("  HF_TOKEN: loaded from environment variable")
        else:
            logger.info("  HF_TOKEN: not set")

    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    model_name = f"trellis-3d-{timestamp}"
    config_name = f"trellis-3d-config-{timestamp}"

    logger.info("\nCreating model: %s", model_name)
    sm.create_model(
        ModelName=model_name,
        PrimaryContainer={
            "Image": ecr_uri,
            "Mode": "SingleModel",
            "Environment": {
                "HF_HOME": "/opt/ml/hf_cache",
                "HF_TOKEN": hf_token,
                "OUTPUT_BUCKET": config.MODELS_BUCKET,
                "CDK_BUCKET": config.CDK_BUCKET,
            },
        },
        ExecutionRoleArn=role_arn,
    )

    async_bucket = config.ASYNC_BUCKET

    logger.info("Creating config: %s", config_name)
    sm.create_endpoint_config(
        EndpointConfigName=config_name,
        ProductionVariants=[
            {
                "VariantName": "primary",
                "ModelName": model_name,
                "InstanceType": instance_type,
                "InitialInstanceCount": 1,
                "ContainerStartupHealthCheckTimeoutInSeconds": 1800,
            }
        ],
        AsyncInferenceConfig={
            "OutputConfig": {
                "S3OutputPath": f"s3://{async_bucket}/trellis-inference/output/",
                "S3FailurePath": f"s3://{async_bucket}/trellis-inference/failure/",
            },
            "ClientConfig": {
                "MaxConcurrentInvocationsPerInstance": config.TRELLIS_MAX_CONCURRENT,
            },
        },
    )

    try:
        resp = sm.describe_endpoint(EndpointName=ENDPOINT_NAME)
        status = resp["EndpointStatus"]
        logger.info("\nEndpoint '%s' exists with status: %s", ENDPOINT_NAME, status)

        # Wait for transient states to resolve before taking action.
        if status in ("Creating", "Updating"):
            logger.info("Waiting for endpoint to leave '%s' state (polling every 30s, up to 20 min)...", status)
            for attempt in range(1, 41):  # 40 attempts x 30s = 20 min
                time.sleep(30)  # nosemgrep: arbitrary-sleep — polling SageMaker endpoint status
                resp = sm.describe_endpoint(EndpointName=ENDPOINT_NAME)
                status = resp["EndpointStatus"]
                logger.info("  Poll %d/40: status=%s", attempt, status)
                if status not in ("Creating", "Updating"):
                    break
            else:
                logger.error("Endpoint still in '%s' state after 20 minutes. Aborting.", status)
                sys.exit(1)
            logger.info("Endpoint transitioned to '%s'.", status)

        if status == "InService":
            logger.info("Updating endpoint with new config: %s", config_name)
            sm.update_endpoint(
                EndpointName=ENDPOINT_NAME,
                EndpointConfigName=config_name,
            )
        elif status == "Failed":
            logger.warning("Endpoint is in Failed state. Deleting and recreating...")
            sm.delete_endpoint(EndpointName=ENDPOINT_NAME)
            waiter_del = sm.get_waiter("endpoint_deleted")
            waiter_del.wait(EndpointName=ENDPOINT_NAME, WaiterConfig={"Delay": 15, "MaxAttempts": 40})
            logger.info("Creating new endpoint: %s", ENDPOINT_NAME)
            sm.create_endpoint(
                EndpointName=ENDPOINT_NAME,
                EndpointConfigName=config_name,
            )
        elif status == "Deleting":
            logger.error("Endpoint is being deleted. Please wait and re-run this script.")
            sys.exit(1)
        else:
            logger.error("Unexpected endpoint status: %s. Please check the SageMaker console.", status)
            sys.exit(1)

    except sm.exceptions.ClientError as e:
        if "Could not find endpoint" in str(e):
            logger.info("\nCreating new endpoint: %s", ENDPOINT_NAME)
            sm.create_endpoint(
                EndpointName=ENDPOINT_NAME,
                EndpointConfigName=config_name,
            )
        else:
            raise

    logger.info("\nWaiting for InService (15-20 min typical; up to ~60 for a cold "
                "first deploy with large weight downloads)...")
    logger.info("   You can monitor progress in the SageMaker console.")

    # 60 min cap (Delay 30s x 120): a fresh account's first cold start downloads
    # gated DINOv3/RMBG + the TRELLIS weights and can exceed the old 30 min cap.
    waiter = sm.get_waiter("endpoint_in_service")
    try:
        waiter.wait(
            EndpointName=ENDPOINT_NAME,
            WaiterConfig={"Delay": 30, "MaxAttempts": 120}
        )
    except Exception:
        status = sm.describe_endpoint(EndpointName=ENDPOINT_NAME).get("EndpointStatus", "Unknown")
        if status != "InService":
            logger.warning("\nEndpoint '%s' not InService yet (status: %s) after the wait window. "
                           "It is likely still creating — check the SageMaker console.",
                           ENDPOINT_NAME, status)
            return

    resp = sm.describe_endpoint(EndpointName=ENDPOINT_NAME)
    failure_reason = resp.get("FailureReason", "")

    if failure_reason:
        logger.error("\n" + "=" * 60)
        logger.error("WARNING: Endpoint shows InService but has health issues!")
        logger.error("=" * 60)
        logger.error("FailureReason: %s", failure_reason)
        logger.error("\nThis usually means containers are failing health checks.")
        logger.error("Check CloudWatch logs:")
        logger.error("  aws logs tail /aws/sagemaker/Endpoints/%s --follow", ENDPOINT_NAME)
        logger.error("=" * 60)
        sys.exit(1)

    logger.info("\n" + "=" * 60)
    logger.info("Endpoint ready: %s", ENDPOINT_NAME)
    logger.info("Instance: %s (2x RTX PRO 6000 Blackwell = 204GB VRAM)", INSTANCE_TYPE)
    logger.info("Max concurrent inferences: %s", config.TRELLIS_MAX_CONCURRENT)
    logger.info("Model: TRELLIS.2-4B")
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
