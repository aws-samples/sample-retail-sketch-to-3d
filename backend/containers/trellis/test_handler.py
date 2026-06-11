"""Unit tests for TRELLIS container handler.py and serve.py (non-GPU functions)."""
import io
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

# Env vars handler.py reads at import time.
os.environ.setdefault("OUTPUT_BUCKET", "test-output-bucket")
os.environ.setdefault("CDK_BUCKET", "test-cdk-bucket")

# Mock GPU / native modules before importing handler.py: it imports torch
# and triggers _patch_cached_tensors() (which imports o_voxel) at module load.
_mock_torch = MagicMock()
_mock_torch.no_grad = lambda: (lambda fn: fn)
_mock_torch.cuda = MagicMock()
sys.modules.setdefault("torch", _mock_torch)
sys.modules.setdefault("torch.cuda", _mock_torch.cuda)
sys.modules.setdefault("o_voxel", MagicMock())
sys.modules.setdefault("o_voxel.convert", MagicMock())
sys.modules.setdefault("o_voxel.convert.flexible_dual_grid", MagicMock())
sys.modules.setdefault("o_voxel.postprocess", MagicMock())
sys.modules.setdefault("trellis2", MagicMock())
sys.modules.setdefault("trellis2.utils", MagicMock())
sys.modules.setdefault("trellis2.utils.render_utils", MagicMock())
sys.modules.setdefault("trellis2.renderers", MagicMock())

from handler import (  # noqa: E402
    cleanup_local_files,
    get_job_params,
    upload_to_s3,
)

# gpu_pool requires CUDA, so mock it before serve imports it.
sys.modules.setdefault("gpu_pool", MagicMock())
from serve import parse_s3_uri  # noqa: E402


# ===================================================================
# Tests for parse_s3_uri (serve.py)
# ===================================================================
class TestParseS3Uri(unittest.TestCase):
    """Tests for serve.parse_s3_uri."""

    def test_valid_uri(self):
        bucket, key = parse_s3_uri("s3://my-bucket/path/to/object.png")
        self.assertEqual(bucket, "my-bucket")
        self.assertEqual(key, "path/to/object.png")

    def test_valid_uri_single_key(self):
        bucket, key = parse_s3_uri("s3://bucket/key.txt")
        self.assertEqual(bucket, "bucket")
        self.assertEqual(key, "key.txt")

    def test_valid_uri_nested_path(self):
        bucket, key = parse_s3_uri("s3://b/a/b/c/d/e.json")
        self.assertEqual(bucket, "b")
        self.assertEqual(key, "a/b/c/d/e.json")

    def test_bucket_only_no_key(self):
        bucket, key = parse_s3_uri("s3://my-bucket")
        self.assertEqual(bucket, "my-bucket")
        self.assertEqual(key, "")

    def test_bucket_with_trailing_slash(self):
        bucket, key = parse_s3_uri("s3://my-bucket/")
        self.assertEqual(bucket, "my-bucket")
        self.assertEqual(key, "")

    def test_invalid_uri_no_prefix(self):
        bucket, key = parse_s3_uri("https://example.com/file")
        self.assertIsNone(bucket)
        self.assertIsNone(key)

    def test_empty_string(self):
        bucket, key = parse_s3_uri("")
        self.assertIsNone(bucket)
        self.assertIsNone(key)

    def test_none_input(self):
        bucket, key = parse_s3_uri(None)
        self.assertIsNone(bucket)
        self.assertIsNone(key)

    def test_plain_path(self):
        bucket, key = parse_s3_uri("/some/local/path")
        self.assertIsNone(bucket)
        self.assertIsNone(key)


# ===================================================================
# Tests for get_job_params (handler.py)
# ===================================================================
class TestGetJobParams(unittest.TestCase):
    """Tests for handler.get_job_params."""

    @patch("handler.s3_client")
    @patch("handler.CDK_BUCKET", "test-cdk-bucket")
    def test_valid_params(self, mock_s3):
        metadata = {"params": {"generateVideo": True, "quality": "high"}}
        body = io.BytesIO(json.dumps(metadata).encode("utf-8"))
        mock_s3.get_object.return_value = {"Body": body}

        result = get_job_params("abc123")

        mock_s3.get_object.assert_called_once_with(
            Bucket="test-cdk-bucket", Key="async-metadata/abc123.json"
        )
        self.assertEqual(result, {"generateVideo": True, "quality": "high"})

    @patch("handler.s3_client")
    @patch("handler.CDK_BUCKET", "test-cdk-bucket")
    def test_metadata_without_params_key(self, mock_s3):
        metadata = {"other": "data"}
        body = io.BytesIO(json.dumps(metadata).encode("utf-8"))
        mock_s3.get_object.return_value = {"Body": body}

        result = get_job_params("job1")
        self.assertEqual(result, {})

    @patch("handler.s3_client")
    @patch("handler.CDK_BUCKET", "test-cdk-bucket")
    def test_params_is_not_dict(self, mock_s3):
        metadata = {"params": "invalid-string"}
        body = io.BytesIO(json.dumps(metadata).encode("utf-8"))
        mock_s3.get_object.return_value = {"Body": body}

        result = get_job_params("job2")
        self.assertEqual(result, {})

    @patch("handler.s3_client")
    @patch("handler.CDK_BUCKET", "test-cdk-bucket")
    def test_non_dict_top_level(self, mock_s3):
        body = io.BytesIO(json.dumps([1, 2, 3]).encode("utf-8"))
        mock_s3.get_object.return_value = {"Body": body}

        result = get_job_params("job3")
        self.assertEqual(result, {})

    @patch("handler.s3_client")
    @patch("handler.CDK_BUCKET", "test-cdk-bucket")
    def test_s3_error_returns_empty(self, mock_s3):
        mock_s3.get_object.side_effect = Exception("NoSuchKey")

        result = get_job_params("missing")
        self.assertEqual(result, {})

    @patch("handler.CDK_BUCKET", "")
    def test_empty_cdk_bucket_returns_empty(self):
        result = get_job_params("anything")
        self.assertEqual(result, {})


# ===================================================================
# Tests for cleanup_local_files (handler.py)
# ===================================================================
class TestCleanupLocalFiles(unittest.TestCase):
    """Tests for handler.cleanup_local_files."""

    @staticmethod
    def _make_temp_file():
        """Create a temp file and return its path (file is closed)."""
        fd, path = tempfile.mkstemp()
        os.close(fd)
        return path

    def test_removes_existing_file(self):
        path = self._make_temp_file()
        self.assertTrue(os.path.exists(path))
        cleanup_local_files(path)
        self.assertFalse(os.path.exists(path))

    def test_nonexistent_file_no_error(self):
        cleanup_local_files("/tmp/trellis_test_nonexistent_file_xyz.txt")

    def test_none_path_no_error(self):
        cleanup_local_files(None)

    def test_empty_string_no_error(self):
        cleanup_local_files("")

    def test_multiple_files_mixed(self):
        path1 = self._make_temp_file()
        path2 = self._make_temp_file()

        nonexistent = "/tmp/trellis_test_does_not_exist_abc.txt"
        cleanup_local_files(path1, nonexistent, path2)

        self.assertFalse(os.path.exists(path1))
        self.assertFalse(os.path.exists(path2))

    def test_multiple_existing_files(self):
        paths = [self._make_temp_file() for _ in range(3)]

        cleanup_local_files(*paths)
        for p in paths:
            self.assertFalse(os.path.exists(p))


# ===================================================================
# Tests for upload_to_s3 (handler.py)
# ===================================================================
class TestUploadToS3(unittest.TestCase):
    """Tests for handler.upload_to_s3."""

    @patch("handler.s3_client")
    def test_upload_with_content_type(self, mock_s3):
        upload_to_s3("/tmp/file.glb", "my-bucket", "models/file.glb", content_type="model/gltf-binary")

        mock_s3.upload_file.assert_called_once_with(
            "/tmp/file.glb",
            "my-bucket",
            "models/file.glb",
            ExtraArgs={"ContentType": "model/gltf-binary"},
        )

    @patch("handler.s3_client")
    def test_upload_without_content_type(self, mock_s3):
        upload_to_s3("/tmp/file.bin", "bucket", "key/file.bin")

        mock_s3.upload_file.assert_called_once_with(
            "/tmp/file.bin",
            "bucket",
            "key/file.bin",
            ExtraArgs=None,
        )

    @patch("handler.s3_client")
    def test_upload_with_none_content_type(self, mock_s3):
        upload_to_s3("/tmp/x.json", "b", "k.json", content_type=None)

        mock_s3.upload_file.assert_called_once_with(
            "/tmp/x.json",
            "b",
            "k.json",
            ExtraArgs=None,
        )

    @patch("handler.s3_client")
    def test_upload_with_video_content_type(self, mock_s3):
        upload_to_s3("/tmp/vid.mp4", "bucket", "videos/vid.mp4", content_type="video/mp4")

        mock_s3.upload_file.assert_called_once_with(
            "/tmp/vid.mp4",
            "bucket",
            "videos/vid.mp4",
            ExtraArgs={"ContentType": "video/mp4"},
        )


if __name__ == "__main__":
    unittest.main()
