"""
Processes S3 events for display images, SageMaker outputs, 3D models, and videos.
Copies assets to user buckets and updates DynamoDB job records.
"""
import json
import logging
import os
from datetime import datetime, timezone
from urllib.parse import unquote_plus

import boto3
from boto3.dynamodb.conditions import Key

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

JOBS_TABLE = os.environ["JOBS_TABLE"]
CDK_BUCKET = os.environ.get("CDK_BUCKET", "")
MODELS_BUCKET = os.environ["MODELS_BUCKET"]
USER_BUCKET = os.environ["USER_BUCKET"]
USER_POOL_ID = os.environ.get("COGNITO_USER_POOL_ID", "")

dynamodb = boto3.resource("dynamodb")
s3_client = boto3.client("s3")
sns_client = boto3.client("sns")
cognito_idp = boto3.client("cognito-idp")


def handler(event, context):
    """Route S3 events by file extension to the appropriate handler."""
    failures = []
    processed = 0

    for record in event["Records"]:
        try:
            bucket = record["s3"]["bucket"]["name"]
            key = unquote_plus(record["s3"]["object"]["key"])

            logger.info("Processing: s3://%s/%s", bucket, key)

            if key.endswith(".out"):
                handle_image_ready(bucket, key)
            elif key.endswith(".glb"):
                handle_model_ready(bucket, key)
            elif key.endswith(".mp4"):
                handle_video_ready(bucket, key)
            elif key.endswith("_display.png"):
                handle_display_image_ready(bucket, key)
            else:
                logger.info("Skipping unsupported file: %s", key)

            processed += 1

        except Exception as e:
            logger.error("Error processing record: %s", str(e), exc_info=True)
            failures.append(str(e))

    if failures:
        raise RuntimeError(
            f"{len(failures)} record(s) failed out of {processed + len(failures)}: "
            + "; ".join(failures)
        )

    return {"statusCode": 200, "processed": processed}


def handle_image_ready(bucket, key):
    """Handle SageMaker .out file - image is ready, or inference failed."""
    # SageMaker writes failed async outputs under async-inference/failure/
    is_failure = "/failure/" in key

    response = s3_client.get_object(Bucket=bucket, Key=key)
    raw_body = response["Body"].read().decode("utf-8")

    if is_failure:
        return handle_inference_failure(bucket, key, raw_body)

    result = json.loads(raw_body)

    result_mode = result.get("mode", "standard")
    if result_mode == "multi_display":
        return handle_multi_display_result(result, bucket, key)

    image_s3_uri = result.get("image_s3_uri", "")

    candidate_job_id = result.get("request_id", key.split("/")[-1].replace(".out", ""))
    job_metadata = find_job_metadata_by_id(candidate_job_id)

    job_id = job_metadata.get("jobId") if job_metadata else None
    identity_id = job_metadata.get("identityId") if job_metadata else None

    if not job_id:
        job_id = candidate_job_id
        logger.warning("Could not find jobId in metadata, using fallback: %s", job_id)
    else:
        logger.info("Found jobId from metadata: %s, identityId: %s", job_id, identity_id)

    image_key = None
    private_image_key = None
    if image_s3_uri and identity_id:
        source_bucket, source_key = parse_s3_uri(image_s3_uri)
        if source_bucket and source_key:
            image_filename = source_key.split("/")[-1]
            dest_path = f"public/users/{identity_id}/outputs/{image_filename}"
            # Amplify getUrl() prepends "public/" itself, so the stored key omits it
            private_image_key = f"users/{identity_id}/outputs/{image_filename}"

            try:
                s3_client.copy_object(
                    CopySource={"Bucket": source_bucket, "Key": source_key},
                    Bucket=USER_BUCKET,
                    Key=dest_path
                )
                logger.info("Copied image to %s/%s", USER_BUCKET, dest_path)
            except Exception as e:
                logger.error("Error copying image: %s", e)
                private_image_key = None

            image_key = source_key

    # imageKey is the GSI used to match this job when the .glb later arrives
    trellis_s3_uri = result.get("trellis_image_s3_uri", "")
    if trellis_s3_uri:
        _, trellis_key = parse_s3_uri(trellis_s3_uri)
        image_key_name = trellis_key.split("/")[-1].replace(".png", "") if trellis_key else None
    else:
        image_key_name = image_key.split("/")[-1].replace("_display.png", "").replace(".png", "") if image_key else None
    logger.debug("image_s3_uri=%s, trellis_s3_uri=%s, image_key=%s, image_key_name=%s", image_s3_uri, trellis_s3_uri, image_key, image_key_name)

    table = dynamodb.Table(JOBS_TABLE)

    update_expr = "SET #status = :status, imageUrl = :imageUrl, metadata = :metadata, updatedAt = :updatedAt"
    expr_values = {
        ":status": "COMPLETED",
        ":imageUrl": private_image_key,
        ":metadata": json.dumps(result) if result else "{}",
        ":updatedAt": get_iso_timestamp(),
    }
    expr_names = {"#status": "status"}

    if image_key_name:
        update_expr += ", imageKey = :imageKey"
        expr_values[":imageKey"] = image_key_name

    if private_image_key:
        update_expr += ", imageS3Key = :imageS3Key"
        expr_values[":imageS3Key"] = private_image_key

    logger.debug("Updating DynamoDB - jobId=%s, imageUrl=%s", job_id, private_image_key)

    table.update_item(
        Key={"jobId": job_id},
        UpdateExpression=update_expr,
        ExpressionAttributeValues=expr_values,
        ExpressionAttributeNames=expr_names,
    )

    logger.info("Updated DynamoDB for job: %s", job_id)
    return {"statusCode": 200}


def handle_inference_failure(bucket, key, raw_body):
    """Mark job as FAILED in DynamoDB from a SageMaker failure .out file."""
    logger.error("SageMaker inference FAILED: s3://%s/%s", bucket, key)

    error_message = "SageMaker inference failed"
    try:
        failure_info = json.loads(raw_body)
        error_message = failure_info.get("error", failure_info.get("message", raw_body[:500]))
    except (json.JSONDecodeError, TypeError):
        error_message = raw_body[:500] if raw_body else error_message

    candidate_job_id = key.split("/")[-1].replace(".out", "")
    job_metadata = find_job_metadata_by_id(candidate_job_id)

    job_id = job_metadata.get("jobId") if job_metadata else None

    if not job_id:
        job_id = candidate_job_id
        logger.warning("Could not find jobId in metadata, using fallback: %s", job_id)
    else:
        logger.info("Found jobId from metadata: %s", job_id)

    import time as _time
    ttl_ts = int(_time.time()) + 86400  # mirror successful-job TTL so failed records are pruned together

    table = dynamodb.Table(JOBS_TABLE)
    table.update_item(
        Key={"jobId": job_id},
        UpdateExpression="SET #status = :status, errorMessage = :err, updatedAt = :updatedAt, #ttl = :ttl",
        ExpressionAttributeValues={
            ":status": "FAILED",
            ":err": error_message,
            ":updatedAt": get_iso_timestamp(),
            ":ttl": ttl_ts,
        },
        ExpressionAttributeNames={"#status": "status", "#ttl": "ttl"},
    )

    logger.info("Updated DynamoDB for FAILED job: %s", job_id)
    return {"statusCode": 200}


def handle_multi_display_result(result, bucket, key):
    """Handle a multi_display .out file — copy 5 variant images and update DynamoDB."""
    candidate_job_id = result.get("request_id", key.split("/")[-1].replace(".out", ""))
    job_metadata = find_job_metadata_by_id(candidate_job_id)

    job_id = job_metadata.get("jobId") if job_metadata else None
    identity_id = job_metadata.get("identityId") if job_metadata else None

    if not job_id:
        job_id = candidate_job_id
        logger.warning("Could not find jobId in metadata for multi_display, using fallback: %s", job_id)
    else:
        logger.info("Multi-display result for jobId=%s, identityId=%s", job_id, identity_id)

    variant_uris = result.get("variant_uris", [])
    variants_meta = result.get("variants", [])
    variant_urls = []

    for i, uri in enumerate(variant_uris):
        source_bucket, source_key = parse_s3_uri(uri)
        if not source_bucket or not source_key:
            logger.warning("Invalid variant URI at index %d: %s", i, uri)
            variant_urls.append(None)
            continue

        if identity_id:
            filename = source_key.split("/")[-1]
            dest_path = f"public/users/{identity_id}/outputs/{filename}"
            private_key = f"users/{identity_id}/outputs/{filename}"

            try:
                s3_client.copy_object(
                    CopySource={"Bucket": source_bucket, "Key": source_key},
                    Bucket=USER_BUCKET,
                    Key=dest_path,
                )
                logger.info("Copied variant %d to %s/%s", i, USER_BUCKET, dest_path)
                variant_urls.append(private_key)
            except Exception as e:
                logger.error("Error copying variant %d: %s", i, e)
                variant_urls.append(None)
        else:
            variant_urls.append(None)

    table = dynamodb.Table(JOBS_TABLE)

    variant_meta_json = json.dumps({
        "variants": variants_meta,
        "seed": result.get("seed"),
        "garment_type": result.get("garment_type"),
    })

    table.update_item(
        Key={"jobId": job_id},
        UpdateExpression=(
            "SET #status = :status, variantUrls = :variantUrls, variantMeta = :variantMeta, "
            "metadata = :metadata, updatedAt = :updatedAt"
        ),
        ExpressionAttributeValues={
            ":status": "SELECTING",
            ":variantUrls": variant_urls,
            ":variantMeta": variant_meta_json,
            ":metadata": json.dumps(result),
            ":updatedAt": get_iso_timestamp(),
        },
        ExpressionAttributeNames={"#status": "status"},
    )

    logger.info("Updated DynamoDB for multi_display job: %s (status=SELECTING, %d variants)", job_id, len(variant_urls))
    return {"statusCode": 200}


def handle_display_image_ready(bucket, key):
    """Publish display image early so the frontend shows it while 3D generation continues."""
    filename = key.split("/")[-1]
    request_id = filename.replace("_display.png", "")
    logger.info("Display image ready for request_id: %s", request_id)

    identity_id = None
    job_id = None
    if CDK_BUCKET:
        metadata_key = f"async-metadata/{request_id}.json"
        try:
            response = s3_client.get_object(Bucket=CDK_BUCKET, Key=metadata_key)
            metadata = json.loads(response["Body"].read().decode("utf-8"))
            identity_id = metadata.get("identityId")
            job_id = metadata.get("jobId")
            logger.info("Found metadata: jobId=%s, identityId=%s", job_id, identity_id)
        except Exception as e:
            logger.error("Could not read metadata from %s/%s: %s", CDK_BUCKET, metadata_key, e)

    if not job_id:
        job_id = request_id
        logger.warning("No jobId in metadata, using request_id: %s", job_id)

    private_image_key = None
    if identity_id:
        dest_path = f"public/users/{identity_id}/outputs/{filename}"
        private_image_key = f"users/{identity_id}/outputs/{filename}"

        try:
            s3_client.copy_object(
                CopySource={"Bucket": bucket, "Key": key},
                Bucket=USER_BUCKET,
                Key=dest_path
            )
            logger.info("Copied display image to %s/%s", USER_BUCKET, dest_path)
        except Exception as e:
            logger.error("Error copying display image: %s", e)
            private_image_key = None

    # Set imageKey so handle_model_ready can match this job when the .glb arrives
    table = dynamodb.Table(JOBS_TABLE)

    update_expr = "SET #status = :status, imageUrl = :imageUrl, imageS3Key = :imageS3Key, imageKey = :imageKey, updatedAt = :updatedAt"
    expr_values = {
        ":status": "COMPLETED",
        ":imageUrl": private_image_key,
        ":imageS3Key": private_image_key,
        ":imageKey": request_id,
        ":updatedAt": get_iso_timestamp(),
    }
    expr_names = {"#status": "status"}

    logger.debug("Updating DynamoDB (display early) - jobId=%s, imageUrl=%s", job_id, private_image_key)

    table.update_item(
        Key={"jobId": job_id},
        UpdateExpression=update_expr,
        ExpressionAttributeValues=expr_values,
        ExpressionAttributeNames=expr_names,
    )

    logger.info("Updated DynamoDB for job (display early): %s", job_id)
    return {"statusCode": 200}


def handle_model_ready(bucket, key):
    """Handle .glb file arrival - copy to user bucket and update DynamoDB."""
    model_name = key.split("/")[-1].replace(".glb", "")

    logger.info("Looking for job with imageKey: %s", model_name)

    table = dynamodb.Table(JOBS_TABLE)

    response = table.query(
        IndexName='imageKey-index',
        KeyConditionExpression=Key('imageKey').eq(model_name),
        Limit=1,
    )

    items = response.get("Items", [])
    if not items:
        logger.warning("No job found with imageKey: %s", model_name)
        return {"statusCode": 200}

    job = items[0]
    job_id = job["jobId"]
    image_s3_key = job.get("imageS3Key")

    identity_id = None
    if image_s3_key:
        if image_s3_key.startswith("public/users/"):
            parts = image_s3_key.split("/")
            if len(parts) >= 3:
                identity_id = parts[2]
        elif image_s3_key.startswith("users/"):
            parts = image_s3_key.split("/")
            if len(parts) >= 2:
                identity_id = parts[1]

    logger.info("Found job: %s, identityId: %s", job_id, identity_id)

    private_model_key = None
    if identity_id:
        model_filename = key.split("/")[-1]
        dest_path = f"public/users/{identity_id}/outputs/{model_filename}"
        # Amplify getUrl() prepends "public/" itself, so the stored key omits it
        private_model_key = f"users/{identity_id}/outputs/{model_filename}"

        try:
            # Immutable output keyed by jobId — safe to cache for a year
            s3_client.copy_object(
                CopySource={"Bucket": bucket, "Key": key},
                Bucket=USER_BUCKET,
                Key=dest_path,
                ContentType="model/gltf-binary",
                CacheControl="public, max-age=31536000, immutable",
                MetadataDirective="REPLACE",
            )
            logger.info("Copied model to %s/%s", USER_BUCKET, dest_path)
        except Exception as e:
            logger.error("Error copying model: %s", e)
            private_model_key = None

    logger.debug("Updating DynamoDB - jobId=%s, modelUrl=%s", job_id, private_model_key)

    table.update_item(
        Key={"jobId": job_id},
        UpdateExpression="SET modelUrl = :modelUrl, modelS3Key = :modelS3Key, updatedAt = :updatedAt",
        ExpressionAttributeValues={
            ":modelUrl": private_model_key,
            ":modelS3Key": private_model_key,
            ":updatedAt": get_iso_timestamp(),
        }
    )

    logger.info("Updated DynamoDB for job: %s", job_id)

    notify_sms_3d_ready(job.get("cognitoSub"))

    return {"statusCode": 200}


def notify_sms_3d_ready(cognito_sub):
    """Best-effort SMS when the 3D model is ready.

    Requires a verified phone_number on the Cognito user and a `cognitoSub`
    captured on the job at creation (see createJob VTL resolver). Never
    raises — SMS failure must not break the pipeline.
    """
    if not (cognito_sub and USER_POOL_ID):
        return

    try:
        user = cognito_idp.admin_get_user(
            UserPoolId=USER_POOL_ID,
            Username=cognito_sub,
        )
        attrs = {a["Name"]: a["Value"] for a in user.get("UserAttributes", [])}
        phone = attrs.get("phone_number")
        verified = attrs.get("phone_number_verified") == "true"

        if not (phone and verified):
            return

        sns_client.publish(
            PhoneNumber=phone,
            Message="Sketch-to-3D: your 3D model is ready.",
            MessageAttributes={
                "AWS.SNS.SMS.SMSType": {
                    "DataType": "String",
                    "StringValue": "Transactional",
                },
            },
        )
        logger.info("SMS sent to user (sub=%s)", cognito_sub)
    except Exception as exc:
        logger.warning("SMS notify failed: %s", exc, exc_info=True)


def handle_video_ready(bucket, key):
    """Handle .mp4 file arrival - copy to user bucket and update DynamoDB."""
    video_name = key.split("/")[-1].replace(".mp4", "")

    logger.info("Looking for job with imageKey: %s", video_name)

    table = dynamodb.Table(JOBS_TABLE)

    response = table.query(
        IndexName='imageKey-index',
        KeyConditionExpression=Key('imageKey').eq(video_name),
        Limit=1,
    )

    items = response.get("Items", [])
    if not items:
        logger.warning("No job found with imageKey: %s", video_name)
        return {"statusCode": 200}

    job = items[0]
    job_id = job["jobId"]
    image_s3_key = job.get("imageS3Key")

    identity_id = None
    if image_s3_key:
        if image_s3_key.startswith("public/users/"):
            parts = image_s3_key.split("/")
            if len(parts) >= 3:
                identity_id = parts[2]
        elif image_s3_key.startswith("users/"):
            parts = image_s3_key.split("/")
            if len(parts) >= 2:
                identity_id = parts[1]

    logger.info("Found job: %s, identityId: %s", job_id, identity_id)

    private_video_key = None
    if identity_id:
        video_filename = key.split("/")[-1]
        dest_path = f"public/users/{identity_id}/outputs/{video_filename}"
        # Amplify getUrl() prepends "public/" itself, so the stored key omits it
        private_video_key = f"users/{identity_id}/outputs/{video_filename}"

        try:
            s3_client.copy_object(
                CopySource={"Bucket": bucket, "Key": key},
                Bucket=USER_BUCKET,
                Key=dest_path
            )
            logger.info("Copied video to %s/%s", USER_BUCKET, dest_path)
        except Exception as e:
            logger.error("Error copying video: %s", e)
            private_video_key = None

    logger.debug("Updating DynamoDB - jobId=%s, videoUrl=%s", job_id, private_video_key)

    table.update_item(
        Key={"jobId": job_id},
        UpdateExpression="SET videoUrl = :videoUrl, videoS3Key = :videoS3Key, updatedAt = :updatedAt",
        ExpressionAttributeValues={
            ":videoUrl": private_video_key,
            ":videoS3Key": private_video_key,
            ":updatedAt": get_iso_timestamp(),
        }
    )

    logger.info("Updated DynamoDB for job: %s", job_id)
    return {"statusCode": 200}


def parse_s3_uri(s3_uri):
    """Parse s3://bucket/key into (bucket, key)."""
    if not s3_uri or not s3_uri.startswith("s3://"):
        return None, None
    path = s3_uri.replace("s3://", "")
    parts = path.split("/", 1)
    if len(parts) == 2:
        return parts[0], parts[1]
    return parts[0], ""


def find_job_metadata_by_id(job_id):
    """Look up job metadata directly from CDK bucket using the job ID."""
    if not CDK_BUCKET or not job_id:
        return None

    try:
        response = s3_client.get_object(
            Bucket=CDK_BUCKET,
            Key=f"async-metadata/{job_id}.json"
        )
        metadata = json.loads(response["Body"].read().decode("utf-8"))
        return metadata
    except s3_client.exceptions.NoSuchKey:
        logger.warning("No metadata file found for job_id: %s", job_id)
    except Exception as e:
        logger.error("Error finding job metadata for job_id %s: %s", job_id, e)

    return None


def get_iso_timestamp():
    """Get current UTC timestamp in ISO 8601 format."""
    return datetime.now(timezone.utc).isoformat()
