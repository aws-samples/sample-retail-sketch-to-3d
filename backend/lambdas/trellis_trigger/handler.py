"""
Triggered by S3 PUT of trellis-ready .png images.
Reads job metadata and invokes the TRELLIS SageMaker async endpoint for 3D generation.
"""
import json
import logging
import boto3
import os
import urllib.parse

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

s3_client = boto3.client('s3')
sagemaker_runtime = boto3.client('sagemaker-runtime')

TRELLIS_ENDPOINT_NAME = os.environ['TRELLIS_ENDPOINT_NAME']
TRELLIS_ASYNC_BUCKET = os.environ['TRELLIS_ASYNC_BUCKET']
CDK_BUCKET = os.environ.get('CDK_BUCKET', '')
TRELLIS_USE_SAGEMAKER = os.environ.get('TRELLIS_USE_SAGEMAKER', 'true').lower() not in ('false', '0', 'no')


def handler(event, context):
    """Process S3 PUT events for {request_id}.png files and invoke TRELLIS SageMaker."""
    if not TRELLIS_USE_SAGEMAKER:
        logger.info("TRELLIS_USE_SAGEMAKER is false — EC2 fallback active, skipping.")
        return {
            'statusCode': 200,
            'body': json.dumps({'status': 'skipped', 'reason': 'EC2 fallback active'})
        }

    errors = []

    for record in event['Records']:
        try:
            bucket = record['s3']['bucket']['name']
            key = urllib.parse.unquote_plus(record['s3']['object']['key'])

            logger.info("Processing: s3://%s/%s", bucket, key)

            if not key.endswith('.png'):
                logger.info("Skipping non-PNG file: %s", key)
                continue

            filename = key.split('/')[-1]
            job_id = filename.replace('.png', '')

            if not job_id:
                logger.warning("Could not extract job_id from key: %s", key)
                continue

            generate_video = False
            if CDK_BUCKET:
                try:
                    response = s3_client.get_object(
                        Bucket=CDK_BUCKET,
                        Key=f"async-metadata/{job_id}.json"
                    )
                    metadata = json.loads(response['Body'].read().decode('utf-8'))
                    params = metadata.get('params', {})
                    generate_video = params.get('generateVideo', False)
                except Exception as e:
                    logger.warning("Could not read job metadata for %s: %s", job_id, e)

            # image_s3_uri points to the trellis-ready image (flat lighting, clean
            # silhouettes optimized for 3D reconstruction), not the display image
            image_s3_uri = f"s3://{bucket}/{key}"
            payload = {
                'image_s3_uri': image_s3_uri,
                'job_id': job_id,
                'generate_video': generate_video,
            }

            input_key = f"trellis-inference/input/{job_id}.json"
            s3_client.put_object(
                Bucket=TRELLIS_ASYNC_BUCKET,
                Key=input_key,
                Body=json.dumps(payload),
                ContentType='application/json'
            )

            input_location = f"s3://{TRELLIS_ASYNC_BUCKET}/{input_key}"

            response = sagemaker_runtime.invoke_endpoint_async(
                EndpointName=TRELLIS_ENDPOINT_NAME,
                InputLocation=input_location,
                InvocationTimeoutSeconds=3600,
                ContentType='application/json',
            )

            output_location = response.get('OutputLocation', '')
            logger.info("TRELLIS SageMaker job started for %s. Output: %s", job_id, output_location)

        except Exception as e:
            logger.error("Error processing record: %s", str(e), exc_info=True)
            errors.append(e)

    if errors:
        raise RuntimeError(f"{len(errors)} record(s) failed processing") from errors[0]

    return {
        'statusCode': 200,
        'body': json.dumps({'status': 'ok'})
    }
