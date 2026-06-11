"""Thread-safe pool of per-GPU TRELLIS.2 pipeline workers."""
import os
import gc
import time
import queue
import logging
import threading
from contextlib import contextmanager

import torch

logger = logging.getLogger(__name__)


class TrellisWorker:
    """A TRELLIS.2 pipeline loaded on a specific GPU."""

    def __init__(self, gpu_id: int, pipeline):
        self.gpu_id = gpu_id
        self.device = f"cuda:{gpu_id}"
        self.pipeline = pipeline

    def empty_cache(self):
        gc.collect()
        with torch.cuda.device(self.device):
            torch.cuda.empty_cache()


class GPUPool:
    """Acquire/release pool of TrellisWorkers backed by a FIFO queue."""

    def __init__(self):
        self._queue: queue.Queue[TrellisWorker] = queue.Queue()
        self._workers: list[TrellisWorker] = []
        self._initialized: bool = False
        self._init_lock: threading.Lock = threading.Lock()

    def initialize(self):
        """Load a pipeline on every visible GPU. Idempotent, thread-safe.

        Multi-process mode (entrypoint.sh) gives each worker exactly one GPU
        via CUDA_VISIBLE_DEVICES, so gpu_count is normally 1 (cuda:0 from the
        worker's view). The loop also handles single-process / multi-GPU.
        """
        with self._init_lock:
            if self._initialized:
                logger.debug("GPU Pool already initialized, skipping")
                return

            logger.info("Initializing TRELLIS GPU pool")

            if not torch.cuda.is_available():
                raise RuntimeError("CUDA is not available")

            gpu_count = torch.cuda.device_count()
            if gpu_count == 0:
                raise RuntimeError("No CUDA GPUs detected")

            if gpu_count > 1:
                logger.warning(
                    f"Expected 1 GPU per worker via CUDA_VISIBLE_DEVICES, found {gpu_count}. "
                    "entrypoint.sh may not be isolating GPUs; using all visible GPUs."
                )

            logger.info("Detected %d CUDA GPU(s) visible to this worker", gpu_count)
            for i in range(gpu_count):
                props = torch.cuda.get_device_properties(i)
                logger.info("  GPU %d: %s, %.1f GB", i, props.name, props.total_memory / 1e9)

            hf_token = os.environ.get("HF_TOKEN")
            if hf_token:
                try:
                    from huggingface_hub import login
                    login(token=hf_token)
                except Exception as e:
                    logger.warning("HF login failed (non-fatal, weights are cached): %s", e)

            failed_gpus = []
            for i in range(gpu_count):
                try:
                    logger.info("Loading TRELLIS.2-4B pipeline on GPU %d (cuda:%d)...", i, i)
                    worker = self._load_worker(i)
                    self._workers.append(worker)
                    self._queue.put(worker)
                    logger.info("GPU %d ready", i)
                except Exception as e:
                    logger.warning("GPU %d failed (will retry): %s", i, e)
                    failed_gpus.append(i)

            # Retry once: HF metadata cache is warm by now, so transient
            # network failures during first load usually pass on retry.
            if failed_gpus:
                logger.info("Retrying %d failed GPU(s): %s", len(failed_gpus), failed_gpus)
                for i in failed_gpus:
                    try:
                        logger.info("Retrying TRELLIS.2-4B pipeline on GPU %d (cuda:%d)...", i, i)
                        worker = self._load_worker(i)
                        self._workers.append(worker)
                        self._queue.put(worker)
                        logger.info("GPU %d ready (on retry)", i)
                    except Exception as e:
                        logger.error("GPU %d failed on retry: %s", i, e)

            if len(self._workers) == 0:
                raise RuntimeError(
                    f"All {gpu_count} GPU(s) failed to load pipelines (including retries)"
                )

            self._initialized = True
            logger.info(
                "TRELLIS GPU Pool initialized: %d/%d GPU(s) ready (worker PID: %d)",
                len(self._workers), gpu_count, os.getpid(),
            )

    def _load_worker(self, gpu_id: int) -> TrellisWorker:
        device = f"cuda:{gpu_id}"

        with torch.cuda.device(device):
            torch.cuda.empty_cache()
        gc.collect()

        from trellis2.pipelines import Trellis2ImageTo3DPipeline

        # HF repo ID (not local path) is required so sub-model checkpoints
        # resolve relative to the cached snapshot; local paths trigger 404s.
        model_path = "microsoft/TRELLIS.2-4B"

        pipeline = Trellis2ImageTo3DPipeline.from_pretrained(model_path)
        pipeline.to(torch.device(device))

        allocated = torch.cuda.memory_allocated(gpu_id) / 1e9
        reserved = torch.cuda.memory_reserved(gpu_id) / 1e9
        logger.info(
            "  GPU %d: Memory — Allocated: %.2f GB, Reserved: %.2f GB",
            gpu_id, allocated, reserved,
        )

        return TrellisWorker(gpu_id=gpu_id, pipeline=pipeline)

    def acquire(self, timeout: float = None) -> TrellisWorker:
        """Block until a worker is free; raises queue.Empty on timeout."""
        worker = self._queue.get(block=True, timeout=timeout)
        logger.info(
            "GPU Worker acquired: gpu_id=%d, device=%s, available=%d/%d",
            worker.gpu_id, worker.device,
            self._queue.qsize(), len(self._workers),
        )
        return worker

    def release(self, worker: TrellisWorker, duration: float = None):
        self._queue.put(worker)
        duration_str = f", duration={duration:.1f}s" if duration is not None else ""
        logger.info(
            "GPU Worker released: gpu_id=%d, device=%s%s, available=%d/%d",
            worker.gpu_id, worker.device, duration_str,
            self._queue.qsize(), len(self._workers),
        )

    @contextmanager
    def worker(self, timeout: float = None):
        """Acquire/release with automatic CUDA cache cleanup.

        Callers must scope GPU ops with ``torch.cuda.device(w.device)``;
        the pool deliberately avoids set_device() because it is a
        process-global, non-thread-safe operation.
        """
        w = self.acquire(timeout=timeout)
        start_time = time.time()
        try:
            yield w
        finally:
            w.empty_cache()
            duration = time.time() - start_time
            self.release(w, duration=duration)

    @property
    def total_workers(self) -> int:
        return len(self._workers)

    @property
    def available_workers(self) -> int:
        return self._queue.qsize()

    def get_status(self) -> dict:
        workers_info = []
        for w in self._workers:
            info = {"gpu_id": w.gpu_id, "device": w.device}
            try:
                info["allocated_gb"] = round(torch.cuda.memory_allocated(w.gpu_id) / 1e9, 2)
                info["reserved_gb"] = round(torch.cuda.memory_reserved(w.gpu_id) / 1e9, 2)
            except Exception:
                info["allocated_gb"] = None
                info["reserved_gb"] = None
            workers_info.append(info)
        return {
            "total_workers": self.total_workers,
            "available_workers": self.available_workers,
            "workers": workers_info,
        }
