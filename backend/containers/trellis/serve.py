"""Flask server for SageMaker Async Inference — TRELLIS.2-4B multi-GPU."""
import os
import sys
import json
import logging
import traceback

import boto3
from flask import Flask, request, jsonify

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)

logger.info("TRELLIS.2-4B container starting")

try:
    import torch

    logger.info("PyTorch: %s", torch.__version__)
    logger.info("CUDA available: %s", torch.cuda.is_available())
    if torch.cuda.is_available():
        logger.info("CUDA version: %s", torch.version.cuda)
        for i in range(torch.cuda.device_count()):
            props = torch.cuda.get_device_properties(i)
            logger.info("  GPU %d: %s, %.1f GB", i, props.name, props.total_memory / 1e9)
except Exception as e:
    logger.error("PyTorch import failed: %s", e)

from handler import download_image_from_s3, process_image, get_job_params  # noqa: E402
from gpu_pool import GPUPool  # noqa: E402

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024

gpu_pool = GPUPool()

s3_client = boto3.client("s3")


def parse_s3_uri(s3_uri: str):
    if not s3_uri or not s3_uri.startswith("s3://"):
        return None, None
    path = s3_uri.replace("s3://", "")
    parts = path.split("/", 1)
    if len(parts) == 2:
        return parts[0], parts[1]
    return parts[0], ""


@app.route("/ping", methods=["GET"])
def ping():
    """Health check; lazily initializes the GPU pool on first call."""
    try:
        gpu_pool.initialize()
    except Exception as e:
        logger.error("GPU Pool initialization failed: %s", e)
        logger.error(traceback.format_exc())
        return jsonify({"status": "unhealthy", "error": str(e)}), 503

    pool_ready = gpu_pool.total_workers > 0

    return jsonify({
        "status": "healthy" if pool_ready else "unhealthy",
        "model_loaded": pool_ready,
        "model": "TRELLIS.2-4B",
        "mode": "async",
        "gpu_pool": {
            "total_workers": gpu_pool.total_workers,
            "available_workers": gpu_pool.available_workers,
        },
    }), 200 if pool_ready else 503


@app.route("/invocations", methods=["POST"])
def invoke():
    """Async inference. Accepts image_s3_uri (or bucket+key), job_id, generate_video."""
    logger.info("TRELLIS.2 invocation received")

    try:
        gpu_pool.initialize()

        content_type = request.content_type or "application/json"
        if "application/json" in content_type:
            data = request.get_json(force=True)
        else:
            data = json.loads(request.data.decode("utf-8"))

        logger.info("Request keys: %s", list(data.keys()))

        image_s3_uri = data.get("image_s3_uri")
        if image_s3_uri:
            bucket, key = parse_s3_uri(image_s3_uri)
        else:
            bucket = data.get("image_s3_bucket")
            key = data.get("image_s3_key")

        if not bucket or not key:
            return jsonify({"error": "Missing image location. Provide image_s3_uri or image_s3_bucket + image_s3_key"}), 400

        job_id = data.get("job_id")
        if not job_id:
            stem = key.split("/")[-1]
            stem = stem.replace("_display.png", "").replace(".png", "").replace(".jpg", "").replace(".jpeg", "")
            job_id = stem

        generate_video = data.get("generate_video", False)

        if not generate_video:
            params = get_job_params(job_id)
            generate_video = params.get("generateVideo", False)

        logger.info("Job ID: %s", job_id)
        logger.info("Image: s3://%s/%s", bucket, key)
        logger.info("Generate video: %s", generate_video)

        image = download_image_from_s3(bucket, key)

        with gpu_pool.worker() as w:
            result = process_image(w, image, job_id, generate_video=generate_video)

        logger.info("Invocation complete for job %s", job_id)
        return jsonify(result), 200

    except Exception as e:
        logger.error("Invocation failed: %s", str(e))
        logger.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    port = int(os.environ.get("SAGEMAKER_BIND_TO_PORT", 8080))
    logger.info("Starting Flask server on port %d", port)
    app.run(host="0.0.0.0", port=port, debug=False)
