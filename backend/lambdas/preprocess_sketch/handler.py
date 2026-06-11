"""
Preprocessing Lambda for phone sketch capture.

Triggered by S3 event on raw-captures/ prefix. Downloads the raw camera
image, cleans the sketch with Pillow (grayscale, threshold, whitespace crop),
uploads the result to the user uploads bucket, and notifies the frontend
via AppSync.
"""
import io
import json
import logging
import os
import time
from urllib.parse import unquote_plus

import boto3
import cv2
import numpy as np
from PIL import Image, ImageChops, ImageFilter, ImageOps
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

SESSIONS_TABLE = os.environ.get("SESSIONS_TABLE", "")
USER_UPLOADS_BUCKET = os.environ.get("USER_UPLOADS_BUCKET", "")
RAW_CAPTURES_BUCKET = os.environ.get("RAW_CAPTURES_BUCKET", "")
APPSYNC_API_URL = os.environ.get("APPSYNC_API_URL", "")
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")

boto_session = boto3.Session()
s3_client = boto3.client("s3")
dynamodb = boto3.resource("dynamodb")


def handler(event, context):
    """Process S3 events for raw sketch captures."""
    for record in event.get("Records", []):
        s3_info = record.get("s3", {})
        bucket = s3_info.get("bucket", {}).get("name", "")
        key = unquote_plus(s3_info.get("object", {}).get("key", ""))

        if not key.startswith("raw-captures/"):
            logger.info(f"Skipping key outside raw-captures/: {key}")
            continue

        # Key shape: raw-captures/{sessionId}.png
        filename = key[len("raw-captures/"):]
        if not filename.endswith(".png"):
            logger.info(f"Skipping non-PNG key: {key}")
            continue

        session_id = filename[:-4]
        logger.info(f"Processing capture for session {session_id}")

        try:
            _process_capture(bucket, key, session_id)
        except Exception as e:
            logger.warning(f"Failed to process session {session_id}: {e}")
            _update_session_status(session_id, "FAILED", error_message=str(e))
            raise

    return {"statusCode": 200}


def _process_capture(bucket, key, session_id):
    """Download raw image, clean it, upload result, and notify."""
    table = dynamodb.Table(SESSIONS_TABLE)
    response = table.get_item(Key={"sessionId": session_id})
    item = response.get("Item")
    if not item:
        raise ValueError(f"Session {session_id} not found in DynamoDB")

    identity_id = item["identityId"]

    head = s3_client.head_object(Bucket=bucket, Key=key)
    file_size = head['ContentLength']
    MAX_SKETCH_BYTES = 20 * 1024 * 1024  # 20MB
    if file_size > MAX_SKETCH_BYTES:
        logger.error("Sketch too large: %d bytes (max %d)", file_size, MAX_SKETCH_BYTES)
        raise ValueError(f"Sketch file too large: {file_size} bytes")

    raw_obj = s3_client.get_object(Bucket=bucket, Key=key)
    raw_bytes = raw_obj["Body"].read()

    _validate_image(raw_bytes)

    cleaned_bytes = _clean_sketch(raw_bytes)

    dest_key = f"public/users/{identity_id}/sketches/{session_id}.png"
    s3_client.put_object(
        Bucket=USER_UPLOADS_BUCKET,
        Key=dest_key,
        Body=cleaned_bytes,
        ContentType="image/png",
    )
    logger.info(f"Uploaded cleaned sketch to s3://{USER_UPLOADS_BUCKET}/{dest_key}")

    s3_client.delete_object(Bucket=bucket, Key=key)
    logger.info(f"Deleted raw capture s3://{bucket}/{key}")

    _update_session_status(session_id, "COMPLETED", s3_key=dest_key)

    _notify_capture_completed(session_id, dest_key)


MAX_DIMENSION = 1600          # Downscale large phone photos before processing
THRESHOLD_OFFSETS = [15, 10, 22]  # Try original first, then lighter, then darker
MAX_BLACK_RATIO = 0.70         # Permissive — a dense sketch is legitimate
MIN_BLACK_RATIO = 0.0008       # Permissive — a single-line sketch is legitimate
CROP_PADDING = 0.05            # 5% whitespace padding around detected content

PNG_MAGIC = b'\x89PNG\r\n\x1a\n'
JPEG_MAGIC = b'\xff\xd8\xff'


def _validate_image(raw_bytes):
    """Validate that raw bytes are a legitimate image before processing.

    Checks:
      1. Magic bytes match PNG or JPEG signature
      2. Pillow can open and verify the file structure (no pixel decoding)

    Raises ValueError if the file is not a valid image.
    """
    if len(raw_bytes) < 8:
        raise ValueError("File too small to be a valid image")

    if not (raw_bytes[:8] == PNG_MAGIC or raw_bytes[:3] == JPEG_MAGIC):
        logger.error("Invalid image magic bytes: %s", raw_bytes[:8].hex())
        raise ValueError("File is not a valid PNG or JPEG image (bad magic bytes)")

    # Structural validation via Pillow — verify() checks headers without
    # decoding pixel data, catching truncated/corrupted files cheaply.
    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img.verify()
    except Exception as e:
        logger.warning("Image verification failed: %s", e)
        raise ValueError(f"File failed image integrity check: {e}")

    logger.info("Image validation passed: format=%s", img.format)


def _clean_sketch(raw_bytes):
    """Clean a raw phone photo of a sketch and return a white-background PNG.

    Pipeline (each step degrades gracefully if the previous produced poor
    output — the goal is robustness across lighting, angle, paper color):

      1. Decode + EXIF-orient + downscale (phones ship huge, rotated images)
      2. Perspective-correct: detect the paper quadrilateral and warp it flat
      3. Autocontrast the grayscale so off-white paper maps to true white
      4. Adaptive local-mean threshold with retry on dark/empty outputs
      5. Light morphology open+close to kill speckle and fuse broken lines
      6. Crop to bounding box of content with 5% padding

    Never raises on recoverable failures — falls back to the previous step's
    output so a user always gets *something* back. Only raises on truly
    unreadable input.
    """
    img = Image.open(io.BytesIO(raw_bytes))
    img = ImageOps.exif_transpose(img)  # phone photos carry rotation in EXIF
    img = _downscale(img, MAX_DIMENSION)

    # Step 1 — perspective correction. On failure we keep the original.
    try:
        img = _correct_perspective(img)
    except Exception as e:
        logger.info(f"Perspective correction skipped: {e}")

    gray = img.convert("L")

    # Step 2 — gentle autocontrast so off-white paper maps closer to true
    # white. `cutoff=(0.5, 1)` is very conservative — only the extreme top
    # 1% (paper highlights) and bottom 0.5% (deepest pencil) are clipped,
    # preserving every mid-tone that makes up the actual sketch.
    gray = ImageOps.autocontrast(gray, cutoff=(0.5, 1))

    # Step 3 — adaptive threshold with retry. Alternate offsets only kick in
    # if the default produced an obviously broken output (empty or saturated).
    thresh = _adaptive_threshold(gray)

    # Morphology (MinFilter+MaxFilter) is intentionally NOT applied here —
    # on thin pencil strokes it fractures the line and the downstream FLUX
    # conditioning suffers. Speckle removal is better handled by the
    # threshold's local-mean offset which already blankets light noise.

    # Step 4 — crop to content bounding box with padding.
    thresh = _crop_to_content(thresh)

    buf = io.BytesIO()
    thresh.save(buf, format="PNG")
    return buf.getvalue()


def _downscale(img, max_dim):
    """Shrink an image so neither side exceeds max_dim. Preserves aspect."""
    w, h = img.size
    m = max(w, h)
    if m <= max_dim:
        return img
    scale = max_dim / m
    return img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)


def _correct_perspective(pil_img):
    """Detect the paper quadrilateral and warp it to a flat rectangle.

    Uses OpenCV contour detection on an edge map. If no convincing quadrilateral
    is found (sketch on a cluttered table, paper partly out of frame) we raise
    and the caller keeps the non-warped image.
    """
    arr = np.array(pil_img.convert("RGB"))
    h, w = arr.shape[:2]

    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    # Blur reduces pencil-stroke noise so only paper edges survive
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 60, 180)
    # Dilate edges so the paper rectangle closes even with broken segments
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=1)

    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise RuntimeError("no contours found")

    image_area = w * h
    # Sort by area descending, inspect the top few for a 4-vertex convex
    # polygon that covers 25-99% of the frame. 25% filters out small receipts;
    # 99% rejects the outer image border itself.
    candidates = sorted(contours, key=cv2.contourArea, reverse=True)[:5]
    for c in candidates:
        area = cv2.contourArea(c)
        if area < 0.25 * image_area or area > 0.99 * image_area:
            continue
        peri = cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, 0.02 * peri, True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue
        pts = approx.reshape(4, 2).astype(np.float32)
        warped = _warp_quad(arr, pts)
        return Image.fromarray(warped)

    raise RuntimeError("no paper quadrilateral detected")


def _warp_quad(arr, pts):
    """Warp a 4-point quadrilateral to a flat rectangle."""
    # Order corners tl, tr, br, bl so the homography is consistent
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).flatten()
    tl = pts[np.argmin(s)]
    br = pts[np.argmax(s)]
    tr = pts[np.argmin(d)]
    bl = pts[np.argmax(d)]
    ordered = np.array([tl, tr, br, bl], dtype=np.float32)

    # Output size uses the longer of the two parallel edges for each dimension
    width = int(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
    height = int(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
    width = max(width, 64)
    height = max(height, 64)
    dst = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], dtype=np.float32)

    matrix = cv2.getPerspectiveTransform(ordered, dst)
    return cv2.warpPerspective(arr, matrix, (width, height))


def _adaptive_threshold(gray):
    """Local-mean threshold with retry on over/under-capture.

    Tries progressively more lenient offsets. Returns the first one whose
    black pixel ratio falls in [MIN_BLACK_RATIO, MAX_BLACK_RATIO]. If none
    fits we still return the last attempt rather than fail.
    """
    blurred = gray.filter(ImageFilter.BoxBlur(15))
    best = None
    for offset in THRESHOLD_OFFSETS:
        diff = ImageChops.subtract(blurred, gray)
        t = diff.point(lambda p, o=offset: 0 if p > o else 255)
        arr = np.array(t)
        ratio = 1.0 - (arr.sum() / (arr.size * 255.0))  # fraction of black
        logger.info(f"threshold offset={offset}, black_ratio={ratio:.3f}")
        if MIN_BLACK_RATIO <= ratio <= MAX_BLACK_RATIO:
            return t
        best = t
    return best


def _crop_to_content(thresh):
    """Crop to bounding box of black pixels with 5% padding."""
    bbox = thresh.getbbox()
    if not bbox:
        return thresh
    w, h = thresh.size
    # getbbox on an L image returns the bbox of non-zero pixels. Our content
    # (sketch) is black (0) on white (255), so we invert first.
    inv = ImageOps.invert(thresh)
    bbox = inv.getbbox()
    if not bbox:
        return thresh
    x1, y1, x2, y2 = bbox
    cw, ch = x2 - x1, y2 - y1
    pad_x = int(cw * CROP_PADDING)
    pad_y = int(ch * CROP_PADDING)
    return thresh.crop((
        max(0, x1 - pad_x),
        max(0, y1 - pad_y),
        min(w, x2 + pad_x),
        min(h, y2 + pad_y),
    ))


def _update_session_status(session_id, status, s3_key=None, error_message=None):
    """Update the session record in DynamoDB."""
    table = dynamodb.Table(SESSIONS_TABLE)

    update_expr = "SET #st = :status, updatedAt = :now"
    expr_names = {"#st": "status"}
    expr_values = {":status": status, ":now": int(time.time())}

    if s3_key:
        update_expr += ", s3Key = :s3Key"
        expr_values[":s3Key"] = s3_key

    if error_message:
        update_expr += ", errorMessage = :err"
        expr_values[":err"] = error_message

    table.update_item(
        Key={"sessionId": session_id},
        UpdateExpression=update_expr,
        ExpressionAttributeNames=expr_names,
        ExpressionAttributeValues=expr_values,
    )
    logger.info(f"Updated session {session_id} status to {status}")


def _notify_capture_completed(session_id, s3_key):
    """Call AppSync captureCompleted mutation."""
    mutation = """
    mutation CaptureCompleted($sessionId: ID!, $s3Key: String!) {
        captureCompleted(sessionId: $sessionId, s3Key: $s3Key) {
            sessionId
            s3Key
        }
    }
    """
    variables = {"sessionId": session_id, "s3Key": s3_key}
    call_appsync(mutation, variables)


def call_appsync(query, variables):
    """Call AppSync GraphQL API with IAM auth (SigV4)."""
    last_exception = None
    delays = [1, 2, 4]

    for attempt in range(3):
        try:
            credentials = boto_session.get_credentials()

            headers = {"Content-Type": "application/json"}
            body = json.dumps({"query": query, "variables": variables})

            request = AWSRequest(
                method="POST",
                url=APPSYNC_API_URL,
                data=body,
                headers=headers,
            )

            SigV4Auth(credentials, "appsync", AWS_REGION).add_auth(request)

            req = Request(
                APPSYNC_API_URL,
                data=body.encode("utf-8"),
                headers=dict(request.headers),
                method="POST",
            )

            with urlopen(req, timeout=10) as response:
                result = json.loads(response.read().decode("utf-8"))
                if "errors" in result:
                    logger.warning(f"GraphQL errors: {result['errors']}")
                logger.info(f"AppSync response: {result}")
                return result

        except Exception as e:
            last_exception = e
            if attempt < 2:
                logger.warning(
                    f"call_appsync attempt {attempt + 1} failed: {e}, "
                    f"retrying in {delays[attempt]}s"
                )
                time.sleep(delays[attempt])
            else:
                logger.error(f"call_appsync failed after 3 attempts: {e}")

    raise last_exception
