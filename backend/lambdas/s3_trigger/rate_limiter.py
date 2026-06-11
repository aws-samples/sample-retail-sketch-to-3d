"""Per-user daily rate limiting using DynamoDB atomic counters."""
import logging
import os
import time
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

RATE_LIMIT_TABLE = os.environ.get("RATE_LIMIT_TABLE", "")
DAILY_GENERATION_LIMIT = int(os.environ.get("DAILY_GENERATION_LIMIT", "200"))

_dynamodb = None


def _get_table():
    global _dynamodb
    if _dynamodb is None:
        _dynamodb = boto3.resource("dynamodb")
    return _dynamodb.Table(RATE_LIMIT_TABLE)


def _today_key() -> str:
    """Return today's date as YYYY-MM-DD in UTC."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class RateLimitExceeded(Exception):
    """Raised when a user exceeds their daily generation limit."""

    def __init__(self, identity_id: str, count: int, limit: int):
        self.identity_id = identity_id
        self.count = count
        self.limit = limit
        super().__init__(
            f"User {identity_id} exceeded daily limit: {count}/{limit} generations"
        )


def check_and_increment(identity_id: str) -> int:
    """Atomically increment the user's daily counter. Raises RateLimitExceeded if over limit.

    Returns the new count after increment.
    """
    if not RATE_LIMIT_TABLE:
        logger.warning("RATE_LIMIT_TABLE not configured, skipping rate limit check")
        return 0

    table = _get_table()
    today = _today_key()
    pk = f"{identity_id}#{today}"

    # 48h TTL leaves slack past end-of-day for late-arriving writes / clock skew
    ttl = int(time.time()) + 172800

    try:
        response = table.update_item(
            Key={"pk": pk},
            UpdateExpression="SET #cnt = if_not_exists(#cnt, :zero) + :inc, #ttl = :ttl",
            ExpressionAttributeNames={"#cnt": "count", "#ttl": "ttl"},
            ExpressionAttributeValues={":inc": 1, ":zero": 0, ":ttl": ttl},
            ReturnValues="UPDATED_NEW",
        )
        new_count = int(response["Attributes"]["count"])
    except ClientError as e:
        logger.error("Rate limit DynamoDB error: %s", e)
        # Fail open — table outage must not block legitimate users
        return 0

    if new_count > DAILY_GENERATION_LIMIT:
        # Roll back the increment so the counter clamps at the limit
        try:
            table.update_item(
                Key={"pk": pk},
                UpdateExpression="SET #cnt = #cnt - :inc",
                ExpressionAttributeNames={"#cnt": "count"},
                ExpressionAttributeValues={":inc": 1},
            )
        except ClientError:
            pass
        raise RateLimitExceeded(identity_id, new_count, DAILY_GENERATION_LIMIT)

    logger.info(
        "Rate limit: user %s has %d/%d generations today",
        identity_id,
        new_count,
        DAILY_GENERATION_LIMIT,
    )
    return new_count
