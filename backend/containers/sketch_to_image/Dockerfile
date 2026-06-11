# FLUX.2 Klein 4B Distilled - SageMaker inference container.
#
# NGC PyTorch 25.04 ships PyTorch 2.7 + CUDA 12.9 with Blackwell-optimized
# CUTLASS / Transformer Engine / flash-attn pre-baked. Required for sm_120
# (RTX PRO 6000 Blackwell on g7e); older CUDA 12.1 builds top out at sm_90.
FROM nvcr.io/nvidia/pytorch:25.04-py3

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ENV PYTHONUNBUFFERED=1
ENV DEBIAN_FRONTEND=noninteractive
ENV HF_HOME=/opt/ml/hf_cache
ENV TRANSFORMERS_CACHE=/opt/ml/hf_cache
ENV HF_HUB_CACHE=/opt/ml/hf_cache
ENV ENABLE_TORCH_COMPILE=false
# Bound HF HTTP calls so a TCP stall fails fast instead of hanging the build.
ENV HF_HUB_DOWNLOAD_TIMEOUT=60

# NGC base bundles python/build tools; only runtime libs (opencv, mesa) are needed.
# Use the base image's native apt sources (do NOT rewrite sources.list to a
# pinned Ubuntu release — the NGC base's Ubuntu version must match its repos,
# otherwise dependency resolution breaks).
RUN for attempt in 1 2 3; do \
        apt-get update && break || { echo "apt update attempt $attempt failed"; sleep 10; }; \
    done; \
    for attempt in 1 2 3; do \
        apt-get install -y --no-install-recommends \
            libgl1-mesa-glx \
            libglib2.0-0 \
            git \
        && break || { echo "apt install attempt $attempt failed"; sleep 15; }; \
    done; \
    rm -rf /var/lib/apt/lists/*

WORKDIR /opt/ml/code

# PyTorch / torchvision come pre-installed from NGC base (built for sm_120).
RUN pip install --no-cache-dir --upgrade pip packaging setuptools

# diffusers from git: Flux2KleinPipeline not yet on PyPI.
# Pins kept minimal — NGC base constrains protobuf==4.24.4, safetensors==0.5.3,
# so re-pinning ML deps causes resolver conflicts. Only app-level libs are pinned;
# heavy ML deps follow NGC's tested matrix (transformers floor 4.51+ for Flux2).
RUN pip install --no-cache-dir \
    git+https://github.com/huggingface/diffusers.git@ec6b2bcccb650ca94a0a1d98fb9e96941d5d188f \
    "transformers>=4.51.0" \
    accelerate \
    safetensors \
    huggingface-hub \
    sentencepiece==0.2.0 \
    flask==3.1.0 \
    gunicorn==23.0.0 \
    Pillow==11.1.0 \
    opencv-python-headless==4.10.0.84 \
    boto3==1.35.99

# Pre-download FLUX.2 Klein 4B weights. 30s etag timeout + 3 retries so
# a TCP stall fails fast rather than hanging the CodeBuild.
RUN --mount=type=secret,id=hf_token python <<'PYEOF'
import os, time
token_file = '/run/secrets/hf_token'
token = open(token_file).read().strip() if os.path.exists(token_file) else ''
if token:
    from huggingface_hub import login
    login(token=token)
from huggingface_hub import snapshot_download

repo_id = 'black-forest-labs/FLUX.2-klein-4B'
for attempt in range(3):
    try:
        t0 = time.monotonic()
        path = snapshot_download(repo_id, max_workers=8, etag_timeout=30)
        print(f"[fetch] done {repo_id} in {time.monotonic()-t0:.1f}s -> {path}", flush=True)
        break
    except Exception as exc:
        print(f"[fetch] attempt {attempt+1} failed: {exc}", flush=True)
        if attempt == 2:
            raise
        time.sleep(10)
PYEOF

COPY handler.py .
COPY serve.py .
COPY gpu_pool.py .

# Make the HF cache (populated as root during build) world-writable so the
# non-root runtime user can read the baked weights AND write lock/metadata
# files. The model env (create_endpoint.py) points HF_HOME at this same path.
RUN mkdir -p /opt/ml/hf_cache && chmod -R 777 /opt/ml/hf_cache && chmod -R 777 /tmp

# Create a non-root user. The NGC base may already define UID 1000, so this is
# idempotent — reuse the existing user rather than failing on a UID clash.
RUN if ! id -u appuser >/dev/null 2>&1; then useradd -m -s /bin/bash appuser || true; fi

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD curl -f http://localhost:8080/ping || exit 1

USER appuser

ENTRYPOINT ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "1", "--threads", "8", "--timeout", "3600", "serve:app"]
