"""TRELLIS.2-4B SageMaker inference handler.

Image -> 3D mesh (GLB) with optional PBR video, multi-GPU via GPUPool.
"""
import os

os.environ["OPENCV_IO_ENABLE_OPENEXR"] = "1"
os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"

import io
import json
import time
import logging
import traceback
from pathlib import Path
from datetime import datetime, timezone


import boto3
import torch
from PIL import Image

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

s3_client = boto3.client("s3")

# Under /opt/ml (not /tmp): SageMaker remounts /tmp at runtime, which strips the
# build-time chmod and makes it non-writable for the non-root appuser.
LOCAL_TEMP_DIR = os.environ.get("LOCAL_TEMP_DIR", "/opt/ml/trellis_processing")
Path(LOCAL_TEMP_DIR).mkdir(parents=True, exist_ok=True)

PIPELINE_TYPE = os.environ.get("PIPELINE_TYPE", "1024_cascade")
OUTPUT_BUCKET = os.environ["OUTPUT_BUCKET"]
CDK_BUCKET = os.environ.get("CDK_BUCKET", "")

DECIMATION_TARGET = 500000
TEXTURE_SIZE = 2048
SIMPLIFY_LIMIT = 16777216

# Override tex_slat sampler steps (pipeline default 12) for finer texture.
TEX_SLAT_SAMPLER_PARAMS = {
    "steps": 24,
}
SEED = 42


def _patch_cached_tensors():
    """Fix o_voxel cached tensors that bind to the first-call device forever.

    flexible_dual_grid_to_mesh caches tensors as function attributes; on
    multi-GPU, the first caller's device is baked in and later callers on
    other GPUs hit a device mismatch. We wrap the function to clear those
    attrs each call. We also patch o_voxel.postprocess in case it bound the
    name at import time via `from ... import`.
    """
    try:
        from o_voxel.convert import flexible_dual_grid as fdg

        _orig = fdg.flexible_dual_grid_to_mesh
        _cached_attrs = (
            "edge_neighbor_voxel_offset",
            "quad_split_1",
            "quad_split_2",
            "quad_split_train",
        )

        @torch.no_grad()
        def _device_safe_fdg_to_mesh(*args, **kwargs):
            for attr in _cached_attrs:
                try:
                    delattr(_orig, attr)
                except AttributeError:
                    pass
            return _orig(*args, **kwargs)

        fdg.flexible_dual_grid_to_mesh = _device_safe_fdg_to_mesh

        try:
            import o_voxel.postprocess as _pp
            if hasattr(_pp, "flexible_dual_grid_to_mesh"):
                _pp.flexible_dual_grid_to_mesh = _device_safe_fdg_to_mesh
        except Exception:
            pass

        logger.info("Patched flexible_dual_grid_to_mesh: cached tensors cleared per call")
    except Exception as e:
        logger.warning("Failed to patch o_voxel cached tensors: %s", e)


_patch_cached_tensors()


def prepare_image_for_trellis(image: Image.Image) -> Image.Image:
    """Convert to RGB. No alpha masking — TRELLIS's SSL encoder handles
    white backgrounds natively, and pixel-level thresholding breaks
    high-contrast patterns.
    """
    if image.mode != "RGB":
        image = image.convert("RGB")
    return image


def download_image_from_s3(bucket: str, key: str) -> Image.Image:
    logger.info("Downloading image from s3://%s/%s", bucket, key)
    response = s3_client.get_object(Bucket=bucket, Key=key)
    image_bytes = response["Body"].read()
    image = Image.open(io.BytesIO(image_bytes))
    logger.info("Image loaded: %s, size=%s", image.format, image.size)
    return image


def get_job_params(image_stem: str) -> dict:
    if not CDK_BUCKET:
        return {}
    try:
        response = s3_client.get_object(
            Bucket=CDK_BUCKET, Key=f"async-metadata/{image_stem}.json"
        )
        metadata = json.loads(response["Body"].read().decode("utf-8"))
        if not isinstance(metadata, dict):
            return {}
        params = metadata.get("params", {})
        return params if isinstance(params, dict) else {}
    except Exception:
        return {}


def run_inference(worker, image: Image.Image) -> object:
    """Must be called with torch.cuda.device(worker.device) set."""
    image = prepare_image_for_trellis(image)

    t_start = time.time()
    # Pipeline defaults for structure/shape; only texture steps are overridden.
    results = worker.pipeline.run(
        image,
        pipeline_type=PIPELINE_TYPE,
        seed=SEED,
        tex_slat_sampler_params=TEX_SLAT_SAMPLER_PARAMS,
    )

    if not results:
        raise RuntimeError("Pipeline returned empty results list.")

    mesh = results[0]

    # Empty mesh causes "max(): Expected reduction dim 0" in simplify/to_glb.
    if not hasattr(mesh, "vertices") or mesh.vertices is None or mesh.vertices.shape[0] == 0:
        raise RuntimeError(
            "Pipeline produced empty mesh (0 vertices). "
            "The input image may not depict a recognizable 3D object."
        )

    # Free inference tensors before post-processing to avoid OOM.
    torch.cuda.empty_cache()

    # Mesh repair — topology only. Fixes thin-edge artefacts on garment
    # collars / cuffs / hems; does not touch textures.
    try:
        mesh.fill_holes(max_hole_perimeter=3e-2)
        logger.info("Mesh repair: fill_holes done")
    except Exception as e:
        logger.warning("Mesh repair: fill_holes failed: %s", e)

    try:
        import cumesh
        cm = cumesh.CuMesh()
        cm.init(mesh.vertices.cuda(), mesh.faces.cuda())
        cm.remove_degenerate_faces()
        new_verts, new_faces = cm.read()
        mesh.vertices = new_verts.to(mesh.vertices.device)
        mesh.faces = new_faces.to(mesh.faces.device)
        logger.info("Mesh repair: remove_degenerate_faces done")
    except Exception as e:
        logger.warning("Mesh repair: remove_degenerate_faces failed: %s", e)

    mesh.simplify(SIMPLIFY_LIMIT)

    logger.info(
        "Inference completed in %.1fs on %s",
        time.time() - t_start, worker.device,
    )
    return mesh


def export_glb(mesh, stem: str) -> str:
    import o_voxel

    t_start = time.time()
    glb_path = f"{LOCAL_TEMP_DIR}/{stem}.glb"

    glb = o_voxel.postprocess.to_glb(
        vertices=mesh.vertices,
        faces=mesh.faces,
        attr_volume=mesh.attrs,
        coords=mesh.coords,
        attr_layout=mesh.layout,
        voxel_size=mesh.voxel_size,
        aabb=[[-0.5, -0.5, -0.5], [0.5, 0.5, 0.5]],
        decimation_target=DECIMATION_TARGET,
        texture_size=TEXTURE_SIZE,
        remesh=True,
        remesh_band=1,      # Wider band preserves texture detail.
        remesh_project=0,   # Disable projection smoothing (was flattening texture).
        verbose=False,
    )
    if glb is None:
        raise RuntimeError("GLB export failed: to_glb() returned None. Check mesh attributes.")
    glb.export(glb_path, extension_webp=False)
    logger.info("GLB export completed in %.1fs: %s", time.time() - t_start, glb_path)
    return glb_path


def render_video(mesh, stem: str, device: str = "cuda") -> str:
    """Must be called with torch.cuda.device(device) set."""
    import cv2
    import imageio
    from trellis2.utils import render_utils
    from trellis2.renderers import EnvMap

    t_start = time.time()

    # Use a neutral studio/overcast HDRI: outdoor HDRIs leak green casts
    # and directional shadow patterns onto the garment texture.
    hdri_path = os.environ.get("HDRI_PATH", "/opt/trellis2/assets/hdri/studio.exr")
    if not os.path.exists(hdri_path):
        raise FileNotFoundError(f"HDRI file not found: {hdri_path}")
    envmap = EnvMap(
        torch.tensor(
            cv2.cvtColor(
                cv2.imread(hdri_path, cv2.IMREAD_UNCHANGED),
                cv2.COLOR_BGR2RGB,
            ),
            dtype=torch.float32,
            device=device,
        )
    )

    video_frames = render_utils.make_pbr_vis_frames(
        render_utils.render_video(mesh, envmap=envmap)
    )

    # Hologram fix: force near-white studio background to pure black.
    # Holographic fan projectors render any non-black pixel as visible
    # geometry, so a grey/white backdrop shows up as a hovering rectangle.
    import numpy as np
    hologram_frames = []
    for frame in video_frames:
        frame_arr = np.array(frame)
        bg_mask = np.all(frame_arr >= 240, axis=-1)
        frame_arr[bg_mask] = [0, 0, 0]
        hologram_frames.append(frame_arr)
    video_frames = hologram_frames

    video_path = f"{LOCAL_TEMP_DIR}/{stem}.mp4"
    # 24 fps avoids visible frame stepping on product turntables.
    # Explicit libx264 codec keeps imageio from picking an arbitrary fallback.
    writer_kwargs = {"fps": 24}
    try:
        imageio.mimsave(video_path, video_frames, codec="libx264", quality=8, **writer_kwargs)
    except TypeError:
        # Older imageio versions don't accept codec/quality kwargs.
        imageio.mimsave(video_path, video_frames, **writer_kwargs)
    logger.info("Video render completed in %.1fs: %s", time.time() - t_start, video_path)
    return video_path


def upload_to_s3(local_path: str, bucket: str, key: str, content_type: str = None):
    extra_args = {}
    if content_type:
        extra_args["ContentType"] = content_type

    logger.info("Uploading to s3://%s/%s", bucket, key)
    s3_client.upload_file(local_path, bucket, key, ExtraArgs=extra_args if extra_args else None)


def cleanup_local_files(*paths):
    for path in paths:
        try:
            if path and os.path.exists(path):
                os.remove(path)
        except OSError:
            pass


def process_image(worker, image: Image.Image, stem: str, generate_video: bool = False) -> dict:
    """Run full pipeline: inference -> GLB export -> optional video -> S3 upload."""
    t_total_start = time.time()
    local_files = []

    try:
        # Device scoping: set_device + device() context together ensure that
        # any bare .cuda() calls in third-party libs route to worker.device,
        # even though each multi-process worker only sees one GPU as cuda:0.
        torch.cuda.set_device(worker.device)
        with torch.cuda.device(worker.device):
            mesh = run_inference(worker, image)
            glb_path = export_glb(mesh, stem)
            local_files.append(glb_path)

            video_path = None
            if generate_video:
                try:
                    video_path = render_video(mesh, stem, device=worker.device)
                    local_files.append(video_path)
                except Exception as e:
                    logger.error("Video render failed (non-fatal): %s", e)
                    logger.error(traceback.format_exc())

        glb_s3_key = f"models/{stem}.glb"
        upload_to_s3(glb_path, OUTPUT_BUCKET, glb_s3_key, content_type="model/gltf-binary")
        glb_size = os.path.getsize(glb_path)

        video_s3_key = None
        video_size = 0
        if video_path:
            video_s3_key = f"videos/{stem}.mp4"
            upload_to_s3(video_path, OUTPUT_BUCKET, video_s3_key, content_type="video/mp4")
            video_size = os.path.getsize(video_path)

        total_time = time.time() - t_total_start
        metadata = {
            "input_stem": stem,
            "output_model": glb_s3_key,
            "output_video": video_s3_key,
            "output_bucket": OUTPUT_BUCKET,
            "pipeline_type": PIPELINE_TYPE,
            "decimation_target": DECIMATION_TARGET,
            "texture_size": TEXTURE_SIZE,
            "glb_size_bytes": glb_size,
            "video_size_bytes": video_size,
            "processing_time_seconds": round(total_time, 1),
            "processed_at": datetime.now(timezone.utc).isoformat(),
            "gpu_id": worker.gpu_id,
            "status": "success",
        }

        metadata_path = f"{LOCAL_TEMP_DIR}/{stem}_metadata.json"
        local_files.append(metadata_path)
        with open(metadata_path, "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2)
        upload_to_s3(
            metadata_path, OUTPUT_BUCKET, f"metadata/{stem}.json",
            content_type="application/json",
        )

        logger.info(
            "Processing complete: %s in %.1fs on gpu:%d -> s3://%s/%s",
            stem, total_time, worker.gpu_id, OUTPUT_BUCKET, glb_s3_key,
        )

        return metadata

    finally:
        cleanup_local_files(*local_files)
