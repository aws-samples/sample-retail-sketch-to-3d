"""
Unit tests for the preprocess_sketch Lambda handler.
"""
import io
import os
from unittest.mock import MagicMock, patch

from PIL import Image, ImageDraw
import pytest

# Set required env vars before importing handler
os.environ["SESSIONS_TABLE"] = "test-sessions-table"
os.environ["USER_UPLOADS_BUCKET"] = "test-user-uploads-bucket"
os.environ["RAW_CAPTURES_BUCKET"] = "test-raw-captures-bucket"
os.environ["APPSYNC_API_URL"] = "https://test-appsync.example.com/graphql"
os.environ["AWS_REGION"] = "us-east-1"

import handler


def _make_test_image():
    """Create a synthetic test image: white background with dark lines (sketch-like)."""
    img = Image.new("RGB", (200, 200), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    # Draw some dark lines to simulate a sketch
    draw.line([(50, 50), (150, 50)], fill=(30, 30, 30), width=2)
    draw.line([(50, 50), (50, 150)], fill=(30, 30, 30), width=2)
    draw.line([(50, 150), (150, 150)], fill=(30, 30, 30), width=2)
    draw.line([(150, 50), (150, 150)], fill=(30, 30, 30), width=2)
    draw.ellipse([(70, 70), (130, 130)], outline=(20, 20, 20), width=2)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_s3_event(bucket, key):
    """Build a minimal S3 event record."""
    return {
        "Records": [
            {
                "s3": {
                    "bucket": {"name": bucket},
                    "object": {"key": key},
                }
            }
        ]
    }


class TestProcessSketch:
    """Test full sketch processing pipeline."""

    @patch.object(handler, "call_appsync")
    @patch.object(handler, "dynamodb")
    @patch.object(handler, "s3_client")
    def test_processes_sketch_end_to_end(self, mock_s3, mock_dynamo, mock_appsync):
        """Processes sketch, uploads cleaned image, deletes raw, notifies AppSync, updates DynamoDB."""
        session_id = "abc-123"
        identity_id = "us-east-1:user-456"
        bucket = "test-raw-captures-bucket"
        key = f"raw-captures/{session_id}.png"
        raw_image_bytes = _make_test_image()

        # Mock DynamoDB get_item to return session with identityId
        mock_table = MagicMock()
        mock_dynamo.Table.return_value = mock_table
        mock_table.get_item.return_value = {
            "Item": {
                "sessionId": session_id,
                "identityId": identity_id,
                "status": "PENDING",
            }
        }

        # Mock S3 head_object for the file-size guard (must be <= MAX_SKETCH_BYTES)
        mock_s3.head_object.return_value = {"ContentLength": len(raw_image_bytes)}

        # Mock S3 get_object to return test image bytes
        mock_body = MagicMock()
        mock_body.read.return_value = raw_image_bytes
        mock_s3.get_object.return_value = {"Body": mock_body}

        # Run handler
        event = _make_s3_event(bucket, key)
        result = handler.handler(event, None)

        assert result["statusCode"] == 200

        # Verify S3 get_object was called to download the raw image
        mock_s3.get_object.assert_called_once_with(Bucket=bucket, Key=key)

        # Verify S3 put_object was called to upload cleaned image
        expected_dest_key = f"public/users/{identity_id}/sketches/{session_id}.png"
        put_call = mock_s3.put_object.call_args
        assert put_call.kwargs["Bucket"] == "test-user-uploads-bucket"
        assert put_call.kwargs["Key"] == expected_dest_key
        assert put_call.kwargs["ContentType"] == "image/png"
        # Verify the uploaded body is valid PNG bytes
        uploaded_bytes = put_call.kwargs["Body"]
        assert isinstance(uploaded_bytes, bytes)
        assert len(uploaded_bytes) > 0
        # Decode and verify it's a valid image
        uploaded_img = Image.open(io.BytesIO(uploaded_bytes))
        assert uploaded_img.mode == "L"  # grayscale

        # Verify raw capture was deleted
        mock_s3.delete_object.assert_called_once_with(Bucket=bucket, Key=key)

        # Verify DynamoDB was updated to COMPLETED with s3Key
        update_calls = mock_table.update_item.call_args_list
        assert len(update_calls) == 1
        update_kwargs = update_calls[0].kwargs
        assert update_kwargs["Key"] == {"sessionId": session_id}
        assert ":status" in update_kwargs["ExpressionAttributeValues"]
        assert update_kwargs["ExpressionAttributeValues"][":status"] == "COMPLETED"
        assert ":s3Key" in update_kwargs["ExpressionAttributeValues"]
        assert update_kwargs["ExpressionAttributeValues"][":s3Key"] == expected_dest_key

        # Verify AppSync was called with captureCompleted mutation
        mock_appsync.assert_called_once()
        appsync_call_args = mock_appsync.call_args
        mutation = appsync_call_args[0][0]
        variables = appsync_call_args[0][1]
        assert "captureCompleted" in mutation
        assert variables["sessionId"] == session_id
        assert variables["s3Key"] == expected_dest_key


class TestSkipNonRawCaptures:
    """Test that keys outside raw-captures/ are skipped."""

    @patch.object(handler, "call_appsync")
    @patch.object(handler, "dynamodb")
    @patch.object(handler, "s3_client")
    def test_skips_non_raw_captures_key(self, mock_s3, mock_dynamo, mock_appsync):
        """Keys that don't start with raw-captures/ are silently skipped."""
        event = _make_s3_event("some-bucket", "other-prefix/image.png")
        result = handler.handler(event, None)

        assert result["statusCode"] == 200

        # Nothing should have been called
        mock_s3.get_object.assert_not_called()
        mock_s3.put_object.assert_not_called()
        mock_s3.delete_object.assert_not_called()
        mock_dynamo.Table.assert_not_called()
        mock_appsync.assert_not_called()


class TestFailureHandling:
    """Test that failures update session status to FAILED."""

    @patch.object(handler, "call_appsync")
    @patch.object(handler, "dynamodb")
    @patch.object(handler, "s3_client")
    def test_updates_status_to_failed_on_error(self, mock_s3, mock_dynamo, mock_appsync):
        """On processing failure, session status is set to FAILED."""
        session_id = "fail-session"
        bucket = "test-raw-captures-bucket"
        key = f"raw-captures/{session_id}.png"

        # Mock DynamoDB to raise an error on get_item (session not found)
        mock_table = MagicMock()
        mock_dynamo.Table.return_value = mock_table
        mock_table.get_item.return_value = {"Item": None}

        # Expect _process_capture to raise (no Item), and handler to re-raise
        event = _make_s3_event(bucket, key)

        with pytest.raises(Exception):
            handler.handler(event, None)

        # Verify session was marked FAILED
        update_calls = mock_table.update_item.call_args_list
        assert len(update_calls) == 1
        update_kwargs = update_calls[0].kwargs
        assert update_kwargs["ExpressionAttributeValues"][":status"] == "FAILED"
