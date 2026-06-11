#!/usr/bin/env python3
"""Create SageMaker async endpoint for Sketch-to-Image (FLUX.2 Klein 4B)."""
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
STACK_NAME = config.STACK_NAME
ENDPOINT_NAME = config.ENDPOINT_NAME
INSTANCE_TYPE = config.INSTANCE_TYPE
STARTUP_TIMEOUT = config.STARTUP_TIMEOUT
MAX_CONCURRENT_INVOCATIONS = config.MAX_CONCURRENT_INVOCATIONS


def get_stack_outputs():
    """Get outputs from CloudFormation stack."""
    cf = boto3.client("cloudformation", region_name=REGION)
    response = cf.describe_stacks(StackName=STACK_NAME)
    outputs = {}
    for output in response["Stacks"][0]["Outputs"]:
        outputs[output["OutputKey"]] = output["OutputValue"]
    return outputs


def main():
    sm = boto3.client("sagemaker", region_name=REGION)
    ecr = boto3.client("ecr", region_name=REGION)
    
    logger.info("=" * 60)
    logger.info("FLUX.2 Klein 4B Distilled - Endpoint Creation")
    logger.info("=" * 60)

    logger.info("\nGetting stack outputs...")
    outputs = get_stack_outputs()
    role_arn = outputs["SageMakerRoleArn"]
    
    # Select the most-recently-pushed image by imagePushedAt and reference it by
    # @digest (not :tag). A fresh build only pushes :latest, so a lexicographic
    # tag sort would be unreliable; pushed-time is always correct. Using @digest
    # also avoids SageMaker's tag caching during rolling updates. Mirrors
    # create_trellis_endpoint.py.
    ecr_repo = config.ECR_REPO_NAME
    images_resp = ecr.describe_images(
        repositoryName=ecr_repo,
        filter={"tagStatus": "TAGGED"},
    )
    image_details = images_resp.get("imageDetails", [])
    if not image_details:
        logger.error("No tagged images found in ECR repository '%s'.", ecr_repo)
        logger.error("Build and push the FLUX container image first "
                     "(cd containers/sketch_to_image && ./build_and_push.sh --codebuild --wait).")
        sys.exit(1)
    target_digest = sorted(image_details, key=lambda x: x["imagePushedAt"])[-1]["imageDigest"]
    ecr_uri = f"{config.ECR_REPO_URI}@{target_digest}"
    
    logger.info("  ECR: %s", ecr_uri)
    logger.info("  Role: %s", role_arn)
    logger.info("  Instance: %s", INSTANCE_TYPE)
    logger.info("  Timeout: %ss (%s min)", STARTUP_TIMEOUT, STARTUP_TIMEOUT // 60)
    
    hf_token = ""
    try:
        ssm = boto3.client("ssm", region_name=REGION)
        resp = ssm.get_parameter(Name=config.SSM_HF_TOKEN_PATH, WithDecryption=True)
        hf_token = resp["Parameter"]["Value"]
        logger.info("  HF_TOKEN: loaded from SSM Parameter Store")
    except Exception:
        hf_token = os.environ.get("HF_TOKEN", "")
        if hf_token:
            logger.info("  HF_TOKEN: loaded from environment variable")
        else:
            logger.info("  HF_TOKEN: not set (optional for Klein 4B -- Apache 2.0)")
    
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    model_name = f"sketch-to-image-{timestamp}"
    config_name = f"sketch-to-image-config-{timestamp}"
    
    logger.info("\nCreating model: %s", model_name)
    sm.create_model(
        ModelName=model_name,
        PrimaryContainer={
            "Image": ecr_uri,
            "Mode": "SingleModel",
            "Environment": {
                "HF_HOME": "/opt/ml/hf_cache",
                "TRANSFORMERS_CACHE": "/opt/ml/hf_cache",
                "HF_HUB_CACHE": "/opt/ml/hf_cache",
                "HF_TOKEN": hf_token,
                "HUGGING_FACE_HUB_TOKEN": hf_token,
                # S3 destinations -- bucket names are account-suffixed
                # (config.py adds the AWS_ACCOUNT_ID), so the in-container
                # defaults would point at the wrong (non-existent) buckets.
                "OUTPUT_S3_BUCKET": config.TRELLIS_INPUT_BUCKET,
                "DISPLAY_S3_BUCKET": config.DISPLAY_BUCKET,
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
                "InstanceType": INSTANCE_TYPE,
                "InitialInstanceCount": 1,
                "ContainerStartupHealthCheckTimeoutInSeconds": STARTUP_TIMEOUT,
            }
        ],
        AsyncInferenceConfig={
            "OutputConfig": {
                "S3OutputPath": f"s3://{async_bucket}/async-inference/output/",
            },
            "ClientConfig": {
                "MaxConcurrentInvocationsPerInstance": MAX_CONCURRENT_INVOCATIONS,
            },
        },
    )
    
    try:
        sm.describe_endpoint(EndpointName=ENDPOINT_NAME)
        logger.info("\nUpdating existing endpoint: %s", ENDPOINT_NAME)
        sm.update_endpoint(
            EndpointName=ENDPOINT_NAME,
            EndpointConfigName=config_name,
        )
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

    # 60 min cap (Delay 30s x 120): a fresh account's first cold start pulls a
    # large image + downloads weights and can exceed the old 30 min cap. On
    # timeout we don't hard-fail — the endpoint is usually still creating.
    waiter = sm.get_waiter("endpoint_in_service")
    try:
        waiter.wait(
            EndpointName=ENDPOINT_NAME,
            WaiterConfig={"Delay": 30, "MaxAttempts": 120}
        )
    except Exception:
        status = sm.describe_endpoint(EndpointName=ENDPOINT_NAME).get("EndpointStatus", "Unknown")
        if status != "InService":
            logger.warning("\nEndpoint '%s' not InService yet (status: %s) after the wait window.",
                           ENDPOINT_NAME, status)
            logger.warning("It is likely still creating — check the SageMaker console; "
                           "no need to re-run unless it shows Failed.")
            return

    logger.info("\n" + "=" * 60)
    logger.info("Endpoint ready: %s", ENDPOINT_NAME)
    logger.info("Instance: %s (2x RTX PRO 6000 Blackwell = 204GB VRAM)", INSTANCE_TYPE)
    logger.info("Model: FLUX.2 Klein 4B Distilled")
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
