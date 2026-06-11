"""
Unit tests for capture_token Lambda handler.

Mocks DynamoDB and S3 clients so no AWS credentials are needed.
"""
import json
import os
import time
import unittest
from unittest.mock import MagicMock, patch

# Set env vars BEFORE importing handler
os.environ["SESSIONS_TABLE"] = "test-sessions"
os.environ["RAW_CAPTURES_BUCKET"] = "test-raw-captures"
os.environ["CORS_ORIGIN"] = "https://example.com"

import handler  # noqa: E402


class TestCreateSession(unittest.TestCase):
    """POST /session tests."""

    @patch.object(handler, "table")
    def test_creates_session_and_returns_token(self, mock_table):
        mock_table.put_item = MagicMock()

        event = {
            "httpMethod": "POST",
            "path": "/session",
            "body": json.dumps({"identityId": "us-east-1:11111111-1111-1111-1111-111111111111"}),
        }

        result = handler.handler(event, None)

        self.assertEqual(result["statusCode"], 200)
        body = json.loads(result["body"])
        self.assertIn("sessionId", body)
        self.assertIn("token", body)
        # Both should be UUID-shaped strings
        self.assertEqual(len(body["sessionId"].split("-")), 5)
        self.assertEqual(len(body["token"].split("-")), 5)

        # Verify DynamoDB put_item was called with correct shape
        mock_table.put_item.assert_called_once()
        item = mock_table.put_item.call_args[1]["Item"]
        self.assertEqual(item["status"], "PENDING")
        self.assertEqual(item["identityId"], "us-east-1:11111111-1111-1111-1111-111111111111")
        self.assertIn("ttl", item)

    @patch.object(handler, "table")
    def test_rejects_missing_identity_id(self, mock_table):
        event = {
            "httpMethod": "POST",
            "path": "/session",
            "body": json.dumps({}),
        }

        result = handler.handler(event, None)

        self.assertEqual(result["statusCode"], 400)
        body = json.loads(result["body"])
        self.assertIn("error", body)
        mock_table.put_item.assert_not_called()

    @patch.object(handler, "table")
    def test_rejects_no_body(self, mock_table):
        event = {
            "httpMethod": "POST",
            "path": "/session",
            "body": None,
        }

        result = handler.handler(event, None)

        self.assertEqual(result["statusCode"], 400)


class TestGetUploadUrl(unittest.TestCase):
    """GET /upload-url tests."""

    @patch.object(handler, "s3_client")
    @patch.object(handler, "table")
    def test_returns_presigned_url_for_valid_token(self, mock_table, mock_s3):
        now = int(time.time())
        mock_table.query.return_value = {
            "Items": [
                {
                    "sessionId": "sess-001",
                    "token": "tok-valid",
                    "status": "PENDING",
                    "ttl": now + 600,
                }
            ]
        }
        mock_s3.generate_presigned_url.return_value = "https://s3.amazonaws.com/presigned"

        event = {
            "httpMethod": "GET",
            "path": "/upload-url",
            "queryStringParameters": {"token": "tok-valid"},
        }

        result = handler.handler(event, None)

        self.assertEqual(result["statusCode"], 200)
        body = json.loads(result["body"])
        self.assertEqual(body["uploadUrl"], "https://s3.amazonaws.com/presigned")
        self.assertEqual(body["sessionId"], "sess-001")

        # Verify presign was called with correct bucket and key
        mock_s3.generate_presigned_url.assert_called_once()
        call_args = mock_s3.generate_presigned_url.call_args
        self.assertEqual(call_args[0][0], "put_object")
        params = call_args[1]["Params"]
        self.assertEqual(params["Bucket"], "test-raw-captures")
        self.assertEqual(params["Key"], "raw-captures/sess-001.png")

        # Verify token lookup uses the GSI query, not a table scan
        mock_table.query.assert_called_once()
        self.assertEqual(mock_table.query.call_args[1]["IndexName"], "token-index")
        mock_table.scan.assert_not_called()

    @patch.object(handler, "s3_client")
    @patch.object(handler, "table")
    def test_rejects_expired_token(self, mock_table, mock_s3):
        mock_table.query.return_value = {
            "Items": [
                {
                    "sessionId": "sess-002",
                    "token": "tok-expired",
                    "status": "PENDING",
                    "ttl": int(time.time()) - 1,  # already expired
                }
            ]
        }

        event = {
            "httpMethod": "GET",
            "path": "/upload-url",
            "queryStringParameters": {"token": "tok-expired"},
        }

        result = handler.handler(event, None)

        self.assertEqual(result["statusCode"], 403)
        body = json.loads(result["body"])
        self.assertIn("expired", body["error"])

    @patch.object(handler, "table")
    def test_rejects_missing_token_parameter(self, mock_table):
        event = {
            "httpMethod": "GET",
            "path": "/upload-url",
            "queryStringParameters": {},
        }

        result = handler.handler(event, None)

        self.assertEqual(result["statusCode"], 400)
        body = json.loads(result["body"])
        self.assertIn("token", body["error"])

    @patch.object(handler, "table")
    def test_rejects_missing_query_string(self, mock_table):
        event = {
            "httpMethod": "GET",
            "path": "/upload-url",
            "queryStringParameters": None,
        }

        result = handler.handler(event, None)

        self.assertEqual(result["statusCode"], 400)

    @patch.object(handler, "table")
    def test_rejects_unknown_token(self, mock_table):
        mock_table.query.return_value = {"Items": []}

        event = {
            "httpMethod": "GET",
            "path": "/upload-url",
            "queryStringParameters": {"token": "tok-nonexistent"},
        }

        result = handler.handler(event, None)

        self.assertEqual(result["statusCode"], 403)
        body = json.loads(result["body"])
        self.assertIn("invalid", body["error"])

    @patch.object(handler, "s3_client")
    @patch.object(handler, "table")
    def test_rejects_already_used_token(self, mock_table, mock_s3):
        mock_table.scan.return_value = {
            "Items": [
                {
                    "sessionId": "sess-003",
                    "token": "tok-used",
                    "status": "COMPLETED",
                    "ttl": int(time.time()) + 600,
                }
            ]
        }

        event = {
            "httpMethod": "GET",
            "path": "/upload-url",
            "queryStringParameters": {"token": "tok-used"},
        }

        result = handler.handler(event, None)

        self.assertEqual(result["statusCode"], 403)
        body = json.loads(result["body"])
        self.assertIn("already used", body["error"])


class TestOptions(unittest.TestCase):
    """OPTIONS preflight tests."""

    def test_options_returns_cors_headers(self):
        event = {
            "httpMethod": "OPTIONS",
            "path": "/session",
        }

        result = handler.handler(event, None)

        self.assertEqual(result["statusCode"], 200)
        headers = result["headers"]
        self.assertEqual(headers["Access-Control-Allow-Origin"], "https://example.com")
        self.assertIn("POST", headers["Access-Control-Allow-Methods"])


class TestNotFound(unittest.TestCase):
    """Unknown route tests."""

    def test_unknown_route_returns_404(self):
        event = {
            "httpMethod": "DELETE",
            "path": "/unknown",
        }

        result = handler.handler(event, None)

        self.assertEqual(result["statusCode"], 404)


if __name__ == "__main__":
    unittest.main()
