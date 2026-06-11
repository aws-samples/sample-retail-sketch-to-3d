#!/usr/bin/env python3
"""Stop TRELLIS SageMaker endpoint to save costs."""
import boto3
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import config

REGION = config.AWS_REGION
ENDPOINT_NAME = config.TRELLIS_ENDPOINT_NAME


def main():
    sm = boto3.client("sagemaker", region_name=REGION)

    print("=" * 60)
    print("STOPPING TRELLIS ENDPOINT")
    print(f"Endpoint: {ENDPOINT_NAME}")
    print("=" * 60)

    try:
        response = sm.describe_endpoint(EndpointName=ENDPOINT_NAME)
        status = response["EndpointStatus"]
        print(f"\nCurrent status: {status}")
    except sm.exceptions.ClientError:
        print(f"\nWARNING: Endpoint '{ENDPOINT_NAME}' not found")
        sys.exit(0)

    if len(sys.argv) < 2 or sys.argv[1] != "--force":
        confirm = input("\nDelete endpoint? This will stop billing. (y/N): ").strip().lower()
        if confirm != "y":
            print("Cancelled.")
            sys.exit(0)

    print(f"\nDeleting endpoint...")
    sm.delete_endpoint(EndpointName=ENDPOINT_NAME)

    print("Waiting for deletion...")
    waiter = sm.get_waiter("endpoint_deleted")
    waiter.wait(EndpointName=ENDPOINT_NAME, WaiterConfig={"Delay": 10, "MaxAttempts": 60})

    print("\n" + "=" * 60)
    print("OK: TRELLIS endpoint stopped - billing stopped")
    print("  Run create_trellis_endpoint.py to restart")
    print("=" * 60)


if __name__ == "__main__":
    main()
