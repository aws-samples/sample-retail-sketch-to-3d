"""Analyze a sketch image using Bedrock Claude Haiku.

Returns detected garment type and a description of visible details.
Called by AppSync analyzeSketch mutation.
"""
import json
import logging
import os

import boto3
from botocore.config import Config

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Cross-region inference profile. The "us." prefix is region-locked to US;
# for eu-* deploy, override via BEDROCK_MODEL_ID env var with eu.anthropic.* etc.
BEDROCK_MODEL_ID = os.environ.get(
    "BEDROCK_MODEL_ID",
    "us.anthropic.claude-haiku-4-5-20251001-v1:0",
)

bedrock_client = boto3.client(
    'bedrock-runtime',
    config=Config(read_timeout=5, connect_timeout=2, retries={'max_attempts': 1})
)

VALID_GARMENT_TYPES = [
    'jacket', 'blazer', 'coat', 'shirt', 'blouse', 't-shirt', 'hoodie',
    'sweater', 'cardigan', 'vest', 'tank top', 'polo',
    'trench coat', 'parka', 'bomber jacket', 'leather jacket', 'denim jacket',
    'pants', 'jeans', 'shorts', 'skirt', 'trousers',
    'dress', 'maxi dress', 'mini dress', 'jumpsuit',
    'bag', 'handbag', 'tote bag', 'backpack', 'clutch', 'crossbody bag',
    'shoes', 'boots', 'sneakers', 'heels', 'sandals', 'loafers',
]

FALLBACK = {'detectedType': None, 'confidence': 0, 'description': None}

ANALYSIS_PROMPT = f"""Analyze this sketch of a clothing item or accessory.

1. Classify the garment type. Choose exactly one from this list:
{json.dumps(VALID_GARMENT_TYPES)}

2. Describe visible details in the sketch: logos, text, patterns, neckline shape, sleeve length, symmetry/asymmetry, fit, structural elements (pockets, zippers, collars, buttons, hoods).

Respond with ONLY valid JSON (no markdown):
{{"garment_type": "one from the list above", "confidence": 0.0-1.0, "description": "brief description of visible details"}}"""


def _detect_media_type(image_base64: str) -> str:
    """Detect image media type from base64-encoded magic bytes."""
    import base64
    header = base64.b64decode(image_base64[:32])
    if header[:8] == b'\x89PNG\r\n\x1a\n':
        return 'image/png'
    if header[:3] == b'\xff\xd8\xff':
        return 'image/jpeg'
    if header[:4] == b'RIFF' and header[8:12] == b'WEBP':
        return 'image/webp'
    if header[:3] == b'GIF':
        return 'image/gif'
    return 'image/jpeg'  # default — phone captures are overwhelmingly JPEG


def analyze_with_bedrock(client, image_base64):
    """Call Bedrock Claude Haiku 4.5 to analyze a sketch image.

    Returns dict with keys: detectedType, confidence, description.
    On any error, returns FALLBACK.
    """
    try:
        media_type = _detect_media_type(image_base64)
        logger.info("Detected media type: %s", media_type)

        response = client.invoke_model(
            modelId=BEDROCK_MODEL_ID,
            contentType='application/json',
            accept='application/json',
            body=json.dumps({
                'anthropic_version': 'bedrock-2023-05-31',
                'max_tokens': 300,
                'messages': [{
                    'role': 'user',
                    'content': [
                        {
                            'type': 'image',
                            'source': {
                                'type': 'base64',
                                'media_type': media_type,
                                'data': image_base64,
                            }
                        },
                        {
                            'type': 'text',
                            'text': ANALYSIS_PROMPT,
                        }
                    ]
                }]
            })
        )

        body = json.loads(response['body'].read())
        text = body['content'][0]['text']
        logger.info("Bedrock raw response: %s", text[:500])

        # Model occasionally wraps JSON in markdown fences or commentary
        import re
        json_match = re.search(r'\{[^{}]*\}', text)
        if not json_match:
            logger.warning("No JSON object found in Bedrock response")
            return FALLBACK
        parsed = json.loads(json_match.group())

        garment_type = parsed.get('garment_type')
        confidence = float(parsed.get('confidence', 0))
        description = parsed.get('description')

        if garment_type not in VALID_GARMENT_TYPES:
            logger.warning("Bedrock returned invalid garment type: %s", garment_type)
            return FALLBACK

        if description and len(description) > 150:
            description = description[:150]

        return {
            'detectedType': garment_type,
            'confidence': confidence,
            'description': description,
        }

    except Exception:
        logger.exception("Bedrock analysis failed")
        return FALLBACK


def handler(event, context):
    """AppSync Lambda resolver for analyzeSketch mutation."""
    arguments = event.get('arguments', {})
    image_base64 = arguments.get('imageBase64')

    if not image_base64:
        logger.warning("No imageBase64 provided")
        return FALLBACK

    logger.info("Analyzing sketch (%d chars base64)", len(image_base64))
    result = analyze_with_bedrock(bedrock_client, image_base64)
    logger.info("Analysis result: type=%s confidence=%s", result['detectedType'], result['confidence'])

    return result
