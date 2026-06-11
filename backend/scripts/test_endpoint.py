#!/usr/bin/env python3
"""Test the Sketch-to-Image (FLUX) SageMaker async endpoint."""
import argparse
import base64
import boto3
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import config


def upload_payload_to_s3(payload: str, request_id: str, region: str) -> str:
    """Upload the JSON payload to S3 for async invocation."""
    s3 = boto3.client("s3", region_name=region)
    bucket = config.ASYNC_BUCKET
    # Matches the production s3_trigger Lambda naming for FLUX async inputs.
    key = f"async-inputs/{request_id}.json"

    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=payload,
        ContentType="application/json",
    )

    s3_uri = f"s3://{bucket}/{key}"
    print(f"Payload uploaded: {s3_uri}")
    return s3_uri


def invoke_endpoint(sketch_path: str, endpoint_name: str, region: str, **kwargs):
    """Invoke the FLUX async endpoint with a base64-encoded sketch image."""
    with open(sketch_path, "rb") as f:
        sketch_b64 = base64.b64encode(f.read()).decode("utf-8")

    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    request_id = f"test-{timestamp}"

    payload = json.dumps({
        "sketch": sketch_b64,
        "color": kwargs.get("color", "beige"),
        "material": kwargs.get("material", "cotton"),
        "garment_type": kwargs.get("garment_type", "jacket"),
        "sketch_strength": kwargs.get("sketch_strength", 0.2),
        "request_id": request_id,
    })

    print(f"Endpoint: {endpoint_name}")
    print(f"Sketch: {sketch_path}")
    print(f"Request ID: {request_id}")
    print("\nInvoking async endpoint...")

    sm_runtime = boto3.client("sagemaker-runtime", region_name=region)
    response = sm_runtime.invoke_endpoint_async(
        EndpointName=endpoint_name,
        ContentType="application/json",
        InputLocation=upload_payload_to_s3(payload, request_id, region),
    )

    output_location = response.get("OutputLocation", "")
    print(f"\nOutput location: {output_location}")
    return output_location, request_id


def poll_for_completion(output_location: str, region: str, timeout: int = 600):
    """Poll S3 for the async inference output and summarize the result."""
    if not output_location.startswith("s3://"):
        print("No valid output location to poll.")
        return None

    parts = output_location.replace("s3://", "").split("/", 1)
    bucket = parts[0]
    key = parts[1] if len(parts) > 1 else ""

    s3 = boto3.client("s3", region_name=region)
    start = time.time()

    print(f"\nPolling for result (timeout: {timeout}s)...")
    while time.time() - start < timeout:
        try:
            response = s3.get_object(Bucket=bucket, Key=key)
            body = response["Body"].read().decode("utf-8")
            print(f"\nResult received after {int(time.time() - start)}s.")
            result = json.loads(body)

            if "error" in result:
                print(f"Error: {result['error']}")
                return result

            print(f"  image_s3_uri:          {result.get('image_s3_uri')}")
            print(f"  trellis_image_s3_uri:  {result.get('trellis_image_s3_uri')}")
            print(f"  seed:                  {result.get('seed')}")
            print(f"  prompt:                {result.get('prompt')}")

            _download_display_image(result.get("image_s3_uri"), region)
            return result
        except s3.exceptions.NoSuchKey:
            elapsed = int(time.time() - start)
            print(f"  Waiting... ({elapsed}s)", end="\r")
            time.sleep(10)  # nosemgrep: arbitrary-sleep — polling S3 for async result

    print(f"\nTimed out after {timeout}s waiting for result.")
    return None


def _download_display_image(image_s3_uri: str, region: str):
    """Best-effort download of the generated display image to a local PNG."""
    if not image_s3_uri or not image_s3_uri.startswith("s3://"):
        return

    parts = image_s3_uri.replace("s3://", "").split("/", 1)
    bucket = parts[0]
    key = parts[1] if len(parts) > 1 else ""
    if not key:
        return

    try:
        s3 = boto3.client("s3", region_name=region)
        response = s3.get_object(Bucket=bucket, Key=key)
        output_path = Path(key).stem + "_generated.png"
        with open(output_path, "wb") as f:
            f.write(response["Body"].read())
        print(f"\nDisplay image saved: {output_path}")
    except Exception as e:  # noqa: BLE001 - best-effort convenience download
        print(f"\nCould not download display image: {e}")


def main():
    parser = argparse.ArgumentParser(
        description="Test the FLUX Sketch-to-Image SageMaker async endpoint"
    )
    parser.add_argument("sketch", help="Path to a local sketch image")
    parser.add_argument("--endpoint", default=config.ENDPOINT_NAME)
    parser.add_argument("--region", default=config.AWS_REGION)
    parser.add_argument("--color", default="beige")
    parser.add_argument("--material", default="cotton")
    parser.add_argument("--garment-type", default="jacket")
    parser.add_argument("--sketch-strength", type=float, default=0.2)
    parser.add_argument(
        "--wait",
        action="store_true",
        help="Poll for completion after invocation",
    )
    args = parser.parse_args()

    print("=" * 60)
    print("FLUX Sketch-to-Image Endpoint Test (async)")
    print("=" * 60)

    output_location, _request_id = invoke_endpoint(
        sketch_path=args.sketch,
        endpoint_name=args.endpoint,
        region=args.region,
        color=args.color,
        material=args.material,
        garment_type=args.garment_type,
        sketch_strength=args.sketch_strength,
    )

    if args.wait:
        poll_for_completion(output_location, args.region)
    else:
        print("\nUse --wait flag to poll for completion.")


if __name__ == "__main__":
    main()
