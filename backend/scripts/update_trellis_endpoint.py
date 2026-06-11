#!/usr/bin/env python3
"""Update the TRELLIS SageMaker async endpoint with the latest ECR image.

Uses @digest instead of :latest to force SageMaker to pull the new image
(SageMaker caches by tag, so :latest won't pick up new pushes).

CLI:
    --tag TAG               ECR tag to resolve (default: latest)
    --instance-type NAME    Override TRELLIS_INSTANCE_TYPE (eg ml.g7e.12xlarge)
"""
import argparse
import boto3
import logging
import os
import sys
from datetime import datetime

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import config

REGION = config.AWS_REGION
ENDPOINT_NAME = config.TRELLIS_ENDPOINT_NAME
INSTANCE_TYPE = config.TRELLIS_INSTANCE_TYPE
STARTUP_TIMEOUT = 1800  # 30 min — Blackwell kernel JIT + runtime HF download
ASYNC_OUTPUT_BUCKET = config.ASYNC_BUCKET


def resolve_ecr_image(tag: str = "latest") -> str:
    """Resolve a TRELLIS ECR image URI using @digest for the given tag."""
    ecr = boto3.client("ecr", region_name=REGION)
    repo_name = config.TRELLIS_ECR_REPO_NAME
    try:
        resp = ecr.describe_images(
            repositoryName=repo_name,
            imageIds=[{"imageTag": tag}],
        )
        digest = resp["imageDetails"][0]["imageDigest"]
        uri = f"{config.TRELLIS_ECR_REPO_URI}@{digest}"
        logger.info("  ECR image: %s:%s (%s...)", repo_name, tag, digest[:20])
        return uri
    except Exception as e:
        logger.warning("  WARNING: Could not resolve digest for tag %s (%s), falling back to :%s", tag, e, tag)
        return f"{config.TRELLIS_ECR_REPO_URI}:{tag}"


def resolve_role_arn(sm) -> str:
    """Find the SageMaker execution role from existing models or CloudFormation."""
    for prefix in ("trellis-3d", "trellis"):
        models = sm.list_models(NameContains=prefix, MaxResults=10)
        for m in models.get("Models", []):
            try:
                desc = sm.describe_model(ModelName=m["ModelName"])
                role = desc["ExecutionRoleArn"]
                logger.info("  Role found from model '%s'", m["ModelName"])
                return role
            except Exception:
                continue

    try:
        cf = boto3.client("cloudformation", region_name=REGION)
        stack = cf.describe_stacks(StackName=config.STACK_NAME)
        for output in stack["Stacks"][0].get("Outputs", []):
            if output["OutputKey"] == "SageMakerRoleArn":
                logger.info("  Role found from CloudFormation stack")
                return output["OutputValue"]
    except Exception as e:
        logger.warning("  Could not look up role from CloudFormation: %s", e)

    logger.error("  ERROR: Could not find SageMaker execution role.")
    logger.error("  Deploy the CDK stack first or ensure a trellis model exists.")
    sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default="latest", help="ECR image tag to deploy")
    parser.add_argument("--instance-type", default=None,
                        help="Override TRELLIS_INSTANCE_TYPE (e.g. ml.g7e.12xlarge)")
    args = parser.parse_args()

    instance_type = args.instance_type or INSTANCE_TYPE

    sm = boto3.client("sagemaker", region_name=REGION)

    logger.info("=" * 60)
    logger.info("UPDATE TRELLIS ENDPOINT - TRELLIS.2-4B")
    logger.info("=" * 60)
    logger.info("  Endpoint : %s", ENDPOINT_NAME)
    logger.info("  Instance : %s", instance_type)
    logger.info("  Image tag: %s", args.tag)
    logger.info("  Region   : %s", REGION)
    logger.info("  Mode     : ASYNC INFERENCE")

    ecr_image = resolve_ecr_image(tag=args.tag)
    role_arn = resolve_role_arn(sm)
    logger.info("  Role     : %s", role_arn.split("/")[-1])

    hf_token = ""
    try:
        ssm = boto3.client("ssm", region_name=REGION)
        resp = ssm.get_parameter(Name=config.SSM_HF_TOKEN_TRELLIS_PATH, WithDecryption=True)
        hf_token = resp["Parameter"]["Value"]
        logger.info("  HF_TOKEN : loaded from SSM")
    except Exception:
        hf_token = os.environ.get("HF_TOKEN", "")
        logger.info("  HF_TOKEN : %s", "loaded from env" if hf_token else "not set")

    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    model_name = f"trellis-3d-{timestamp}"
    config_name = f"trellis-3d-config-{timestamp}"

    logger.info("\n1/3 Creating model: %s", model_name)
    sm.create_model(
        ModelName=model_name,
        PrimaryContainer={
            "Image": ecr_image,
            "Mode": "SingleModel",
            "Environment": {
                "HF_HOME": "/tmp/huggingface",
                "HF_TOKEN": hf_token,
                "OUTPUT_BUCKET": config.MODELS_BUCKET,
                "CDK_BUCKET": config.CDK_BUCKET,
                "AWS_REGION": REGION,
            },
        },
        ExecutionRoleArn=role_arn,
    )
    logger.info("  Model created")

    logger.info("\n2/3 Creating async config: %s", config_name)
    sm.create_endpoint_config(
        EndpointConfigName=config_name,
        ProductionVariants=[
            {
                "VariantName": "primary",
                "ModelName": model_name,
                "InstanceType": instance_type,
                "InitialInstanceCount": 1,
                "ContainerStartupHealthCheckTimeoutInSeconds": STARTUP_TIMEOUT,
            }
        ],
        AsyncInferenceConfig={
            "OutputConfig": {
                "S3OutputPath": f"s3://{ASYNC_OUTPUT_BUCKET}/trellis-inference/output/",
                "S3FailurePath": f"s3://{ASYNC_OUTPUT_BUCKET}/trellis-inference/failure/",
            },
            "ClientConfig": {
                "MaxConcurrentInvocationsPerInstance": config.TRELLIS_MAX_CONCURRENT,
            },
        },
    )
    logger.info("  Config created")

    logger.info("\n3/3 Updating endpoint: %s", ENDPOINT_NAME)
    sm.update_endpoint(
        EndpointName=ENDPOINT_NAME,
        EndpointConfigName=config_name,
    )

    logger.info("\nWaiting for InService (15-20 min)...")
    logger.info("  (Ctrl+C to detach — update continues in background)")

    try:
        waiter = sm.get_waiter("endpoint_in_service")
        waiter.wait(
            EndpointName=ENDPOINT_NAME,
            WaiterConfig={"Delay": 30, "MaxAttempts": 60},
        )
        logger.info("\n" + "=" * 60)
        logger.info("TRELLIS ENDPOINT UPDATED: %s", ENDPOINT_NAME)
        logger.info("=" * 60)
    except KeyboardInterrupt:
        logger.info("\n\nDetached. Check status with:")
        logger.info(
            "  aws sagemaker describe-endpoint --endpoint-name %s --region %s "
            "--query EndpointStatus",
            ENDPOINT_NAME, REGION,
        )

    logger.info("\nREMINDER: Run 'python scripts/stop_endpoint.py' when done!")


if __name__ == "__main__":
    main()
