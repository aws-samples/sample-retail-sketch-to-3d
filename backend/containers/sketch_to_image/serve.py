"""Flask server for SageMaker Async Inference (FLUX.2 Klein 4B)."""
import os
import sys
import json
import logging
import traceback
from flask import Flask, request, jsonify

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    stream=sys.stdout
)
logger = logging.getLogger(__name__)

logger.info("SAGEMAKER ASYNC INFERENCE CONTAINER STARTING")

try:
    import torch
    logger.info(f"PyTorch: {torch.__version__}")
    logger.info(f"CUDA available: {torch.cuda.is_available()}")
    if torch.cuda.is_available():
        logger.info(f"CUDA version: {torch.version.cuda}")
        for i in range(torch.cuda.device_count()):
            props = torch.cuda.get_device_properties(i)
            logger.info(f"  GPU {i}: {props.name}, {props.total_memory / 1e9:.1f} GB")
except Exception as e:
    logger.error(f"PyTorch import failed: {e}")

try:
    import diffusers
    logger.info(f"Diffusers: {diffusers.__version__}")
except Exception as e:
    logger.error(f"Diffusers import failed: {e}")

from handler import (  # noqa: E402
    predict,
    predict_multi_display,
    predict_trellis_only,
    DEFAULT_WIDTH,
    DEFAULT_HEIGHT,
    DEFAULT_STEPS,
    DEFAULT_GUIDANCE_SCALE,
    DEFAULT_SKETCH_STRENGTH,
)
from gpu_pool import GPUPool  # noqa: E402

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 64 * 1024 * 1024
gpu_pool = GPUPool()


@app.route("/ping", methods=["GET"])
def ping():
    """Health check; lazily initializes the GPU pool on first call."""
    try:
        enable_compile = os.environ.get("ENABLE_TORCH_COMPILE", "true").lower() == "true"
        gpu_pool.initialize(enable_compile=enable_compile)
    except Exception as e:
        logger.error(f"GPU Pool initialization failed: {e}")
        logger.error(traceback.format_exc())
        return jsonify({"status": "unhealthy", "error": str(e)}), 503

    pool_ready = gpu_pool.total_workers > 0

    return jsonify({
        "status": "healthy" if pool_ready else "unhealthy",
        "model_loaded": pool_ready,
        "model": "FLUX.2-klein-4B-distilled",
        "mode": "async",
        "gpu_pool": {
            "total_workers": gpu_pool.total_workers,
            "available_workers": gpu_pool.available_workers,
        },
    }), 200 if pool_ready else 503


@app.route("/invocations", methods=["POST"])
def invoke():
    """Async inference endpoint; SageMaker handles S3 I/O around it."""
    logger.info("Invocation request received")

    try:
        content_type = request.content_type or "application/json"
        logger.info(f"Content-Type: {content_type}")

        if "application/json" in content_type:
            data = request.get_json(force=True)
        else:
            data = json.loads(request.data.decode("utf-8"))

        logger.info(f"Request keys: {list(data.keys())}")

        mode = data.get("mode", "standard")

        if "sketch" not in data and mode != "trellis_only":
            error_msg = "Missing 'sketch' field (base64 encoded image)"
            logger.error(error_msg)
            return jsonify({"error": error_msg}), 400

        logger.info(f"Mode: {mode}")
        logger.info("Parameters:")
        logger.info(f"  - color: {data.get('color', 'neutral')}")
        logger.info(f"  - material: {data.get('material', 'fabric')}")
        logger.info(f"  - garment_type: {data.get('garment_type', 'garment')}")
        logger.info(f"  - guidance_scale: {data.get('guidance_scale', DEFAULT_GUIDANCE_SCALE)}")
        logger.info(f"  - sketch_strength: {data.get('sketch_strength', DEFAULT_SKETCH_STRENGTH)}")

        logger.info("Starting inference...")
        if mode == "multi_display":
            result = predict_multi_display(
                gpu_pool,
                sketch_base64=data["sketch"],
                variants=data.get("variants", []),
                garment_type=data.get("garment_type", "garment"),
                seed=data.get("seed"),
                request_id=data.get("request_id"),
            )
        else:
            with gpu_pool.worker() as w:
                if mode == "trellis_only":
                    result = predict_trellis_only(
                        w,
                        display_image_uri=data.get("display_image_uri", ""),
                        color=data.get("color", "neutral"),
                        material=data.get("material", "fabric"),
                        garment_type=data.get("garment_type", "garment"),
                        request_id=data.get("request_id"),
                        generate_video=data.get("generate_video", False),
                        seed=data.get("seed"),
                    )
                else:
                    result = predict(
                        w,
                        sketch_base64=data["sketch"],
                        prompt=data.get("prompt"),
                        color=data.get("color", "neutral"),
                        material=data.get("material", "fabric"),
                        garment_type=data.get("garment_type", "garment"),
                        guidance_scale=data.get("guidance_scale", DEFAULT_GUIDANCE_SCALE),
                        num_steps=data.get("num_steps", DEFAULT_STEPS),
                        width=data.get("width", DEFAULT_WIDTH),
                        height=data.get("height", DEFAULT_HEIGHT),
                        seed=data.get("seed"),
                        request_id=data.get("request_id"),
                        sketch_strength=data.get("sketch_strength", DEFAULT_SKETCH_STRENGTH),
                        generate_video=data.get("generate_video", False),
                    )

        logger.info("Inference complete, returning result")
        return jsonify(result), 200

    except ValueError as e:
        logger.error(f"Validation error: {str(e)}")
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        logger.error(f"Invocation failed: {str(e)}")
        logger.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 500


@app.route("/debug", methods=["GET"])
def debug():
    """GPU/pool status. Gated by ENABLE_DEBUG=true."""
    if os.environ.get('ENABLE_DEBUG', 'false') != 'true':
        return jsonify({"status": "not found"}), 404

    import torch

    gpu_info = []
    if torch.cuda.is_available():
        for i in range(torch.cuda.device_count()):
            props = torch.cuda.get_device_properties(i)
            gpu_info.append({
                "index": i,
                "name": props.name,
                "total_memory_gb": round(props.total_memory / 1e9, 1),
                "allocated_gb": round(torch.cuda.memory_allocated(i) / 1e9, 2),
                "reserved_gb": round(torch.cuda.memory_reserved(i) / 1e9, 2),
            })

    return jsonify({
        "torch_version": torch.__version__,
        "cuda_available": torch.cuda.is_available(),
        "cuda_version": torch.version.cuda if torch.cuda.is_available() else None,
        "gpu_count": torch.cuda.device_count() if torch.cuda.is_available() else 0,
        "gpus": gpu_info,
        "model_loaded": gpu_pool.total_workers > 0,
        "model": "FLUX.2-klein-4B-distilled",
        "pipeline": "TRELLIS-First (Ghost Mannequin)",
        "mode": "async",
        "gpu_pool": gpu_pool.get_status(),
        "defaults": {
            "width": DEFAULT_WIDTH,
            "height": DEFAULT_HEIGHT,
            "steps": DEFAULT_STEPS,
            "guidance_scale": DEFAULT_GUIDANCE_SCALE,
        }
    }), 200


if __name__ == "__main__":
    port = int(os.environ.get("SAGEMAKER_BIND_TO_PORT", 8080))
    logger.info(f"Starting Flask server on port {port}")
    app.run(host="0.0.0.0", port=port, debug=False)
