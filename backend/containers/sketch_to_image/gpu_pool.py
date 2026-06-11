"""Thread-safe pool of per-GPU FLUX.2 pipeline workers.

Each GPUWorker holds a pipeline on a dedicated GPU; GPUPool manages
acquire/release via a FIFO queue.
"""
import os
import gc
import time
import queue
import logging
import threading
from contextlib import contextmanager

import torch

logger = logging.getLogger(__name__)


class GPUWorker:
    """A FLUX.2 pipeline loaded on a specific GPU."""

    def __init__(self, gpu_id: int, pipe):
        self.gpu_id = gpu_id
        self.device = f"cuda:{gpu_id}"
        self.pipe = pipe

    def create_generator(self, seed: int) -> torch.Generator:
        return torch.Generator(device=self.device).manual_seed(seed)

    def empty_cache(self):
        with torch.cuda.device(self.device):
            torch.cuda.empty_cache()


class GPUPool:
    """Thread-safe pool of GPUWorkers with acquire/release pattern."""

    def __init__(self):
        self._queue: queue.Queue[GPUWorker] = queue.Queue()
        self._workers: list[GPUWorker] = []
        self._initialized: bool = False
        self._init_lock: threading.Lock = threading.Lock()

    def initialize(self, hf_token: str = None, enable_compile: bool = True):
        """Detect GPUs and load a pipeline on each. Idempotent, thread-safe."""
        with self._init_lock:
            if self._initialized:
                logger.debug("GPU Pool already initialized, skipping")
                return

            logger.info("INITIALIZING GPU POOL")

            if not torch.cuda.is_available():
                raise RuntimeError("CUDA is not available — cannot initialize GPU Pool")

            gpu_count = torch.cuda.device_count()
            if gpu_count == 0:
                raise RuntimeError("No CUDA GPUs detected — cannot initialize GPU Pool")

            logger.info(f"Detected {gpu_count} CUDA GPU(s)")
            for i in range(gpu_count):
                props = torch.cuda.get_device_properties(i)
                logger.info(f"  GPU {i}: {props.name}, {props.total_memory / 1e9:.1f} GB")

            if hf_token is None:
                hf_token = os.environ.get("HF_TOKEN")

            for i in range(gpu_count):
                try:
                    logger.info(f"Loading pipeline on GPU {i} (cuda:{i})...")
                    worker = self._load_worker(i, hf_token, enable_compile)
                    self._workers.append(worker)
                    self._queue.put(worker)
                    logger.info(f"SUCCESS: GPU {i} ready")
                except Exception as e:
                    logger.error(f"ERROR: Failed to load pipeline on GPU {i}: {e}")
                    continue

            if len(self._workers) == 0:
                raise RuntimeError(
                    f"All {gpu_count} GPU(s) failed to load pipelines — "
                    "cannot initialize GPU Pool"
                )

            self._initialized = True
            logger.info(f"GPU Pool initialized: {len(self._workers)}/{gpu_count} GPU(s) ready")

    def _load_worker(
        self, gpu_id: int, hf_token: str = None, enable_compile: bool = True
    ) -> GPUWorker:
        device = f"cuda:{gpu_id}"

        with torch.cuda.device(device):
            torch.cuda.empty_cache()
        gc.collect()

        # Fallback to Flux2Pipeline for diffusers versions without Flux2KleinPipeline.
        try:
            from diffusers import Flux2KleinPipeline
            logger.info(f"  GPU {gpu_id}: Loading Flux2KleinPipeline...")
            pipe = Flux2KleinPipeline.from_pretrained(
                "black-forest-labs/FLUX.2-klein-4B",
                torch_dtype=torch.bfloat16,
                token=hf_token,
            )
        except ImportError:
            logger.warning(
                f"  GPU {gpu_id}: Flux2KleinPipeline not available, "
                "falling back to Flux2Pipeline"
            )
            from diffusers import Flux2Pipeline
            pipe = Flux2Pipeline.from_pretrained(
                "black-forest-labs/FLUX.2-klein-4B",
                torch_dtype=torch.bfloat16,
                token=hf_token,
            )

        pipe.to(device)
        logger.info(f"  GPU {gpu_id}: Pipeline loaded on {device}")

        try:
            pipe.fuse_qkv_projections()
            logger.info(f"  GPU {gpu_id}: fuse_qkv_projections applied")
        except Exception as e:
            logger.warning(
                f"  GPU {gpu_id}: fuse_qkv_projections failed ({e}), "
                "continuing without fusion"
            )

        if enable_compile:
            try:
                pipe.transformer = torch.compile(
                    pipe.transformer, mode="max-autotune", fullgraph=True
                )
                logger.info(f"  GPU {gpu_id}: torch.compile applied to transformer")
            except Exception as e:
                logger.warning(
                    f"  GPU {gpu_id}: torch.compile on transformer failed ({e}), "
                    "continuing without compilation"
                )

            try:
                pipe.vae.decode = torch.compile(
                    pipe.vae.decode, mode="max-autotune", fullgraph=True
                )
                logger.info(f"  GPU {gpu_id}: torch.compile applied to VAE decoder")
            except Exception as e:
                logger.warning(
                    f"  GPU {gpu_id}: torch.compile on VAE decoder failed ({e}), "
                    "continuing without compilation"
                )

        allocated = torch.cuda.memory_allocated(gpu_id) / 1e9
        reserved = torch.cuda.memory_reserved(gpu_id) / 1e9
        logger.info(
            f"  GPU {gpu_id}: Memory — Allocated: {allocated:.2f} GB, "
            f"Reserved: {reserved:.2f} GB"
        )

        return GPUWorker(gpu_id=gpu_id, pipe=pipe)

    def acquire(self, timeout: float = None) -> GPUWorker:
        """Block until a worker is free or timeout elapses."""
        worker = self._queue.get(block=True, timeout=timeout)
        logger.info(
            f"GPU Worker acquired: gpu_id={worker.gpu_id}, "
            f"device={worker.device}, "
            f"available={self._queue.qsize()}/{len(self._workers)}"
        )
        return worker

    def release(self, worker: GPUWorker, duration: float = None):
        self._queue.put(worker)
        duration_str = f", duration={duration:.2f}s" if duration is not None else ""
        logger.info(
            f"GPU Worker released: gpu_id={worker.gpu_id}, "
            f"device={worker.device}{duration_str}, "
            f"available={self._queue.qsize()}/{len(self._workers)}"
        )

    @contextmanager
    def worker(self, timeout: float = None):
        """Acquire/release that guarantees release even on exception."""
        w = self.acquire(timeout=timeout)
        start_time = time.time()
        try:
            yield w
        finally:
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
            info = {
                "gpu_id": w.gpu_id,
                "device": w.device,
            }
            try:
                info["allocated_gb"] = round(
                    torch.cuda.memory_allocated(w.gpu_id) / 1e9, 2
                )
                info["reserved_gb"] = round(
                    torch.cuda.memory_reserved(w.gpu_id) / 1e9, 2
                )
            except Exception:
                info["allocated_gb"] = None
                info["reserved_gb"] = None
            workers_info.append(info)

        return {
            "total_workers": self.total_workers,
            "available_workers": self.available_workers,
            "workers": workers_info,
        }
