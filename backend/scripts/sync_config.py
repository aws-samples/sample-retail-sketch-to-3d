#!/usr/bin/env python3
"""Sync CloudFormation stack outputs into config.env."""

import argparse
import os
import sys
from collections import OrderedDict
from pathlib import Path

import boto3

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import config

STACK_OUTPUTS = {
    config.STACK_NAME: {
        "BucketName": "CDK_BUCKET",
    },
    config.APPSYNC_STACK_NAME: {
        "GraphQLApiUrl": "APPSYNC_ENDPOINT",
    },
    "Sketch3D-Capture": {
        "CaptureApiUrl": "CAPTURE_API_URL",
    },
}

CONFIG_ENV_PATH = Path(__file__).resolve().parent.parent / "config.env"


def get_stack_outputs(cf_client, stack_name: str) -> dict[str, str]:
    """Return {OutputKey: OutputValue} for a stack, or {} if stack not found."""
    try:
        resp = cf_client.describe_stacks(StackName=stack_name)
        outputs = resp["Stacks"][0].get("Outputs", [])
        return {o["OutputKey"]: o["OutputValue"] for o in outputs}
    except cf_client.exceptions.ClientError:
        return {}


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
            f.write("\n# === Auto-populated by sync_config.py ===\n")
            for key in new_keys:
                f.write(f"{key}={entries[key]}\n")


def main():
    parser = argparse.ArgumentParser(description="Sync CloudFormation outputs to config.env")
    parser.add_argument("--region", default=None, help="AWS region (default: from config or AWS_DEFAULT_REGION)")
    args = parser.parse_args()

    # Resolve region from: --region flag, then config (config.env / env vars,
    # already loaded by importing config), then boto3's own resolution.
    # config.env carries AWS_REGION but boto3 does NOT read it, so falling back
    # to config.AWS_REGION here avoids a NoRegionError when AWS_DEFAULT_REGION
    # is not exported in the shell.
    region = args.region or config.AWS_REGION or None

    cf = boto3.client("cloudformation", region_name=region)

    new_values: dict[str, str] = {}
    for stack_name, output_map in STACK_OUTPUTS.items():
        outputs = get_stack_outputs(cf, stack_name)
        if not outputs:
            print(f"  [skip] {stack_name} — not found or not deployed yet")
            continue
        for output_key, env_var in output_map.items():
            if output_key in outputs:
                value = outputs[output_key]
                new_values[env_var] = value
                print(f"  [set]  {env_var}={value}")
            else:
                print(f"  [miss] {stack_name}.{output_key} — output not found")

    if not new_values:
        print("\nNo outputs found. Are the stacks deployed?")
        sys.exit(0)

    existing = read_env_file(CONFIG_ENV_PATH)
    existing.update(new_values)
    write_env_file(CONFIG_ENV_PATH, existing)
    print(f"\nWrote {len(new_values)} value(s) to {CONFIG_ENV_PATH}")


if __name__ == "__main__":
    main()
