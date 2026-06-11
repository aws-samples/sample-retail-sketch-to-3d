#!/bin/bash
set -e

# Multi-process gunicorn with per-process GPU isolation.
# Each worker sees only its assigned GPU via CUDA_VISIBLE_DEVICES.

PORT="${SAGEMAKER_BIND_TO_PORT:-8080}"
WORKERS="${TRELLIS_WORKERS:-4}"

echo "Starting TRELLIS multi-process server:"
echo "  - Workers: $WORKERS"
echo "  - Port: $PORT"
echo "  - GPUs: $(nvidia-smi --query-gpu=index,name --format=csv,noheader | wc -l)"

GPU_COUNT=$(nvidia-smi --query-gpu=index --format=csv,noheader | wc -l)

if [ "$GPU_COUNT" -lt "$WORKERS" ]; then
    echo "WARNING: Only $GPU_COUNT GPUs detected, but $WORKERS workers requested."
    echo "         Reducing to $GPU_COUNT workers."
    WORKERS=$GPU_COUNT
    export TRELLIS_WORKERS=$WORKERS
fi

export CUDA_DEVICE_ORDER=PCI_BUS_ID

if ! command -v gunicorn &> /dev/null; then
    echo "ERROR: gunicorn not found in PATH"
    exit 1
fi

if [ ! -f serve.py ]; then
    echo "ERROR: serve.py not found in current directory"
    exit 1
fi

# gunicorn lacks native per-worker env vars. The post_fork hook below uses
# worker.age (stable 0-indexed worker ID) to pin each forked worker to one
# physical GPU via CUDA_VISIBLE_DEVICES, giving true per-process isolation.

cat > /opt/ml/hf_cache/gunicorn_config.py <<'GCONF'
import os

def post_fork(server, worker):
    # worker.age is a stable 0-indexed worker ID that survives restarts.
    worker_index = worker.age
    num_gpus = int(os.environ.get("TRELLIS_WORKERS", "4"))
    gpu_id = worker_index % num_gpus

    os.environ["CUDA_VISIBLE_DEVICES"] = str(gpu_id)
    os.environ["CUDA_DEVICE_ORDER"] = "PCI_BUS_ID"

    print(
        f"[Worker {worker.pid}] Assigned GPU {gpu_id} "
        f"(worker.age={worker_index}, total_workers={num_gpus})",
        flush=True
    )

bind = f"0.0.0.0:{os.environ.get('SAGEMAKER_BIND_TO_PORT', '8080')}"
workers = int(os.environ.get("TRELLIS_WORKERS", "4"))
threads = 1
# 30-min default keeps Blackwell kernel JIT + runtime HF downloads from
# being SIGKILL'd on first boot; steady-state inference stays well below.
timeout = int(os.environ.get("TRELLIS_GUNICORN_TIMEOUT", "1800"))
worker_class = "sync"

# max_requests intentionally unset: SageMaker pings /ping every 5s which
# counts against the limit, recycling workers mid-inference (TRELLIS jobs
# take 2-3 min) and killing live requests.
graceful_timeout = int(os.environ.get("TRELLIS_GUNICORN_TIMEOUT", "1800"))

accesslog = "-"
errorlog = "-"
loglevel = "info"
GCONF

exec gunicorn --config /opt/ml/hf_cache/gunicorn_config.py serve:app
