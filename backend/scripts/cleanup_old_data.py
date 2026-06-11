#!/usr/bin/env python3
"""
Cleanup script to delete S3 objects older than a specified cutoff date.

Deletes from:
- USER_UPLOADS_BUCKET (original sketches)
- DISPLAY_BUCKET (display images)
- TRELLIS_INPUT_BUCKET (TRELLIS input images)
- MODELS_BUCKET (3D models and videos)
- ASYNC_BUCKET (async inference outputs)

Usage:
    python scripts/cleanup_old_data.py --cutoff-date 2026-02-09 --dry-run
    python scripts/cleanup_old_data.py --cutoff-date 2026-02-09  # Actually delete
"""

import boto3
import argparse
from datetime import datetime, timezone
from typing import List, Dict
import sys
from pathlib import Path
import re
import logging

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config

UUID_PATTERN = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    re.IGNORECASE
)

BUCKETS = [
    config.USER_UPLOADS_BUCKET,
    config.DISPLAY_BUCKET,
    config.TRELLIS_INPUT_BUCKET,
    config.MODELS_BUCKET,
    config.ASYNC_BUCKET,
]


def is_renamed_file(key: str) -> bool:
    """
    Check if file has been renamed (custom name, not UUID-based).
    Renamed files are considered "saved" and should be preserved.

    Examples:
      - models/trench.glb -> True (renamed, keep it)
      - outputs/trench.glb -> True (renamed, keep it)
      - models/64099347-bda3-4a39-a403-775d9b47ad49.glb -> False (UUID, can delete)
      - outputs/my-favorite-design.png -> True (renamed, keep it)
    """
    filename = key.split("/")[-1]

    if not filename or filename.endswith("/"):
        return False

    if UUID_PATTERN.search(filename):
        return False

    # In outputs/models/videos folders, a non-UUID name means a user renamed it.
    # Restrict to known media extensions to avoid sparing stray .json metadata.
    if any(folder in key for folder in ["/outputs/", "models/", "/videos/", "videos/"]):
        if filename.endswith((".glb", ".png", ".mp4")):
            return True

    return False


def list_old_objects(
    s3_client, bucket: str, cutoff_date: datetime, preserve_renamed: bool = True
) -> List[Dict[str, str]]:
    """List all objects in bucket older than cutoff_date."""
    logger.info(f"\n Scanning bucket: {bucket}")

    old_objects = []
    preserved_count = 0
    paginator = s3_client.get_paginator("list_objects_v2")

    try:
        for page in paginator.paginate(Bucket=bucket):
            if "Contents" not in page:
                continue

            for obj in page["Contents"]:
                last_modified = obj["LastModified"]
                if last_modified < cutoff_date:
                    if preserve_renamed and is_renamed_file(obj["Key"]):
                        preserved_count += 1
                        continue

                    old_objects.append({
                        "Key": obj["Key"],
                        "LastModified": last_modified.isoformat(),
                        "Size": obj["Size"],
                    })

        logger.info(f"  Found {len(old_objects)} objects before {cutoff_date.date()}")
        if preserve_renamed and preserved_count > 0:
            logger.info(f"   Preserved {preserved_count} renamed files (non-UUID names)")
        return old_objects

    except s3_client.exceptions.NoSuchBucket:
        logger.warning(f"  WARNING: Bucket does not exist: {bucket}")
        return []
    except Exception as e:
        logger.error(f"  ERROR: Error scanning bucket: {e}")
        return []


def delete_objects_batch(s3_client, bucket: str, objects: List[Dict[str, str]], dry_run: bool = False) -> int:
    """Delete objects in batches of 1000 (S3 DeleteObjects API limit)."""
    if not objects:
        return 0

    deleted_count = 0
    batch_size = 1000

    for i in range(0, len(objects), batch_size):
        batch = objects[i:i + batch_size]
        keys = [{"Key": obj["Key"]} for obj in batch]

        if dry_run:
            logger.info(f"  [DRY RUN] Would delete {len(keys)} objects")
            deleted_count += len(keys)
        else:
            try:
                response = s3_client.delete_objects(
                    Bucket=bucket,
                    Delete={"Objects": keys, "Quiet": False}
                )

                deleted = len(response.get("Deleted", []))
                errors = response.get("Errors", [])

                deleted_count += deleted

                if errors:
                    logger.warning(f"  WARNING: {len(errors)} deletion errors:")
                    for error in errors[:5]:
                        logger.warning(f"    - {error['Key']}: {error['Message']}")

            except Exception as e:
                logger.error(f"  ERROR: Error deleting batch: {e}")

    return deleted_count


def format_size(size_bytes: int) -> str:
    """Format bytes as human-readable size."""
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size_bytes < 1024.0:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.2f} PB"


def main():
    parser = argparse.ArgumentParser(
        description="Delete S3 objects older than cutoff date"
    )
    parser.add_argument(
        "--cutoff-date",
        required=True,
        help="Delete objects before this date (YYYY-MM-DD format)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be deleted without actually deleting",
    )
    parser.add_argument(
        "--bucket",
        help="Only clean specific bucket (default: all buckets)",
    )
    parser.add_argument(
        "--include-renamed",
        action="store_true",
        help="Also delete renamed files (default: preserve non-UUID filenames like trench.glb)",
    )

    args = parser.parse_args()

    try:
        cutoff_date = datetime.strptime(args.cutoff_date, "%Y-%m-%d")
        cutoff_date = cutoff_date.replace(tzinfo=timezone.utc)
    except ValueError:
        print("ERROR: Invalid date format. Use YYYY-MM-DD (e.g., 2026-02-09)")
        return 1

    logger.info("=" * 60)
    logger.info("  S3 Cleanup Script")
    logger.info("=" * 60)
    logger.info(f"Cutoff date: {cutoff_date.date()}")
    logger.info(f"Mode: {'DRY RUN (no deletion)' if args.dry_run else 'LIVE (will delete)'}")
    logger.info(f"Preserve renamed: {'No' if args.include_renamed else 'Yes (keeping non-UUID files)'}")

    buckets_to_clean = [args.bucket] if args.bucket else BUCKETS

    logger.info(f"Buckets: {', '.join(buckets_to_clean)}")
    logger.info("=" * 60)

    s3_client = boto3.client("s3", region_name=config.AWS_REGION)

    total_objects = 0
    total_size = 0
    total_deleted = 0

    preserve_renamed = not args.include_renamed
    for bucket in buckets_to_clean:
        old_objects = list_old_objects(s3_client, bucket, cutoff_date, preserve_renamed)

        if old_objects:
            bucket_size = sum(obj["Size"] for obj in old_objects)
            total_objects += len(old_objects)
            total_size += bucket_size

            logger.info(f"  Total size: {format_size(bucket_size)}")

            if len(old_objects) <= 10:
                logger.info(f"  Objects to delete:")
                for obj in old_objects:
                    logger.info(f"    - {obj['Key']} ({obj['LastModified']})")
            else:
                logger.info(f"  Sample objects (showing 5 of {len(old_objects)}):")
                for obj in old_objects[:5]:
                    logger.info(f"    - {obj['Key']} ({obj['LastModified']})")

            if not args.dry_run:
                logger.info(f"    Deleting {len(old_objects)} objects...")

            deleted = delete_objects_batch(s3_client, bucket, old_objects, args.dry_run)
            total_deleted += deleted

            if not args.dry_run:
                logger.info(f"  SUCCESS: Deleted {deleted} objects")

    logger.info("\n" + "=" * 60)
    logger.info(" Summary")
    logger.info("=" * 60)
    logger.info(f"Total objects found: {total_objects}")
    logger.info(f"Total size: {format_size(total_size)}")

    if args.dry_run:
        logger.warning(f"\nWARNING: DRY RUN: No objects were deleted")
        logger.info(f"   Run without --dry-run to actually delete")
    else:
        logger.info(f"SUCCESS: Deleted: {total_deleted} objects")

    logger.info("=" * 60)

    return 0


if __name__ == "__main__":
    sys.exit(main())
