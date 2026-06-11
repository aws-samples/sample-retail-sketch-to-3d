"""
Triggered by S3 PUT on job metadata JSON files.
Reads job params, encodes the sketch, and invokes SageMaker async endpoint.
"""
import base64
import json
import logging
import random

import boto3
import os
import urllib.parse

from moodboard_presets import MOODBOARD_PRESETS, VALID_MOODBOARD_IDS
from rate_limiter import check_and_increment, RateLimitExceeded

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

s3_client = boto3.client('s3')
sagemaker_runtime = boto3.client('sagemaker-runtime')

SAGEMAKER_ENDPOINT = os.environ['SAGEMAKER_ENDPOINT']
ASYNC_BUCKET = os.environ['ASYNC_BUCKET']
CDK_BUCKET = os.environ.get('CDK_BUCKET', '')
DISPLAY_BUCKET = os.environ['DISPLAY_BUCKET']

VALID_GARMENT_TYPES = [
    'jacket', 'blazer', 'coat', 'shirt', 'blouse', 't-shirt', 'hoodie',
    'sweater', 'cardigan', 'vest', 'tank top', 'polo',
    'trench coat', 'parka', 'bomber jacket', 'leather jacket', 'denim jacket',
    'pants', 'jeans', 'shorts', 'skirt', 'trousers',
    'dress', 'maxi dress', 'mini dress', 'jumpsuit',
    'bag', 'handbag', 'tote bag', 'backpack', 'clutch', 'crossbody bag',
    'shoes', 'boots', 'sneakers', 'heels', 'sandals', 'loafers',
]

VALID_MODES = {'standard', 'multi_display', 'finalize'}

VALID_PATTERNS = [
    'None (solid)', 'Floral', 'Rose floral', 'Tropical floral',
    'Thin stripes', 'Wide stripes', 'Pinstripes', 'Plaid', 'Tartan',
    'Polka dots', 'Geometric', 'Leopard print', 'Zebra print',
    'Cow print', 'Snake print', 'Paisley', 'Houndstooth', 'Camouflage',
    'Abstract', 'Tie-dye', 'Lace', 'Embroidered', 'Gingham', 'Chevron', 'Argyle',
]

VALID_GENERATION_MODES = {'custom', 'moodboard'}


def build_variants_custom(color, material, pattern, pattern_detail, seed):
    """Build 5 variants with user's exact params, different seeds."""
    base_seed = seed if seed is not None else random.randint(0, 2**32 - 1)
    variants = []
    for i in range(5):
        v = {
            "sketch_strength": 0.40,
            "color": color,
            "material": material,
            "seed": (base_seed + i) % (2**32),
        }
        if pattern and pattern != 'None (solid)':
            v["pattern"] = pattern
            if pattern_detail:
                v["pattern_detail"] = pattern_detail
        variants.append(v)
    return variants


def build_variants_moodboard(moodboard_id, seed):
    """Build 5 variants from moodboard presets."""
    presets = MOODBOARD_PRESETS[moodboard_id]
    base_seed = seed if seed is not None else random.randint(0, 2**32 - 1)
    variants = []
    for i, preset in enumerate(presets):
        v = {
            "sketch_strength": 0.40,
            "color": preset["color"],
            "material": preset["material"],
            "seed": (base_seed + i) % (2**32),
            "mood_prompt": preset["moodPrompt"],
        }
        if preset["pattern"] and preset["pattern"] != 'None (solid)':
            v["pattern"] = preset["pattern"]
        variants.append(v)
    return variants

DEFAULT_GARMENT_TYPE = VALID_GARMENT_TYPES[0]


def validate_params(params):
    """Validate and sanitize job parameters. Returns a dict of validated values."""
    validated = {}

    garment_type = params.get('garmentType', DEFAULT_GARMENT_TYPE)
    if garment_type not in VALID_GARMENT_TYPES:
        logger.warning("Invalid garmentType %s, defaulting to %s", garment_type, DEFAULT_GARMENT_TYPE)
        garment_type = DEFAULT_GARMENT_TYPE
    validated['garmentType'] = garment_type

    color = params.get('color', 'black')
    if not isinstance(color, str) or not color.strip():
        logger.warning("Invalid color value %r, defaulting to 'black'", color)
        color = 'black'
    elif len(color) > 50:
        logger.warning("Color value too long (%d chars), truncating to 50", len(color))
        color = color[:50]
    validated['color'] = color

    material = params.get('material', 'cotton')
    if not isinstance(material, str) or not material.strip():
        logger.warning("Invalid material value %r, defaulting to 'cotton'", material)
        material = 'cotton'
    elif len(material) > 50:
        logger.warning("Material value too long (%d chars), truncating to 50", len(material))
        material = material[:50]
    validated['material'] = material

    sketch_strength = params.get('sketchStrength', 0.5)
    try:
        sketch_strength = float(sketch_strength)
        if sketch_strength < 0.0:
            logger.warning("sketchStrength %s below 0.0, clamping to 0.0", sketch_strength)
            sketch_strength = 0.0
        elif sketch_strength > 1.0:
            logger.warning("sketchStrength %s above 1.0, clamping to 1.0", sketch_strength)
            sketch_strength = 1.0
    except (TypeError, ValueError):
        logger.warning("Invalid sketchStrength %r, defaulting to 0.5", sketch_strength)
        sketch_strength = 0.5
    validated['sketchStrength'] = sketch_strength

    seed = params.get('seed')
    if seed is not None:
        try:
            seed = int(seed)
            if seed < 0:
                logger.warning("Negative seed %d, using abs value %d", seed, abs(seed))
                seed = abs(seed)
        except (TypeError, ValueError):
            logger.warning("Invalid seed %r, defaulting to random", seed)
            seed = random.randint(0, 2**32 - 1)
    validated['seed'] = seed

    mode = params.get('mode', 'standard')
    if mode not in VALID_MODES:
        logger.warning("Invalid mode %r, defaulting to 'standard'", mode)
        mode = 'standard'
    validated['mode'] = mode

    # selectedVariant must be in [0, 4] — multi_display always emits 5 variants
    selected_variant = params.get('selectedVariant')
    if selected_variant is not None:
        try:
            selected_variant = int(selected_variant)
            if selected_variant < 0 or selected_variant > 4:
                logger.warning("selectedVariant %d out of range [0-4], clamping", selected_variant)
                selected_variant = max(0, min(4, selected_variant))
        except (TypeError, ValueError):
            logger.warning("Invalid selectedVariant %r, ignoring", selected_variant)
            selected_variant = None
    validated['selectedVariant'] = selected_variant

    pattern = params.get('pattern', 'None (solid)')
    if not isinstance(pattern, str) or pattern not in VALID_PATTERNS:
        logger.warning("Invalid pattern %r, defaulting to 'None (solid)'", pattern)
        pattern = 'None (solid)'
    validated['pattern'] = pattern

    pattern_detail = params.get('patternDetail', '')
    if not isinstance(pattern_detail, str):
        logger.warning("Invalid patternDetail %r, defaulting to ''", pattern_detail)
        pattern_detail = ''
    elif len(pattern_detail) > 120:
        logger.warning("patternDetail too long (%d chars), truncating to 120", len(pattern_detail))
        pattern_detail = pattern_detail[:120]
    validated['patternDetail'] = pattern_detail

    generation_mode = params.get('generationMode', 'custom')
    if generation_mode not in VALID_GENERATION_MODES:
        logger.warning("Invalid generationMode %r, defaulting to 'custom'", generation_mode)
        generation_mode = 'custom'
    validated['generationMode'] = generation_mode

    moodboard_id = params.get('moodboardId')
    if generation_mode == 'moodboard':
        if not isinstance(moodboard_id, str) or moodboard_id not in VALID_MOODBOARD_IDS:
            logger.warning("Invalid moodboardId %r, falling back to custom mode", moodboard_id)
            generation_mode = 'custom'
            validated['generationMode'] = 'custom'
            moodboard_id = None
    else:
        moodboard_id = None
    validated['moodboardId'] = moodboard_id

    return validated


def handler(event, context):
    """Process S3 PUT events for users/{identityId}/jobs/{jobId}.json files."""
    errors = []

    for record in event['Records']:
        try:
            bucket = record['s3']['bucket']['name']
            key = urllib.parse.unquote_plus(record['s3']['object']['key'])

            logger.info("Processing: s3://%s/%s", bucket, key)

            if not key.endswith('.json') or '/jobs/' not in key:
                logger.info("Skipping non-job file: %s", key)
                continue

            # Path shape: [public/]users/{identityId}/jobs/{jobId}[-finalize].json
            parts = key.split('/')
            if parts[0] == 'public':
                if len(parts) < 5:
                    logger.warning("Unexpected path structure (too few segments for public/ path): %s", key)
                    continue
                identity_id = parts[2]
                raw_filename = parts[4].replace('.json', '')
                job_id = raw_filename.replace('-finalize', '')
                sketch_key = f"public/users/{identity_id}/sketches/{job_id}.png"
            else:
                if len(parts) < 4:
                    logger.warning("Unexpected path structure (too few segments): %s", key)
                    continue
                identity_id = parts[1]
                raw_filename = parts[3].replace('.json', '')
                job_id = raw_filename.replace('-finalize', '')
                sketch_key = f"users/{identity_id}/sketches/{job_id}.png"

            response = s3_client.get_object(Bucket=bucket, Key=key)
            job_metadata = json.loads(response['Body'].read().decode('utf-8'))

            params = job_metadata.get('params', {})
            validated = validate_params(params)

            mode = validated['mode']

            # finalize mode reuses an existing image and is exempt from the daily quota
            if mode != 'finalize':
                try:
                    check_and_increment(identity_id)
                except RateLimitExceeded as e:
                    logger.warning("Rate limit exceeded: %s", e)
                    raise ValueError(str(e))

            sketch_base64 = None
            if mode != 'finalize':
                MAX_SKETCH_BYTES = 60 * 1024 * 1024  # 60 MB
                sketch_head = s3_client.head_object(Bucket=bucket, Key=sketch_key)
                sketch_size = sketch_head['ContentLength']
                if sketch_size > MAX_SKETCH_BYTES:
                    size_mb = sketch_size / (1024 * 1024)
                    raise ValueError(f"Sketch file too large: {size_mb:.1f}MB (max 60MB)")

                sketch_response = s3_client.get_object(Bucket=bucket, Key=sketch_key)
                sketch_bytes = sketch_response['Body'].read()
                sketch_base64 = base64.b64encode(sketch_bytes).decode('utf-8')

            if mode == 'multi_display':
                generation_mode = validated.get('generationMode', 'custom')
                if generation_mode == 'moodboard' and validated.get('moodboardId'):
                    variants = build_variants_moodboard(
                        validated['moodboardId'], validated['seed'],
                    )
                else:
                    variants = build_variants_custom(
                        validated['color'], validated['material'],
                        validated.get('pattern', 'None (solid)'),
                        validated.get('patternDetail', ''),
                        validated['seed'],
                    )
                sagemaker_payload = {
                    'sketch': sketch_base64,
                    'request_id': job_id,
                    'garment_type': validated['garmentType'],
                    'seed': validated['seed'],
                    'mode': 'multi_display',
                    'variants': variants,
                    'width': 1024,
                    'height': 1024,
                }
            elif mode == 'finalize':
                # trellis_only skips FLUX.2 re-generation: FLUX forwards the existing
                # display image straight to TRELLIS_INPUT_BUCKET (V3 albedo bypass).
                selected_variant = validated.get('selectedVariant')
                display_s3_uri = f"s3://{DISPLAY_BUCKET}/{job_id}_v{selected_variant}.png"

                sagemaker_payload = {
                    'request_id': job_id,
                    'garment_type': validated['garmentType'],
                    'color': validated['color'],
                    'material': validated['material'],
                    'seed': validated['seed'],
                    'generate_video': params.get('generateVideo', False),
                    'mode': 'trellis_only',
                    'display_image_uri': display_s3_uri,
                    'width': 1024,
                    'height': 1024,
                }
            else:
                sagemaker_payload = {
                    'sketch': sketch_base64,
                    'request_id': job_id,
                    'garment_type': validated['garmentType'],
                    'color': validated['color'],
                    'material': validated['material'],
                    'sketch_strength': validated['sketchStrength'],
                    'seed': validated['seed'],
                    'generate_video': params.get('generateVideo', False),
                    'sketch_description': params.get('sketchDescription', None),
                    'width': 1024,
                    'height': 1024,
                }

            # finalize uses a distinct input key so it can't collide with multi_display
            if mode == 'finalize':
                input_key = f"async-inputs/{job_id}-finalize.json"
            else:
                input_key = f"async-inputs/{job_id}.json"
            s3_client.put_object(
                Bucket=ASYNC_BUCKET,
                Key=input_key,
                Body=json.dumps(sagemaker_payload),
                ContentType='application/json'
            )

            input_location = f"s3://{ASYNC_BUCKET}/{input_key}"

            response = sagemaker_runtime.invoke_endpoint_async(
                EndpointName=SAGEMAKER_ENDPOINT,
                InputLocation=input_location,
                InvocationTimeoutSeconds=3600,
                ContentType='application/json',
            )

            output_location = response.get('OutputLocation', '')
            logger.info("SageMaker job started. Output: %s", output_location)

            # Status updates go through DynamoDB/AppSync — writing back to the
            # source .json would re-trigger this Lambda in an infinite loop.

            # PublishUpdate reads this metadata to resolve jobId/identityId from the .out file
            if CDK_BUCKET:
                cdk_metadata = {
                    'jobId': job_id,
                    'identityId': identity_id,
                    'outputLocation': output_location,
                    'params': params,
                    'mode': mode,
                    'status': 'processing',
                    'createdAt': job_metadata.get('createdAt'),
                }
                if mode == 'multi_display':
                    cdk_metadata['variants'] = variants
                # finalize keeps a distinct metadata key so it can't overwrite Phase 1
                if mode == 'finalize':
                    metadata_suffix = f"{job_id}-finalize"
                else:
                    metadata_suffix = job_id
                s3_client.put_object(
                    Bucket=CDK_BUCKET,
                    Key=f"async-metadata/{metadata_suffix}.json",
                    Body=json.dumps(cdk_metadata),
                    ContentType='application/json'
                )
                logger.info("Metadata written to s3://%s/async-metadata/%s.json", CDK_BUCKET, metadata_suffix)

        except Exception as e:
            logger.error("Error processing record: %s", str(e))
            errors.append(e)

    if errors:
        raise RuntimeError(f"{len(errors)} record(s) failed processing") from errors[0]

    return {
        'statusCode': 200,
        'body': json.dumps({'status': 'ok'})
    }
