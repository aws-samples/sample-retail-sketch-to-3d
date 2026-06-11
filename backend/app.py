#!/usr/bin/env python3
"""Sketch-to-3D CDK app -- Sketch -> Image -> 3D pipeline."""
import aws_cdk as cdk
import config
from stacks.sketch_to_image_stack import SketchToImageStack
from stacks.s3_trigger_stack import S3TriggerStack
from stacks.trellis_stack import TrellisStack
from stacks.appsync_stack import AppSyncStack
from stacks.capture_stack import CaptureStack

app = cdk.App()

# Pin all stacks to the configured account/region so CDK never falls back
# to the CLI's default profile.
env = cdk.Environment(account=config.AWS_ACCOUNT_ID, region=config.AWS_REGION)

backend_stack = SketchToImageStack(
    app,
    "Sketch3D-Backend",
    env=env,
    description="Retail Sketch-to-3D - Core infrastructure (IAM, S3, ECR, CodeBuild, SNS)",
)

s3_trigger_stack = S3TriggerStack(
    app,
    "Sketch3D-ImageGeneration",
    env=env,
    sagemaker_endpoint_name=config.ENDPOINT_NAME,
    cdk_bucket_name=backend_stack.bucket.bucket_name,
    alert_topic_arn=backend_stack.alert_topic.topic_arn,
    description="Retail Sketch-to-3D - FLUX image generation trigger",
)
s3_trigger_stack.add_dependency(backend_stack)

trellis_stack = TrellisStack(
    app,
    "Sketch3D-3DGeneration",
    env=env,
    trellis_endpoint_name=config.TRELLIS_ENDPOINT_NAME,
    cdk_bucket_name=backend_stack.bucket.bucket_name,
    alert_topic_arn=backend_stack.alert_topic.topic_arn,
    description="Retail Sketch-to-3D - TRELLIS image-to-3D generation trigger",
)
trellis_stack.add_dependency(backend_stack)

appsync_stack = AppSyncStack(
    app,
    "Sketch3D-API",
    env=env,
    user_pool_id=config.COGNITO_USER_POOL_ID,
    cdk_bucket_name=backend_stack.bucket.bucket_name,
    alert_topic_arn=backend_stack.alert_topic.topic_arn,
    description="Retail Sketch-to-3D - AppSync GraphQL API",
)
appsync_stack.add_dependency(backend_stack)

capture_stack = CaptureStack(
    app,
    "Sketch3D-Capture",
    env=env,
    user_pool_id=config.COGNITO_USER_POOL_ID,
    appsync_api_url=appsync_stack.api_url,
    appsync_api_arn=appsync_stack.api.arn,
    description="Retail Sketch-to-3D - Phone sketch capture",
)
capture_stack.add_dependency(appsync_stack)

app.synth()
