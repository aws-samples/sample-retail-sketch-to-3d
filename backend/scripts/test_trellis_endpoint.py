#!/usr/bin/env python3
"""Test the TRELLIS SageMaker async endpoint."""
import argparse
import boto3
import json
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import config

REGION = config.AWS_REGION
ENDPOINT_NAME = config.TRELLIS_ENDPOINT_NAME


def invoke_endpoint(image_s3_uri: str):
    """Invoke the TRELLIS endpoint with an image S3 URI."""
    sm_runtime = boto3.client("sagemaker-runtime", region_name=REGION)

    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    job_id = f"test-{timestamp}"

    payload = json.dumps({
        "image_s3_uri": image_s3_uri,
        "job_id": job_id,
    })

    print(f"Endpoint: {ENDPOINT_NAME}")
    print(f"Image: {image_s3_uri}")
    print(f"Job ID: {job_id}")
    print(f"\nInvoking async endpoint...")

    response = sm_runtime.invoke_endpoint_async(
        EndpointName=ENDPOINT_NAME,
        ContentType="application/json",
        InputLocation=upload_payload_to_s3(payload, job_id),
    )

    output_location = response.get("OutputLocation", "")
    print(f"\nOutput location: {output_location}")
    return output_location, job_id


def upload_payload_to_s3(payload: str, job_id: str) -> str:
    """Upload the JSON payload to S3 for async invocation."""
    s3 = boto3.client("s3", region_name=REGION)
    bucket = config.ASYNC_BUCKET
    key = f"trellis-inference/input/{job_id}.json"

    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=payload,
        ContentType="application/json",
    )

    s3_uri = f"s3://{bucket}/{key}"
    print(f"Payload uploaded: {s3_uri}")
    return s3_uri


def poll_for_completion(output_location: str, timeout: int = 600):
    """Poll S3 for the async inference output."""
    if not output_location.startswith("s3://"):
        print("No valid output location to poll.")
        return

    parts = output_location.replace("s3://", "").split("/", 1)
    bucket = parts[0]
    key = parts[1] if len(parts) > 1 else ""

    s3 = boto3.client("s3", region_name=REGION)
    start = time.time()

    print(f"\nPolling for result (timeout: {timeout}s)...")
    while time.time() - start < timeout:
        try:
            response = s3.get_object(Bucket=bucket, Key=key)
            body = response["Body"].read().decode("utf-8")
            print(f"\nResult received after {int(time.time() - start)}s:")
            print(body)
            return body
        except s3.exceptions.NoSuchKey:
            elapsed = int(time.time() - start)
            print(f"  Waiting... ({elapsed}s)", end="\r")
            time.sleep(10)  # nosemgrep: arbitrary-sleep — polling S3 for async result

    print(f"\nTimed out after {timeout}s waiting for result.")
    return None


def main():
    parser = argparse.ArgumentParser(description="Test TRELLIS SageMaker endpoint")
    parser.add_argument(
        "image_s3_uri",
        nargs="?",
        default=f"s3://{config.TRELLIS_INPUT_BUCKET}/test/sample.png",
        help="S3 URI of the input image (default: test sample)",
    )
    parser.add_argument(
        "--wait",
        action="store_true",
        help="Poll for completion after invocation",
    )
    args = parser.parse_args()

    print("=" * 60)
    print("TRELLIS Endpoint Test")
    print("=" * 60)

    output_location, job_id = invoke_endpoint(args.image_s3_uri)

    if args.wait:
        poll_for_completion(output_location)
    else:
        print("\nUse --wait flag to poll for completion.")


if __name__ == "__main__":
    main()
