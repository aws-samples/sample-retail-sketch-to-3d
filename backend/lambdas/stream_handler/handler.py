"""
Lambda triggered by DynamoDB Streams on Jobs table.
Publishes job updates to AppSync for real-time subscriptions.
"""
import json
import logging
import os
import time

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

APPSYNC_API_URL = os.environ["APPSYNC_API_URL"]

session = boto3.Session()


def _get_field(image, key):
    """Extract a string field from a DynamoDB stream image."""
    return image.get(key, {}).get("S")


def _get_list_field(image, key):
    """Extract a list-of-strings field from a DynamoDB stream image (L type)."""
    list_val = image.get(key, {}).get("L")
    if list_val is None:
        return None
    return [item.get("S") for item in list_val if "S" in item]


def _has_meaningful_change(old_image, new_image):
    """Return True if status, imageUrl, modelUrl, errorMessage, or variantUrls changed between images."""
    for key in ("status", "imageUrl", "modelUrl", "videoUrl", "videoS3Key", "errorMessage", "variantMeta"):
        if _get_field(old_image, key) != _get_field(new_image, key):
            return True
    # Check variantUrls (list type)
    if _get_list_field(old_image, "variantUrls") != _get_list_field(new_image, "variantUrls"):
        return True
    return False


def handler(event, context):
    """Process DynamoDB Stream events and publish meaningful changes to AppSync."""
    errors = []

    for record in event.get("Records", []):
        try:
            if record["eventName"] not in ("MODIFY", "INSERT"):
                continue

            dynamodb = record["dynamodb"]
            new_image = dynamodb.get("NewImage", {})
            if not new_image:
                continue

            if record["eventName"] == "MODIFY":
                old_image = dynamodb.get("OldImage", {})
                if not _has_meaningful_change(old_image, new_image):
                    continue

            job_id = _get_field(new_image, "jobId")
            status = _get_field(new_image, "status")
            image_url = _get_field(new_image, "imageUrl")
            model_url = _get_field(new_image, "modelUrl")
            video_url = _get_field(new_image, "videoUrl")
            video_s3_key = _get_field(new_image, "videoS3Key")
            metadata = _get_field(new_image, "metadata")
            error_message = _get_field(new_image, "errorMessage")
            variant_urls = _get_list_field(new_image, "variantUrls")
            variant_meta = _get_field(new_image, "variantMeta")
            cognito_sub = _get_field(new_image, "cognitoSub")

            if not job_id:
                continue

            logger.info(f"Stream event: jobId={job_id}, status={status}, imageUrl={image_url}, modelUrl={model_url}, videoUrl={video_url}, videoS3Key={video_s3_key}, variantUrls={variant_urls is not None}, cognitoSub={cognito_sub is not None}")

            publish_to_appsync(job_id, status, image_url, model_url, metadata, error_message, video_url, video_s3_key, variant_urls, variant_meta, cognito_sub)

        except Exception as e:
            logger.error(f"Error processing record: {e}")
            errors.append(str(e))

    if errors:
        raise RuntimeError(f"Failed to process {len(errors)} record(s): {'; '.join(errors)}")

    return {"statusCode": 200}


def publish_to_appsync(job_id, status, image_url, model_url, metadata, error_message=None, video_url=None, video_s3_key=None, variant_urls=None, variant_meta=None, cognito_sub=None):
    """Publish job update to AppSync via GraphQL mutation."""
    mutation = """
    mutation UpdateJob($input: UpdateJobInput!) {
        updateJob(input: $input) {
            jobId
            status
            imageUrl
            modelUrl
            videoUrl
            videoS3Key
            variantUrls
            variantMeta
            errorMessage
            cognitoSub
        }
    }
    """

    variables = {
        "input": {
            "jobId": job_id,
            "status": status,
            "imageUrl": image_url,
            "modelUrl": model_url,
            "videoUrl": video_url,
            "videoS3Key": video_s3_key,
            "metadata": metadata,
            "errorMessage": error_message,
            "variantUrls": variant_urls,
            "variantMeta": variant_meta,
            # Required so the onJobUpdate subscription filter can match the
            # subscriber's identity.sub against the published payload.
            "cognitoSub": cognito_sub,
        }
    }

    variables["input"] = {k: v for k, v in variables["input"].items() if v is not None}

    call_appsync(mutation, variables)


def call_appsync(query, variables):
    """Call AppSync GraphQL API with IAM auth."""
    last_exception = None
    delays = [1, 2, 4]

    for attempt in range(3):
        try:
            credentials = session.get_credentials()

            headers = {"Content-Type": "application/json"}
            body = json.dumps({"query": query, "variables": variables})

            request = AWSRequest(
                method="POST",
                url=APPSYNC_API_URL,
                data=body,
                headers=headers
            )

            SigV4Auth(credentials, "appsync", os.environ.get("AWS_REGION", "us-east-1")).add_auth(request)

            req = Request(
                APPSYNC_API_URL,
                data=body.encode("utf-8"),
                headers=dict(request.headers),
                method="POST"
            )

            with urlopen(req, timeout=10) as response:
                result = json.loads(response.read().decode("utf-8"))
                if "errors" in result:
                    raise ValueError(f"GraphQL errors in AppSync response: {result['errors']}")
                logger.info(f"AppSync response: {result}")
                return result

        except Exception as e:
            last_exception = e
            if attempt < 2:
                logger.warning(f"call_appsync attempt {attempt + 1} failed: {e}, retrying in {delays[attempt]}s")
                time.sleep(delays[attempt])
            else:
                logger.error(f"call_appsync failed after 3 attempts: {e}")

    raise last_exception
