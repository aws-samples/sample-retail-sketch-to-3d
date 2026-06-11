"""Sketch-to-image generation using FLUX.2 Klein 4B (Distilled).

Uses native image editing (no ControlNet), 4 steps, ~13GB VRAM per inference.
"""
import os
# Match nvidia-smi GPU ordering so cuda:N maps to the same physical GPU.
os.environ["CUDA_DEVICE_ORDER"] = "PCI_BUS_ID"

import io
import base64
import logging
import traceback
import uuid

import boto3
import torch
from PIL import Image
import numpy as np
from gpu_pool import GPUWorker

s3_client = boto3.client("s3")

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

HANDLER_VERSION = "v3.0-parallel-gpu"

DEFAULT_WIDTH = 1024
DEFAULT_HEIGHT = 1024
DEFAULT_STEPS = 4               # Fixed for distilled model
DEFAULT_GUIDANCE_SCALE = 1.0    # Fixed for distilled model
DEFAULT_SKETCH_STRENGTH = 0.5   # 0.0 = most faithful to sketch, 1.0 = pure text-to-image

# T5-XXL has stronger embeddings for concrete color words ("pink") than
# fashion abstractions ("rose"). UI keeps the fashion name; the prompt
# uses the concrete description.
PROMPT_COLOR_MAP = {
    "rose": "dusty pink",
    "sage": "muted green",
    "coral": "warm salmon pink",
    "burgundy": "deep wine red",
    "wine": "deep red-purple",
    "maroon": "dark brownish-red",
    "navy blue": "dark navy blue",
    "ivory": "warm off-white",
    "cream": "warm off-white cream",
    "off-white": "warm off-white",
    "charcoal": "dark charcoal gray",
    "cognac": "warm reddish-brown",
    "camel": "warm tan",
    "olive": "dark olive green",
    "rust": "orange-brown",
    "plum": "deep purple",
    "terracotta": "warm earthy orange-brown",
    "blush": "pale warm pink",
    "mustard": "warm golden yellow",
    "gold": "warm gold metallic",
    "lavender": "soft light purple",
    "teal": "blue-green",
    "chocolate": "dark rich brown",
    "silver": "metallic silver gray",
    "royal blue": "vivid bright blue",
    "light blue": "pale sky blue",
    "sky blue": "light sky blue",
    "forest green": "deep dark green",
    "emerald": "bright emerald green",
    "light gray": "pale silver gray",
    "champagne": "pale warm gold",
    "taupe": "warm gray-brown",
    "mauve": "muted purple-pink",
    "nude": "warm beige skin tone",
    "dusty rose": "muted pink",
    "steel blue": "cool gray-blue",
    "powder blue": "soft pale blue",
    "mint": "light mint green",
    "seafoam": "soft blue-green",
    "indigo": "deep blue-violet",
    "oxblood": "dark brownish-red",
    "peach": "warm peachy-orange",
    "periwinkle": "soft pale purple-blue",
    "eggplant": "deep dark purple",
    "caramel": "warm golden-brown",
    "heather": "muted warm gray",
    "heather gray": "muted warm gray",
    "sand": "warm sandy beige",
    "stone": "cool stone gray-beige",
    "slate": "cool slate gray-blue",
    "army green": "muted military olive-green",
    "magenta": "vivid fuchsia-pink",
    "mahogany": "deep reddish-brown",
}

# T5-XXL interprets "cow print" literally (draws tiny cows) and ignores
# negations. Animal/object nouns are removed entirely; patterns are described
# as abstract surface markings. Patterns absent from this map (floral, plaid,
# pinstripes, paisley, etc.) work fine with the default "with X pattern" suffix.
PROMPT_PATTERN_MAP = {
    "cow print": (
        "large irregular organic black patches on white fabric, "
        "bold abstract blotches, smooth-edged spots of varying size scattered across the textile, "
        "monochrome dairy-spot textile print, flat two-tone surface pattern"
    ),
    "leopard print": (
        "small tan rosettes with dark brown centers scattered on golden tan fabric, "
        "repeating rosette spot pattern, warm beige textile with brown ring clusters, "
        "classic fashion rosette print, flat two-dimensional surface markings"
    ),
    "zebra print": (
        "bold alternating black and white vertical wavy stripes, "
        "irregular organic stripe pattern, high-contrast monochrome textile, "
        "curved flowing black lines on white fabric, flat surface print"
    ),
    "snake print": (
        "small diamond-shaped scale pattern, fine repeating reptile scale texture, "
        "tonal brown and beige geometric scale grid, textured fabric with scale-like motif, "
        "flat printed surface markings"
    ),
    "camouflage": (
        "irregular blobs of olive green, khaki brown and tan arranged in organic shapes, "
        "military camo textile pattern, abstract earth-tone surface markings, flat fabric print"
    ),
}



def get_output_bucket() -> str:
    return os.environ["OUTPUT_S3_BUCKET"]

def get_display_bucket() -> str:
    return os.environ["DISPLAY_S3_BUCKET"]


def upload_image_to_s3(image: Image.Image, request_id: str, generate_video: bool = False) -> str:
    bucket = get_output_bucket()
    key = f"{request_id}.png"
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    buffer.seek(0)
    logger.info(f"Uploading to S3: s3://{bucket}/{key}")
    s3_client.put_object(
        Bucket=bucket,
        Key=key,
        Body=buffer.getvalue(),
        ContentType="image/png",
        Metadata={
            "background_removed": "false",
            "pipeline": "sketch-to-3d-mvp2",
            "generate_video": str(generate_video).lower(),
        }
    )
    return f"s3://{bucket}/{key}"


def upload_display_image_to_s3(image: Image.Image, request_id: str) -> str:
    """Upload to display bucket (separate from TRELLIS.2 trigger bucket)."""
    bucket = get_display_bucket()
    key = f"{request_id}_display.png"
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    buffer.seek(0)
    logger.info(f"Uploading display image to S3: s3://{bucket}/{key}")
    s3_client.put_object(
        Bucket=bucket,
        Key=key,
        Body=buffer.getvalue(),
        ContentType="image/png",
        Metadata={"background_removed": "false", "pipeline": "sketch-to-3d-mvp2"}
    )
    return f"s3://{bucket}/{key}"


def upload_variant_display_to_s3(image: Image.Image, request_id: str, variant_index: int) -> str:
    bucket = get_display_bucket()
    key = f"{request_id}_v{variant_index}.png"
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    buffer.seek(0)
    logger.info(f"Uploading variant {variant_index} to S3: s3://{bucket}/{key}")
    s3_client.put_object(
        Bucket=bucket,
        Key=key,
        Body=buffer.getvalue(),
        ContentType="image/png",
        Metadata={
            "background_removed": "false",
            "pipeline": "sketch-to-3d-mvp2",
            "variant_index": str(variant_index),
        }
    )
    return f"s3://{bucket}/{key}"


def resize_to_multiple_of_16(image: Image.Image, target_size: int = 1024) -> Image.Image:
    """Resize preserving aspect, then pad to a square with white background."""
    w, h = image.size
    if w > h:
        new_w = target_size
        new_h = max(1, int(h * (target_size / w)))
    else:
        new_h = target_size
        new_w = max(1, int(w * (target_size / h)))
    image = image.resize((new_w, new_h), Image.Resampling.LANCZOS)
    new_img = Image.new("RGB", (target_size, target_size), (255, 255, 255))
    paste_x = (target_size - new_w) // 2
    paste_y = (target_size - new_h) // 2
    new_img.paste(image, (paste_x, paste_y))
    return new_img


def clamp_sketch_strength(value: float) -> float:
    if value < 0.0:
        logger.warning(f"sketch_strength {value} < 0.0, clamping to 0.0")
        return 0.0
    if value > 1.0:
        logger.warning(f"sketch_strength {value} > 1.0, clamping to 1.0")
        return 1.0
    return value




def map_color(color: str) -> str:
    return PROMPT_COLOR_MAP.get(color.lower(), color)


def map_pattern(pattern: str) -> str:
    """Build a T5-XXL-friendly pattern suffix.

    Ambiguous patterns (animal prints, camouflage) are overridden with
    PROMPT_PATTERN_MAP descriptions to avoid literal interpretation. Other
    patterns use the default "with X pattern" phrasing.
    """
    if not pattern or pattern == "None (solid)":
        return ""

    mapped = PROMPT_PATTERN_MAP.get(pattern.lower())
    if mapped:
        return f", {mapped}"
    return f" with {pattern} pattern"


def generate_prompt(color: str, material: str, garment_type: str = "garment",
                    use_sketch_reference: bool = False,
                    pattern: str = None, pattern_detail: str = None,
                    mood_prompt: str = None) -> str:
    """Generate a display-quality prompt for T5-XXL.

    T5-XXL responds better to grammatical sentences with concrete nouns than
    to tag lists with fashion abstractions. Positive framing only — FLUX.2
    has no negative prompt support.
    """
    mapped_color = map_color(color)

    material_textures = {
        "leather": "premium full-grain leather, deep porous texture, micro-creases, natural patina",
        "suede": "authentic suede, highly textured nap, matte finish, soft tactile surface",
        "denim": "heavyweight raw denim, diagonal weave pattern, fibrous texture, visible warp threads",
        "cotton": "organic cotton canvas, visible thick weave, dry matte surface, natural fiber texture",
        "silk": "mulberry silk, anisotropic sheen, micro-folds, fluid draping",
        "wool": "chunky merino wool knit, volumetric fiber detail, fuzzy surface",
        "cashmere": "fine cashmere knit, soft tactile surface, delicate fiber detail",
        "velvet": "dense velvet pile, light absorbing texture, soft crushed surface",
        "linen": "natural linen, visible slubs, irregular weave pattern, dry texture",
        "canvas": "heavy duty cotton canvas, coarse rugged weave, matte surface",
        "tweed": "classic tweed, visible woven pattern, texture variation, multi-tonal fibers",
        "satin": "smooth satin, high sheen surface, fluid draping, light reflection",
        "corduroy": "corduroy ribbed wales, soft pile texture, visible ridges",
        "fleece": "soft brushed fleece, plush surface, matte texture",
        "polyester": "smooth polyester fabric, clean surface, subtle sheen",
        "nylon": "sleek nylon fabric, smooth finish, lightweight texture",
        "spandex": "stretchy fitted fabric, smooth surface, body-conforming",
    }

    texture = material_textures.get(material.lower(), f"high-fidelity {material} with realistic surface detail")

    dark_colors = ["black", "navy", "dark", "brown", "charcoal"]
    stitching = "tonal stitching, matte details" if any(dc in mapped_color.lower() for dc in dark_colors) else "visible stitching detail"

    pattern_suffix = map_pattern(pattern)
    if pattern_suffix and pattern_detail:
        pattern_suffix += f", {pattern_detail}"

    if use_sketch_reference:
        prompt = (
            f"Photorealistic {mapped_color} {material} {garment_type}{pattern_suffix}, silhouette from reference image. "
            f"Professional product photography, single centered garment, orthographic front view. "
            f"Constructed from {texture}. {stitching}. "
            f"Natural fabric draping with visible folds, three-dimensional sculptural form. "
            f"Flat ambient lighting, shadowless, pure white seamless background. "
        )
    else:
        prompt = (
            f"{mapped_color} {material} {garment_type}{pattern_suffix}, professional product photography. "
            f"Single centered garment, orthographic front view, symmetrical layout. "
            f"Constructed from {texture}. {stitching}. "
            f"Natural fabric draping with visible folds, three-dimensional sculptural form. "
            f"Flat ambient lighting, shadowless, pure white seamless background. "
        )

    if mood_prompt:
        prompt += f"{mood_prompt}. "

    prompt += "Sharp textile detail, photorealistic, e-commerce quality."

    return prompt


def generate_trellis_prompt(
    color: str,
    material: str,
    garment_type: str = "garment",
    **kwargs,
) -> str:
    """Build a metadata-only prompt for TRELLIS.2 tracing.

    Not sent to FLUX (V3 albedo bypass forwards display_image directly);
    kept in the result dict for logging.
    """
    mapped_color = map_color(color)

    return (
        f"Flat diffuse albedo map of a {mapped_color} {material} {garment_type}. "
        f"Ghost mannequin, orthographic front view, centered, symmetrical. "
        f"Uniform {mapped_color} surface. "
        f"Unlit flat color, pure white background, clean sharp silhouette edges. "
        f"Complete garment in frame, tonal matte details matching fabric color."
    )
MAX_SKETCH_BYTES = 60 * 1024 * 1024  # 60 MB
MAX_SKETCH_DIMENSION = 4096


def validate_sketch_base64(sketch_base64: str) -> Image.Image:
    """Validate and decode a base64-encoded sketch. Raises ValueError on failure."""
    if not sketch_base64 or not isinstance(sketch_base64, str):
        raise ValueError("Sketch must be a non-empty base64-encoded string")
    try:
        sketch_bytes = base64.b64decode(sketch_base64)
    except Exception:
        raise ValueError("Sketch is not valid base64 encoding")
    if len(sketch_bytes) == 0:
        raise ValueError("Sketch base64 decodes to empty bytes")
    if len(sketch_bytes) > MAX_SKETCH_BYTES:
        size_mb = len(sketch_bytes) / (1024 * 1024)
        raise ValueError(f"Sketch file too large: {size_mb:.1f}MB (max {MAX_SKETCH_BYTES // (1024 * 1024)}MB)")
    try:
        sketch_image = Image.open(io.BytesIO(sketch_bytes))
    except Exception:
        raise ValueError("Sketch bytes are not a valid image (could not open with PIL)")
    if sketch_image.format and sketch_image.format.upper() not in ("PNG", "JPEG", "JPG"):
        raise ValueError(f"Unsupported image format: {sketch_image.format}. Only PNG and JPEG are supported.")
    w, h = sketch_image.size
    if w > MAX_SKETCH_DIMENSION or h > MAX_SKETCH_DIMENSION:
        raise ValueError(f"Sketch dimensions too large: {w}x{h} (max {MAX_SKETCH_DIMENSION}x{MAX_SKETCH_DIMENSION})")
    if w < 16 or h < 16:
        raise ValueError(f"Sketch dimensions too small: {w}x{h} (min 16x16)")
    return sketch_image


def check_image_not_blank(image: Image.Image, threshold: float = 0.98) -> bool:
    """Return True if the image has meaningful content (not mostly white).

    Threshold 0.98: a garment on white background legitimately has 60–80%
    white pixels; a truly blank output is 98–99% white.
    """
    arr = np.array(image.convert("RGB"))
    white_pixels = np.all(arr > 250, axis=-1)
    white_ratio = white_pixels.sum() / white_pixels.size
    return white_ratio < threshold



def predict(
    worker: GPUWorker,
    sketch_base64: str,
    prompt: str = None,
    color: str = "neutral",
    material: str = "fabric",
    garment_type: str = "garment",
    guidance_scale: float = DEFAULT_GUIDANCE_SCALE,
    num_steps: int = DEFAULT_STEPS,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    seed: int = None,
    request_id: str = None,
    sketch_strength: float = DEFAULT_SKETCH_STRENGTH,
    generate_video: bool = False,
    **kwargs,
) -> dict:
    """Generate a realistic image from a sketch using FLUX.2 Klein 4B.

    sketch_strength semantics (important — inverted from typical i2i):
      0.0 = most faithful to sketch (starts from sketch latent, fewest noise steps)
      1.0 = pure text-to-image (starts from pure noise, ignores sketch entirely)
    """
    logger.info("INFERENCE - FLUX.2 Klein 4B Distilled — SKETCH-TO-IMAGE")
    logger.info(f"Handler version: {HANDLER_VERSION}")

    num_steps = DEFAULT_STEPS
    guidance_scale = DEFAULT_GUIDANCE_SCALE
    sketch_strength = clamp_sketch_strength(sketch_strength)

    logger.info(f"Params: guidance_scale={guidance_scale}, steps={num_steps}, sketch_strength={sketch_strength}")

    if not request_id:
        request_id = str(uuid.uuid4())
    logger.info(f"Request ID: {request_id}")

    try:
        sketch_image = validate_sketch_base64(sketch_base64)
        original_sketch_size = sketch_image.size
        logger.info(f"Sketch size: {original_sketch_size}, format: {sketch_image.format}, mode: {sketch_image.mode}")

        sketch_rgb = sketch_image.convert("RGB")

        # Floor to multiple of 16 (FLUX latent grid). Min 512 prevents 0 after //16.
        width = max(512, width)
        height = max(512, height)
        actual_width = (width // 16) * 16
        actual_height = (height // 16) * 16

        target = max(actual_width, actual_height)
        prepared_sketch = resize_to_multiple_of_16(sketch_rgb, target)
        logger.info(f"Prepared sketch: {prepared_sketch.size}")

        use_sketch_reference = sketch_strength < 1.0

        if not prompt or prompt.strip() == "":
            prompt = generate_prompt(color, material, garment_type,
                                     use_sketch_reference=use_sketch_reference)

        logger.info(f"Prompt: {prompt[:120]}...")

        if seed is None:
            seed = torch.randint(0, 2**32, (1,)).item()
        generator = worker.create_generator(seed)
        logger.info(f"Seed: {seed}, GPU: {worker.device}")

        worker.empty_cache()

        with torch.inference_mode():
            if use_sketch_reference:
                if sketch_strength > 0.0:
                    white_bg = Image.new("RGB", prepared_sketch.size, (255, 255, 255))
                    blended_sketch = Image.blend(prepared_sketch, white_bg, alpha=sketch_strength)
                    logger.info(f"Sketch blended with white at alpha={sketch_strength}")
                else:
                    blended_sketch = prepared_sketch

                logger.info(f"Running inference (sketch reference, strength={sketch_strength})...")
                pipe_kwargs = dict(
                    prompt=prompt,
                    image=[blended_sketch],
                    num_inference_steps=num_steps,
                    height=actual_height,
                    width=actual_width,
                    guidance_scale=guidance_scale,
                    generator=generator,
                )
            else:
                logger.info("Running inference (text-to-image, no sketch reference)...")
                pipe_kwargs = dict(
                    prompt=prompt,
                    height=actual_height,
                    width=actual_width,
                    guidance_scale=guidance_scale,
                    num_inference_steps=num_steps,
                    generator=generator,
                )

            result = worker.pipe(**pipe_kwargs)

        display_image = result.images[0]

        if not check_image_not_blank(display_image):
            raise RuntimeError(
                "Display image generation produced a blank/white output. "
                "Aborting trellis pass to avoid generating 3D from empty input."
            )

        # Upload display image first so the UI can show it while TRELLIS generates
        display_s3_uri = upload_display_image_to_s3(display_image, request_id)

        worker.empty_cache()

        # V3 Albedo Bypass: forward display_image directly to TRELLIS instead
        # of running a flat-albedo 2nd FLUX pass. TRELLIS.2's SSL encoder
        # relies on micro-shadows / ambient occlusion for geometry inference,
        # and stripping lighting produced "plastic/cardboard" artefacts on
        # smooth fabrics. Also halves FLUX inference cost.
        trellis_image = display_image
        trellis_prompt = generate_trellis_prompt(
            color, material, garment_type,
        )
        logger.info("Trellis pass bypassed — forwarding display_image to 3D encoder")

        trellis_s3_uri = upload_image_to_s3(trellis_image, request_id, generate_video=generate_video)

        torch.cuda.synchronize(worker.device)
        worker.empty_cache()

        logger.info(f"SUCCESS: display={display_s3_uri}, trellis={trellis_s3_uri}, gpu={worker.gpu_id}")

        return {
            "image_s3_uri": display_s3_uri,
            "trellis_image_s3_uri": trellis_s3_uri,
            "request_id": request_id,
            "prompt": prompt,
            "trellis_prompt": trellis_prompt,
            "guidance_scale": guidance_scale,
            "num_steps": num_steps,
            "seed": seed,
            "width": actual_width,
            "height": actual_height,
            "background_removed": False,
            "model": "FLUX.2-klein-4B-distilled",
            "sketch_strength": sketch_strength,
            "mode": "image_editing" if use_sketch_reference else "text-to-image",
            "original_sketch_size": list(original_sketch_size),
            "trellis_generation_ok": True,
            "generate_video": generate_video,
            "gpu_id": worker.gpu_id,
        }

    except ValueError:
        raise
    except Exception as e:
        logger.error(f"FAILED: {str(e)}")
        logger.error(traceback.format_exc())
        raise


def predict_multi_display(
    gpu_pool,
    sketch_base64: str,
    variants: list,
    garment_type: str = "garment",
    seed: int = None,
    request_id: str = None,
    **kwargs,
) -> dict:
    """Generate display-only variant images in parallel across GPU workers.

    Each variant runs on its own GPU via the thread-safe GPUPool. No trellis
    pass — uploads only to DISPLAY_BUCKET. Returns all variant URIs in one
    result payload.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    logger.info(f"INFERENCE - MULTI-DISPLAY MODE ({len(variants)} variants, parallel GPU)")
    logger.info(f"Handler version: {HANDLER_VERSION}")

    num_steps = DEFAULT_STEPS
    guidance_scale = DEFAULT_GUIDANCE_SCALE

    if not request_id:
        request_id = str(uuid.uuid4())
    logger.info(f"Request ID: {request_id}")

    try:
        sketch_image = validate_sketch_base64(sketch_base64)
        original_sketch_size = sketch_image.size
        logger.info(f"Sketch size: {original_sketch_size}, format: {sketch_image.format}, mode: {sketch_image.mode}")

        sketch_rgb = sketch_image.convert("RGB")

        actual_width = DEFAULT_WIDTH
        actual_height = DEFAULT_HEIGHT
        target = max(actual_width, actual_height)
        prepared_sketch = resize_to_multiple_of_16(sketch_rgb, target)
        logger.info(f"Prepared sketch: {prepared_sketch.size}")

        if seed is None:
            seed = torch.randint(0, 2**32, (1,)).item()
        logger.info(f"Base seed: {seed}")

        def _generate_variant(i, variant):
            worker = gpu_pool.acquire(timeout=120)
            try:
                v_sketch_strength = clamp_sketch_strength(variant.get("sketch_strength", DEFAULT_SKETCH_STRENGTH))
                v_color = variant.get("color", "black")
                v_material = variant.get("material", "cotton")
                v_seed = variant.get("seed", (seed + i) % (2**32))

                logger.info(
                    f"Variant {i}: sketch_strength={v_sketch_strength}, "
                    f"color={v_color}, material={v_material}, seed={v_seed}, gpu={worker.gpu_id}"
                )

                use_sketch_reference = v_sketch_strength < 1.0
                prompt = generate_prompt(
                    v_color, v_material, garment_type,
                    use_sketch_reference=use_sketch_reference,
                    pattern=variant.get("pattern"),
                    pattern_detail=variant.get("pattern_detail"),
                    mood_prompt=variant.get("mood_prompt"),
                )

                generator = worker.create_generator(v_seed)
                worker.empty_cache()

                with torch.inference_mode():
                    if use_sketch_reference:
                        if v_sketch_strength > 0.0:
                            white_bg = Image.new("RGB", prepared_sketch.size, (255, 255, 255))
                            blended_sketch = Image.blend(prepared_sketch, white_bg, alpha=v_sketch_strength)
                        else:
                            blended_sketch = prepared_sketch

                        pipe_kwargs = dict(
                            prompt=prompt,
                            image=[blended_sketch],
                            num_inference_steps=num_steps,
                            height=actual_height,
                            width=actual_width,
                            guidance_scale=guidance_scale,
                            generator=generator,
                        )
                    else:
                        pipe_kwargs = dict(
                            prompt=prompt,
                            height=actual_height,
                            width=actual_width,
                            guidance_scale=guidance_scale,
                            num_inference_steps=num_steps,
                            generator=generator,
                        )

                    result = worker.pipe(**pipe_kwargs)

                display_image = result.images[0]

                if not check_image_not_blank(display_image):
                    logger.warning(f"Variant {i} produced a blank image, uploading anyway")

                variant_uri = upload_variant_display_to_s3(display_image, request_id, i)
                worker.empty_cache()
                logger.info(f"Variant {i} complete: {variant_uri} (gpu={worker.gpu_id})")

                return i, variant_uri, {
                    "index": i,
                    "sketch_strength": v_sketch_strength,
                    "color": v_color,
                    "material": v_material,
                    "seed": v_seed,
                    "prompt": prompt[:200],
                }
            finally:
                gpu_pool.release(worker)

        variant_uris = [None] * len(variants)
        variant_results = [None] * len(variants)

        with ThreadPoolExecutor(max_workers=len(variants)) as executor:
            futures = {
                executor.submit(_generate_variant, i, v): i
                for i, v in enumerate(variants)
            }
            for future in as_completed(futures):
                idx, uri, meta = future.result()
                variant_uris[idx] = uri
                variant_results[idx] = meta

        logger.info(f"MULTI-DISPLAY COMPLETE: {len(variant_uris)} variants (parallel GPU)")

        return {
            "mode": "multi_display",
            "variant_uris": variant_uris,
            "variants": variant_results,
            "request_id": request_id,
            "seed": seed,
            "garment_type": garment_type,
            "model": "FLUX.2-klein-4B-distilled",
            "original_sketch_size": list(original_sketch_size),
        }

    except ValueError:
        raise
    except Exception as e:
        logger.error(f"MULTI-DISPLAY FAILED: {str(e)}")
        logger.error(traceback.format_exc())
        raise

def predict_trellis_only(
    worker: GPUWorker,
    display_image_uri: str,
    color: str = "neutral",
    material: str = "fabric",
    garment_type: str = "garment",
    request_id: str = None,
    generate_video: bool = False,
    **kwargs,
) -> dict:
    """Skip FLUX.2 generation — forward an existing display image to TRELLIS.

    Used by finalize mode after multi_display: the display image already
    exists, so we upload it directly to TRELLIS_INPUT_BUCKET.
    """
    logger.info("INFERENCE - TRELLIS_ONLY MODE (skip FLUX.2 generation)")
    logger.info(f"Display image URI: {display_image_uri}")

    if not request_id:
        request_id = str(uuid.uuid4())

    try:
        uri_parts = display_image_uri.replace("s3://", "").split("/", 1)
        source_bucket = uri_parts[0]
        source_key = uri_parts[1]

        response = s3_client.get_object(Bucket=source_bucket, Key=source_key)
        display_image = Image.open(io.BytesIO(response["Body"].read())).convert("RGB")
        logger.info(f"Downloaded display image: {display_image.size} from s3://{source_bucket}/{source_key}")

        target = max(display_image.size)
        target = max(target, 1024)

        # Re-upload as the canonical display image for this job
        display_s3_uri = upload_display_image_to_s3(display_image, request_id)

        # V3 Albedo Bypass — see predict() for rationale.
        trellis_prompt = generate_trellis_prompt(
            color, material, garment_type,
        )
        logger.info("Trellis pass bypassed — forwarding display_image to 3D encoder")

        trellis_s3_uri = upload_image_to_s3(display_image, request_id, generate_video=generate_video)

        logger.info(f"SUCCESS: TRELLIS_ONLY: display={display_s3_uri}, trellis={trellis_s3_uri}")

        return {
            "image_s3_uri": display_s3_uri,
            "trellis_image_s3_uri": trellis_s3_uri,
            "request_id": request_id,
            "prompt": trellis_prompt,
            "trellis_prompt": trellis_prompt,
            "mode": "trellis_only",
            "trellis_generation_ok": True,
            "generate_video": generate_video,
        }

    except Exception as e:
        logger.warning(f"TRELLIS_ONLY FAILED: {str(e)}")
        logger.warning(traceback.format_exc())
        raise
