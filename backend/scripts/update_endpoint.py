#!/usr/bin/env python3
"""Update SageMaker async endpoint with a new container image.

CLI:
    --tag TAG               ECR tag to resolve (default: latest)
    --instance-type NAME    Override INSTANCE_TYPE (e.g. ml.g7e.12xlarge)
"""
import argparse
import boto3
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import config

REGION = config.AWS_REGION
ENDPOINT_NAME = config.ENDPOINT_NAME
INSTANCE_TYPE = config.INSTANCE_TYPE
STARTUP_TIMEOUT = config.STARTUP_TIMEOUT
ACCOUNT_ID = config.AWS_ACCOUNT_ID

DISPLAY_BUCKET = config.DISPLAY_BUCKET

ASYNC_OUTPUT_BUCKET = config.ASYNC_BUCKET
ASYNC_OUTPUT_PREFIX = "async-inference/output/"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default="latest", help="ECR image tag to deploy")
    parser.add_argument("--instance-type", default=None,
                        help="Override INSTANCE_TYPE (e.g. ml.g7e.12xlarge)")
    args = parser.parse_args()

    instance_type = args.instance_type or INSTANCE_TYPE

    sm = boto3.client("sagemaker", region_name=REGION)

    print("=" * 60)
    print("UPDATE ENDPOINT - FLUX.2 Klein 4B Distilled")
    print("=" * 60)
    print(f"  Endpoint:  {ENDPOINT_NAME}")
    print(f"  Instance:  {instance_type}")
    print(f"  Image tag: {args.tag}")
    print(f"  Region:    {REGION}")
    print(f"  Mode:      async inference")

    # SageMaker caches by tag, so :latest doesn't pick up new pushes — pin to @digest.
    ecr = boto3.client("ecr", region_name=REGION)
    repo_name = config.ECR_REPO_URI.split("/")[-1]
    try:
        resp = ecr.describe_images(
            repositoryName=repo_name,
            imageIds=[{"imageTag": args.tag}],
        )
        digest = resp["imageDetails"][0]["imageDigest"]
        ecr_image = f"{config.ECR_REPO_URI}@{digest}"
        print(f"   ECR image: {repo_name}:{args.tag} ({digest[:20]}...)")
    except Exception as e:
        print(f"   WARNING: Could not resolve digest for tag {args.tag} ({e}), falling back to :{args.tag}")
        ecr_image = f"{config.ECR_REPO_URI}:{args.tag}"

    print("\nFinding SageMaker execution role...")
    role_arn = None
    
    models = sm.list_models(NameContains="sketch-to-image", MaxResults=10)
    for model_summary in models.get("Models", []):
        try:
            model = sm.describe_model(ModelName=model_summary["ModelName"])
            role_arn = model["ExecutionRoleArn"]
            print(f"   Found role from model: {model_summary['ModelName']}")
            break
        except:
            continue
    
    if not role_arn:
        try:
            cf = boto3.client("cloudformation", region_name=REGION)
            stack = cf.describe_stacks(StackName=config.STACK_NAME)
            for output in stack["Stacks"][0].get("Outputs", []):
                if output["OutputKey"] == "SageMakerRoleArn":
                    role_arn = output["OutputValue"]
                    print(f"   Found role from CloudFormation stack output")
                    break
        except Exception as e:
            print(f"   Could not look up role from CloudFormation: {e}")

    if not role_arn:
        print("   ERROR: Could not find SageMaker execution role.")
        print("   Deploy the CDK stack first, or set an existing model with the correct role.")
        sys.exit(1)
    
    print(f"   Role: {role_arn.split('/')[-1]}")
    
    hf_token = ""
    try:
        ssm = boto3.client("ssm", region_name=REGION)
        resp = ssm.get_parameter(Name=config.SSM_HF_TOKEN_PATH, WithDecryption=True)
        hf_token = resp["Parameter"]["Value"]
        print("   HF_TOKEN: loaded from SSM Parameter Store")
    except Exception:
        hf_token = os.environ.get("HF_TOKEN", "")
        if hf_token:
            print(f"   HF_TOKEN: loaded from environment variable")
        else:
            print("   HF_TOKEN: not set (optional for Klein 4B — Apache 2.0)")
    
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    model_name = f"sketch-to-image-v8-{timestamp}"
    config_name = f"sketch-to-image-config-v8-{timestamp}"
    
    print(f"\n1/3 Creating model: {model_name}")
    sm.create_model(
        ModelName=model_name,
        PrimaryContainer={
            "Image": ecr_image,
            "Mode": "SingleModel",
            "Environment": {
                "HF_HOME": "/tmp/huggingface",
                "TRANSFORMERS_CACHE": "/tmp/huggingface",
                "HF_HUB_CACHE": "/tmp/huggingface",
                "HF_TOKEN": hf_token,
                "HUGGING_FACE_HUB_TOKEN": hf_token,
                # OUTPUT_S3_BUCKET: where the trellis-ready image is uploaded
                # (triggers trellis_trigger Lambda via S3 event)
                "OUTPUT_S3_BUCKET": config.TRELLIS_INPUT_BUCKET,
                # DISPLAY_S3_BUCKET: where the display image is uploaded
                # (separate bucket to avoid triggering TRELLIS)
                "DISPLAY_S3_BUCKET": DISPLAY_BUCKET,
                "AWS_REGION": REGION,
            },
        },
        ExecutionRoleArn=role_arn,
    )
    print("SUCCESS: Model created")
    
    print(f"\n2/3 Creating async config: {config_name}")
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
                "S3OutputPath": f"s3://{ASYNC_OUTPUT_BUCKET}/{ASYNC_OUTPUT_PREFIX}",
            },
            "ClientConfig": {
                "MaxConcurrentInvocationsPerInstance": 8,
            },
        },
    )
    print("SUCCESS: Async config created")
    
    print(f"\n3/3 Updating endpoint: {ENDPOINT_NAME}")
    sm.update_endpoint(
        EndpointName=ENDPOINT_NAME,
        EndpointConfigName=config_name,
    )
    
    print("\nWaiting for InService (15-20 min)...")
    print("   (You can Ctrl+C and check status later)")
    
    try:
        waiter = sm.get_waiter("endpoint_in_service")
        waiter.wait(
            EndpointName=ENDPOINT_NAME,
            WaiterConfig={"Delay": 30, "MaxAttempts": 60}
        )
        print("\n" + "=" * 60)
        print(f"SUCCESS: ENDPOINT UPDATED: {ENDPOINT_NAME}")
        print("=" * 60)
    except KeyboardInterrupt:
        print("\n\nWARNING: Update in progress. Check status with:")
        print(f"   aws sagemaker describe-endpoint --endpoint-name {ENDPOINT_NAME} --region {REGION}")
    
    print("\nWARNING: REMINDER: Run 'python scripts/stop_endpoint.py' when done!")


if __name__ == "__main__":
    main()
