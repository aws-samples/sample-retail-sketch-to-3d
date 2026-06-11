# TRELLIS.2-4B SageMaker inference container.
#
# NGC PyTorch 25.04 ships PyTorch 2.7 (first release with sm_120 support),
# CUDA 12.9, and Blackwell-optimized Transformer Engine / CUTLASS / NCCL.
# Required for RTX PRO 6000 Blackwell (CC 12.0) on g7e — older CUDA 12.4
# bases top out at sm_90 ("no kernel image is available").
FROM nvcr.io/nvidia/pytorch:25.04-py3

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ENV PYTHONUNBUFFERED=1
ENV DEBIAN_FRONTEND=noninteractive
ENV HF_HOME=/opt/ml/hf_cache
ENV TRANSFORMERS_CACHE=/opt/ml/hf_cache
ENV HF_HUB_CACHE=/opt/ml/hf_cache
ENV PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

# NGC base bundles build tools; we only need runtime libs (opencv, ffmpeg,
# eigen for FlexGEMM) plus git for source clones. apt mirror retries are
# kept because CodeBuild network blips would otherwise fail the build.
# Use the base image's native apt sources (do NOT pin to a specific Ubuntu
# release — rewriting sources.list to 'jammy' on a newer base breaks ffmpeg's
# libavcodec dependency resolution).
RUN for attempt in 1 2 3; do \
        apt-get update && break || { echo "apt update attempt $attempt failed"; sleep 10; }; \
    done; \
    for attempt in 1 2 3; do \
        apt-get install -y --no-install-recommends \
            libgl1-mesa-glx \
            libglib2.0-0 \
            ffmpeg \
            libeigen3-dev \
            git \
            wget \
            cmake \
        && break || { echo "apt install attempt $attempt failed"; sleep 15; }; \
    done; \
    rm -rf /var/lib/apt/lists/*

WORKDIR /opt/ml/code

# PyTorch, torchvision and flash-attn ship with the NGC base (built for Blackwell).
RUN pip install --no-cache-dir --upgrade pip packaging setuptools

RUN pip install --no-cache-dir \
    "imageio[ffmpeg]" \
    "huggingface-hub>=0.27.1" \
    flask==3.1.0 \
    gunicorn==23.0.0 \
    Pillow==11.1.0 \
    opencv-python-headless==4.10.0.84 \
    boto3==1.35.99 \
    easydict scipy ninja trimesh plyfile "transformers>=4.56,<5" tqdm zstandard kornia timm \
    "git+https://github.com/EasternJournalist/utils3d.git@9a4eb15e4021b67b12c460c7057d642626897ec8"

# CUDA arch targets for source builds:
#   8.0 A100, 8.6 A10G, 8.9 L4/L40S, 9.0 H100/H200, 12.0 RTX PRO 6000 Blackwell
ENV TORCH_CUDA_ARCH_LIST="8.0;8.6;8.9;9.0;12.0"
# Matches CodeBuild BUILD_GENERAL1_2XLARGE (8 vCPU).
ENV MAX_JOBS=8

# TRELLIS.2 repo (not on PyPI) and its CUDA extensions.
# Commits are pinned so the build is reproducible. These repos are otherwise
# cloned at a moving branch/HEAD, and a future upstream commit (or a deleted
# fork) would silently break a fresh build. Bump these SHAs deliberately.
RUN git clone --recursive https://github.com/microsoft/TRELLIS.2.git /opt/trellis2 && \
    git -C /opt/trellis2 checkout 5565d240c4a494caaf9ece7a554542b76ffa36d3 && \
    git -C /opt/trellis2 submodule update --init --recursive

# --no-build-isolation skips pyproject.toml metadata, so we patch setup.py
# to inject name/version (otherwise nvdiffrast installs as UNKNOWN-0.0.0).
RUN mkdir -p /tmp/extensions && \
    git clone -b v0.4.0 https://github.com/NVlabs/nvdiffrast.git /tmp/extensions/nvdiffrast && \
    sed -i "s/setup(/setup(name='nvdiffrast', version='0.4.0', packages=['nvdiffrast', 'nvdiffrast.torch'],/" /tmp/extensions/nvdiffrast/setup.py && \
    pip install --no-cache-dir --no-build-isolation /tmp/extensions/nvdiffrast && \
    rm -rf /tmp/extensions/nvdiffrast

# nvdiffrec renderutils (JeffreyXiang's fork is the one TRELLIS.2 depends on).
RUN mkdir -p /tmp/extensions && \
    git clone -b renderutils https://github.com/JeffreyXiang/nvdiffrec.git /tmp/extensions/nvdiffrec && \
    git -C /tmp/extensions/nvdiffrec checkout b296927cc7fd01c2ac1087c8065c4d7248f72da4 && \
    pip install --no-cache-dir --no-build-isolation /tmp/extensions/nvdiffrec && \
    rm -rf /tmp/extensions/nvdiffrec

# CuMesh: mesh simplification CUDA extension.
RUN mkdir -p /tmp/extensions && \
    git clone --recursive https://github.com/JeffreyXiang/CuMesh.git /tmp/extensions/CuMesh && \
    git -C /tmp/extensions/CuMesh checkout 12289e1062f0603f2f0d0771b02e1395d247f26f && \
    git -C /tmp/extensions/CuMesh submodule update --init --recursive && \
    pip install --no-cache-dir --no-build-isolation /tmp/extensions/CuMesh && \
    rm -rf /tmp/extensions/CuMesh

# FlexGEMM: CUDA GEMM extension.
RUN mkdir -p /tmp/extensions && \
    git clone --recursive https://github.com/JeffreyXiang/FlexGEMM.git /tmp/extensions/FlexGEMM && \
    git -C /tmp/extensions/FlexGEMM checkout 6dd94a859c26ee8246888502eada3dd8ad85532e && \
    git -C /tmp/extensions/FlexGEMM submodule update --init --recursive && \
    pip install --no-cache-dir --no-build-isolation /tmp/extensions/FlexGEMM && \
    rm -rf /tmp/extensions/FlexGEMM

# o_voxel: CUDA extension shipped inside the TRELLIS.2 repo.
RUN pip install --no-cache-dir --no-build-isolation /opt/trellis2/o-voxel

ENV PYTHONPATH="/opt/trellis2:${PYTHONPATH}"

# nvdiffrast can import without a GPU; o_voxel/flexgemm need a driver at
# import time, so verify those via pip show only.
RUN python -c "import nvdiffrast; print(f'nvdiffrast {nvdiffrast.__version__} OK')" && \
    pip show o-voxel cumesh flex-gemm nvdiffrast nvdiffrec-render | grep -E "^(Name|Version):"

# etag_timeout + HF_HUB_DOWNLOAD_TIMEOUT bound each HTTP call so a stuck TCP
# connection fails fast instead of silently eating a 5h CodeBuild window.
# Weights are split across layers so a single fetch failure doesn't invalidate both.
ENV HF_HUB_DOWNLOAD_TIMEOUT=60

# Layer A — TRELLIS repos (large, fast on the HF CDN).
RUN --mount=type=secret,id=hf_token python <<'PYEOF'
import os, sys, time
token_file = '/run/secrets/hf_token'
token = open(token_file).read().strip() if os.path.exists(token_file) else ''
if token:
    from huggingface_hub import login
    login(token=token)
from huggingface_hub import snapshot_download

REPOS = [
    ("microsoft/TRELLIS.2-4B", {}),
    ("microsoft/TRELLIS-image-large", {}),
]
for repo_id, kwargs in REPOS:
    t0 = time.monotonic()
    print(f"[fetch] start {repo_id}", flush=True)
    for attempt in range(3):
        try:
            path = snapshot_download(repo_id, max_workers=8, etag_timeout=30, **kwargs)
            dt = time.monotonic() - t0
            print(f"[fetch] done  {repo_id} in {dt:.1f}s -> {path}", flush=True)
            break
        except Exception as exc:
            print(f"[fetch] attempt {attempt+1} failed for {repo_id}: {exc}", flush=True)
            if attempt == 2:
                raise
            time.sleep(10)
PYEOF

# DINOv3 (gated) and RMBG-2.0 are intentionally NOT baked in: previous build
# attempts hung on the DINOv3 fetch at the TCP layer and burned the 5-hour
# CodeBuild window. They are ~1-2 GB each and get pulled by transformers/briaai
# at model-load time, costing +3-5 min on cold-start. HF_TOKEN at runtime
# unlocks the gated DINOv3 download.
ENV HF_HUB_ENABLE_HF_TRANSFER=0

COPY handler.py .
COPY serve.py .
COPY gpu_pool.py .
COPY entrypoint.sh .

# HF cache + processing dir live under /opt/ml (not /tmp, which SageMaker
# remounts at runtime and strips the build-time chmod). Both must be
# world-writable for the non-root appuser: HF pulls DINOv3/RMBG into hf_cache,
# and the handler writes GLB/MP4/metadata into trellis_processing.
RUN mkdir -p /opt/ml/hf_cache /opt/ml/trellis_processing && \
    chmod -R 777 /opt/ml/hf_cache /opt/ml/trellis_processing

# Idempotent: the NGC base may already define UID 1000, so reuse the existing
# user rather than failing on a UID clash.
RUN if ! id -u appuser >/dev/null 2>&1; then useradd -m -s /bin/bash appuser || true; fi

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD curl -f http://localhost:8080/ping || exit 1

USER appuser

# Multi-process gunicorn with per-worker CUDA_VISIBLE_DEVICES (see entrypoint.sh).
ENTRYPOINT ["/bin/bash", "/opt/ml/code/entrypoint.sh"]
