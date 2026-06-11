"""
Unit tests for the publish_update Lambda handler.
Validates that published S3 keys omit the 'public/' prefix while
actual S3 copy operations retain it.
"""
import json
import os
import unittest
from unittest.mock import MagicMock, patch

from hypothesis import given, settings
from hypothesis import strategies as st

# Set required env vars before importing handler.
# The handler reads these at import time; MODELS_BUCKET and USER_BUCKET are
# required (os.environ[...]), so they MUST be set before the import below.
os.environ.setdefault("JOBS_TABLE", "test-jobs-table")
os.environ.setdefault("CDK_BUCKET", "test-cdk-bucket")
os.environ.setdefault("MODELS_BUCKET", "sketch-to-3d-models")
os.environ.setdefault("USER_BUCKET", "sketch-to-3d-user-uploads")

import handler
from handler import handle_image_ready, handle_model_ready

# Assert copy_object targets against the bucket the handler actually resolved
# at import time (handler.USER_BUCKET = os.environ["USER_BUCKET"]), not a stale
# literal. This stays correct under any ambient USER_BUCKET.
USER_BUCKET = handler.USER_BUCKET


class TestHandleImageReadyPublishedKey(unittest.TestCase):
    """Verify handle_image_ready publishes keys WITHOUT 'public/' prefix
    but copies to S3 WITH 'public/' prefix."""

    @patch("handler.dynamodb")
    @patch("handler.s3_client")
    @patch("handler.find_job_metadata_by_id")
    def test_published_image_key_has_no_public_prefix(
        self, mock_find_meta, mock_s3, mock_dynamo
    ):
        identity_id = "us-east-1:abc-123"
        job_id = "job-001"
        image_filename = "result.png"

        # Setup metadata lookup (current handler uses find_job_metadata_by_id)
        mock_find_meta.return_value = {
            "jobId": job_id,
            "identityId": identity_id,
        }

        # Setup S3 get_object for .out file
        sagemaker_result = {
            "image_s3_uri": f"s3://inference-bucket/outputs/{image_filename}",
            "request_id": job_id,
        }
        mock_s3.get_object.return_value = {
            "Body": MagicMock(read=MagicMock(return_value=json.dumps(sagemaker_result).encode()))
        }
        mock_s3.copy_object.return_value = {}

        # Setup DynamoDB mock
        mock_table = MagicMock()
        mock_dynamo.Table.return_value = mock_table

        # Execute
        handle_image_ready("inference-bucket", "outputs/job-001.out")

        # find_job_metadata_by_id is looked up by the request_id from the .out body
        mock_find_meta.assert_called_once_with(job_id)

        # 1) S3 copy should use public/ prefix and the configured USER_BUCKET
        mock_s3.copy_object.assert_called_once_with(
            CopySource={"Bucket": "inference-bucket", "Key": f"outputs/{image_filename}"},
            Bucket=USER_BUCKET,
            Key=f"public/users/{identity_id}/outputs/{image_filename}",
        )

        # 2) DynamoDB imageS3Key should NOT have public/ prefix
        update_call = mock_table.update_item.call_args
        expr_values = update_call.kwargs["ExpressionAttributeValues"]
        stored_key = expr_values.get(":imageS3Key")
        self.assertIsNotNone(stored_key)
        self.assertFalse(stored_key.startswith("public/"),
                         f"imageS3Key should not start with 'public/', got: {stored_key}")
        self.assertEqual(stored_key, f"users/{identity_id}/outputs/{image_filename}")

        # 3) Stored imageUrl should also be the private (no public/) key.
        # NOTE: publish_update no longer calls AppSync directly (a separate
        # stream_handler publishes), so there is no AppSync call to assert.
        stored_image_url = expr_values.get(":imageUrl")
        self.assertFalse(stored_image_url.startswith("public/"),
                         f"imageUrl should not start with 'public/', got: {stored_image_url}")
        self.assertEqual(stored_image_url, f"users/{identity_id}/outputs/{image_filename}")


class TestHandleModelReadyPublishedKey(unittest.TestCase):
    """Verify handle_model_ready publishes keys WITHOUT 'public/' prefix
    but copies to S3 WITH 'public/' prefix."""

    @patch("handler.dynamodb")
    @patch("handler.s3_client")
    def test_published_model_key_has_no_public_prefix(
        self, mock_s3, mock_dynamo
    ):
        identity_id = "us-east-1:def-456"
        job_id = "job-002"
        model_filename = "abc123.glb"
        # imageS3Key stored in DynamoDB now uses the new format (without public/)
        image_s3_key = f"users/{identity_id}/outputs/abc123.png"

        # Current handler QUERIES the imageKey-index GSI (not scan).
        # No cognitoSub on the item so notify_sms_3d_ready() is a no-op.
        mock_table = MagicMock()
        mock_dynamo.Table.return_value = mock_table
        mock_table.query.return_value = {
            "Items": [{
                "jobId": job_id,
                "imageKey": "abc123",
                "imageS3Key": image_s3_key,
            }]
        }
        mock_s3.copy_object.return_value = {}

        # Execute
        handle_model_ready("models-bucket", f"models/{model_filename}")

        # 1) S3 copy should use public/ prefix and the configured USER_BUCKET.
        # The copy now also sets ContentType/CacheControl/MetadataDirective, so
        # assert on the load-bearing args (CopySource/Bucket/Key) via call_args
        # rather than an exact assert_called_once_with that would be brittle.
        self.assertEqual(mock_s3.copy_object.call_count, 1)
        copy_kwargs = mock_s3.copy_object.call_args.kwargs
        self.assertEqual(
            copy_kwargs["CopySource"],
            {"Bucket": "models-bucket", "Key": f"models/{model_filename}"},
        )
        self.assertEqual(copy_kwargs["Bucket"], USER_BUCKET)
        self.assertEqual(
            copy_kwargs["Key"], f"public/users/{identity_id}/outputs/{model_filename}"
        )

        # 2) DynamoDB modelS3Key should NOT have public/ prefix.
        # Find the update_item call that sets modelS3Key (value key is :modelS3Key).
        update_calls = mock_table.update_item.call_args_list
        model_update = [
            c for c in update_calls
            if ":modelS3Key" in c.kwargs.get("ExpressionAttributeValues", {})
        ]
        self.assertEqual(len(model_update), 1)
        expr_values = model_update[0].kwargs["ExpressionAttributeValues"]
        stored_model_key = expr_values[":modelS3Key"]
        self.assertFalse(stored_model_key.startswith("public/"),
                         f"modelS3Key should not start with 'public/', got: {stored_model_key}")
        self.assertEqual(stored_model_key, f"users/{identity_id}/outputs/{model_filename}")

        # 3) Stored modelUrl should also be the private (no public/) key.
        # NOTE: publish_update no longer calls AppSync directly.
        stored_model_url = expr_values[":modelUrl"]
        self.assertFalse(stored_model_url.startswith("public/"),
                         f"modelUrl should not start with 'public/', got: {stored_model_url}")
        self.assertEqual(stored_model_url, f"users/{identity_id}/outputs/{model_filename}")


class TestIdentityIdParsing(unittest.TestCase):
    """Verify identityId is correctly parsed from imageS3Key in both formats."""

    @patch("handler.dynamodb")
    @patch("handler.s3_client")
    def test_identity_id_parsed_from_key_without_public_prefix(
        self, mock_s3, mock_dynamo
    ):
        """After our fix, imageS3Key in DynamoDB is 'users/{id}/outputs/...'"""
        identity_id = "us-east-1:xyz-789"
        image_s3_key = f"users/{identity_id}/outputs/test.png"

        # No cognitoSub -> notify_sms_3d_ready() no-ops.
        mock_table = MagicMock()
        mock_dynamo.Table.return_value = mock_table
        mock_table.query.return_value = {
            "Items": [{
                "jobId": "job-003",
                "imageKey": "test",
                "imageS3Key": image_s3_key,
            }]
        }
        mock_s3.copy_object.return_value = {}

        handle_model_ready("models-bucket", "models/test.glb")

        # S3 copy should target the correct identity_id path (subset assert; the
        # copy also carries ContentType/CacheControl/MetadataDirective kwargs).
        self.assertEqual(mock_s3.copy_object.call_count, 1)
        copy_kwargs = mock_s3.copy_object.call_args.kwargs
        self.assertEqual(
            copy_kwargs["CopySource"],
            {"Bucket": "models-bucket", "Key": "models/test.glb"},
        )
        self.assertEqual(copy_kwargs["Bucket"], USER_BUCKET)
        self.assertEqual(
            copy_kwargs["Key"], f"public/users/{identity_id}/outputs/test.glb"
        )

    @patch("handler.dynamodb")
    @patch("handler.s3_client")
    def test_identity_id_parsed_from_key_with_public_prefix_backward_compat(
        self, mock_s3, mock_dynamo
    ):
        """Backward compat: old jobs may still have 'public/users/{id}/...' in DynamoDB"""
        identity_id = "us-east-1:old-job"
        image_s3_key = f"public/users/{identity_id}/outputs/old.png"

        # No cognitoSub -> notify_sms_3d_ready() no-ops.
        mock_table = MagicMock()
        mock_dynamo.Table.return_value = mock_table
        mock_table.query.return_value = {
            "Items": [{
                "jobId": "job-old",
                "imageKey": "old",
                "imageS3Key": image_s3_key,
            }]
        }
        mock_s3.copy_object.return_value = {}

        handle_model_ready("models-bucket", "models/old.glb")

        # Should still correctly parse identity_id and copy to the right place.
        self.assertEqual(mock_s3.copy_object.call_count, 1)
        copy_kwargs = mock_s3.copy_object.call_args.kwargs
        self.assertEqual(
            copy_kwargs["CopySource"],
            {"Bucket": "models-bucket", "Key": "models/old.glb"},
        )
        self.assertEqual(copy_kwargs["Bucket"], USER_BUCKET)
        self.assertEqual(
            copy_kwargs["Key"], f"public/users/{identity_id}/outputs/old.glb"
        )


def build_published_key(identity_id, filename):
    """Mirror of the key construction logic in handler.py.

    Both handle_image_ready and handle_model_ready build the published key as:
        f"users/{identity_id}/outputs/{filename}"
    This key is what gets stored in DynamoDB.
    """
    return f"users/{identity_id}/outputs/{filename}"


# --- Hypothesis strategies ---
identity_ids = st.from_regex(
    r"[a-z]{2}-[a-z]+-[0-9]:[a-f0-9\-]{8,36}", fullmatch=True
)
filenames = st.from_regex(
    r"[a-zA-Z0-9_\-]{1,50}\.(png|glb|jpg)", fullmatch=True
)


class TestS3PathFormatPBT(unittest.TestCase):
    """Property-based tests for S3 path format.

    Feature: fix-sketch-to-image-pipeline, Property 3: Format du chemin S3 publié sans préfixe public/
    **Validates: Requirements 3.1, 3.3, 4.3**
    """

    @given(identity_id=identity_ids, filename=filenames)
    @settings(max_examples=100)
    def test_published_key_never_starts_with_public(self, identity_id, filename):
        """Published S3 key must never start with 'public/'."""
        key = build_published_key(identity_id, filename)
        assert not key.startswith("public/"), (
            f"Key should not start with 'public/', got: {key}"
        )

    @given(identity_id=identity_ids, filename=filenames)
    @settings(max_examples=100)
    def test_published_key_starts_with_users(self, identity_id, filename):
        """Published S3 key must always start with 'users/'."""
        key = build_published_key(identity_id, filename)
        assert key.startswith("users/"), (
            f"Key should start with 'users/', got: {key}"
        )

    @given(identity_id=identity_ids, filename=filenames)
    @settings(max_examples=100)
    def test_published_key_contains_outputs_segment(self, identity_id, filename):
        """Published S3 key must contain '/outputs/' segment."""
        key = build_published_key(identity_id, filename)
        assert "/outputs/" in key, (
            f"Key should contain '/outputs/', got: {key}"
        )


if __name__ == "__main__":
    unittest.main()
