"""
Token Lambda for phone sketch capture session management.

Routes:
  POST /session        — Create a capture session (requires identityId in body)
  GET  /upload-url     — Get a presigned S3 PUT URL for a valid token
  OPTIONS *            — CORS preflight
"""
import json
import logging
import os
import re
import time
import uuid

import boto3
from boto3.dynamodb.conditions import Key

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

SESSIONS_TABLE = os.environ["SESSIONS_TABLE"]
RAW_CAPTURES_BUCKET = os.environ["RAW_CAPTURES_BUCKET"]
CORS_ORIGIN = os.environ.get("CORS_ORIGIN", "*")

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(SESSIONS_TABLE)
s3_client = boto3.client("s3")

SESSION_TTL_SECONDS = 35 * 60  # must outlast PRESIGN_EXPIRY_SECONDS so claimed sessions don't TTL mid-upload
IDENTITY_ID_PATTERN = re.compile(
    r'^[a-z]{2}-[a-z]+-\d:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
)
PRESIGN_EXPIRY_SECONDS = 30 * 60


def _response(status_code, body):
    """Return an API Gateway-compatible response with CORS headers."""
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": CORS_ORIGIN,
            "Access-Control-Allow-Headers": "Content-Type,Authorization",
            "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
        },
        "body": json.dumps(body),
    }


def _create_session(event):
    """POST /session — create a new capture session."""
    try:
        body = json.loads(event.get("body") or "{}")
    except (json.JSONDecodeError, TypeError):
        body = {}

    identity_id = body.get("identityId")
    if not identity_id:
        logger.warning("Missing identityId in request body")
        return _response(400, {"error": "identityId is required"})

    if not IDENTITY_ID_PATTERN.match(identity_id):
        logger.warning("Invalid identityId format: %s", identity_id)
        return _response(400, {"error": "invalid identityId format"})

    logger.info("Creating capture session for identityId: %s", identity_id)
    session_id = str(uuid.uuid4())
    token = str(uuid.uuid4())
    now = int(time.time())
    ttl = now + SESSION_TTL_SECONDS

    table.put_item(
        Item={
            "sessionId": session_id,
            "token": token,
            "identityId": identity_id,
            "status": "PENDING",
            "createdAt": now,
            "ttl": ttl,
        }
    )

    logger.info("Created session %s", session_id)
    return _response(200, {"sessionId": session_id, "token": token})


def _get_upload_url(event):
    """GET /upload-url?token=X — return a presigned S3 PUT URL."""
    params = event.get("queryStringParameters") or {}
    token = params.get("token")

    if not token:
        logger.warning("Missing token query parameter")
        return _response(400, {"error": "token query parameter is required"})

    logger.info("Upload URL requested for token: %s...", token[:8])

    result = table.query(
        IndexName='token-index',
        KeyConditionExpression=Key('token').eq(token),
    )

    items = result.get("Items", [])
    if not items:
        logger.warning("Invalid token provided")
        return _response(403, {"error": "invalid token"})

    session = items[0]

    if session.get("status") != "PENDING":
        logger.warning("Token already used for session %s", session.get("sessionId"))
        return _response(403, {"error": "token already used"})

    now = int(time.time())
    if now >= session.get("ttl", 0):
        logger.warning("Token expired for session %s", session.get("sessionId"))
        return _response(403, {"error": "token expired"})

    session_id = session["sessionId"]
    s3_key = f"raw-captures/{session_id}.png"

    presigned_url = s3_client.generate_presigned_url(
        "put_object",
        Params={
            "Bucket": RAW_CAPTURES_BUCKET,
            "Key": s3_key,
            "ContentType": "image/png",
        },
        ExpiresIn=PRESIGN_EXPIRY_SECONDS,
    )

    try:
        table.update_item(
            Key={'sessionId': session_id},
            UpdateExpression='SET #s = :s',
            ConditionExpression='#s = :pending',
            ExpressionAttributeNames={'#s': 'status'},
            ExpressionAttributeValues={':s': 'CLAIMED', ':pending': 'PENDING'},
        )
    except dynamodb.meta.client.exceptions.ConditionalCheckFailedException:
        logger.warning("Race condition: session %s already claimed", session_id)
        return _response(403, {"error": "token already used"})

    logger.info("Claimed session %s, generated presigned URL", session_id)
    return _response(200, {"uploadUrl": presigned_url, "sessionId": session_id})


def _get_session_status(event):
    """GET /session-status?sessionId=X — check capture session status."""
    params = event.get("queryStringParameters") or {}
    session_id = params.get("sessionId")

    if not session_id:
        logger.warning("Missing sessionId query parameter")
        return _response(400, {"error": "sessionId query parameter is required"})

    logger.info("Status check for session: %s", session_id)
    response = table.get_item(Key={"sessionId": session_id})
    item = response.get("Item")

    if not item:
        return _response(404, {"error": "session not found"})

    result = {"sessionId": session_id, "status": item.get("status", "PENDING")}
    if item.get("s3Key"):
        result["s3Key"] = item["s3Key"]

    return _response(200, result)


def handler(event, context):
    """Main Lambda entry point for API Gateway proxy integration."""
    method = event.get("httpMethod", "")
    path = event.get("path", "")
    logger.info("%s %s", method, path)

    if method == "OPTIONS":
        return _response(200, {})

    if method == "POST" and path == "/session":
        return _create_session(event)

    if method == "GET" and path == "/upload-url":
        return _get_upload_url(event)

    if method == "GET" and path == "/session-status":
        return _get_session_status(event)

    return _response(404, {"error": "not found"})
