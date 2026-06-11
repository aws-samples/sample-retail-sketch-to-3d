# Architecture

End-to-end generative AI pipeline for fashion design. Sketch in → photorealistic catalog image → 3D GLB, all real-time.

![Reference Architecture](reference-architecture.png)

## Pipeline

1. **User Authentication & Frontend Access** — Amazon Cognito handles authentication, while the React web app is deployed on AWS Amplify and protected by Web Application Firewall and Amazon CloudFront for secure, globally distributed access.

2. **Sketch Upload** — Designer uploads a PNG sketch through the AWS Amplify frontend. The file is stored in the Amazon S3 User Uploads bucket, triggering the following processing pipeline via an S3 event notification.

3. **Job Initialization** — The Flux Job Manager Lambda function creates a new job entry in the Amazon DynamoDB Job Tracker table (managed NoSQL, single-digit millisecond latency) with a unique identifier and initial status for workflow tracking.

4. **Sketch-to-Image Generation** — The Flux Job Manager Lambda function then invokes the FLUX.2 Klein 4B model deployed on an Amazon SageMaker async endpoint with multi-GPU inference to perform sketch-to-image conversion, generating photorealistic product images from the designer's sketch. Generated images are output to the Amazon S3 Trellis Input Bucket.

5. **Real-time Status Tracking** — Each Lambda function in the pipeline writes job status directly to the Amazon DynamoDB Job Tracker table. Each status change is then captured by DynamoDB Streams, which invokes the Stream Broadcaster Lambda function to push the update through an AWS AppSync WebSocket subscription, keeping the frontend synchronized in real time throughout the pipeline.

6. **3D Conversion Trigger** — The designer selects a variant image, which triggers the Trellis Job Manager Lambda function to initiate the TRELLIS 2.0 inference on a second SageMaker async endpoint with multi-GPU inference for image-to-3D mesh conversion.

7. **3D Asset Delivery** — The 3D GLB asset is uploaded to the Amazon S3 Object Output bucket and is being delivered to the AWS Amplify frontend through AWS AppSync in real time. The Publish Update Lambda also sends an optional SMS notification via Amazon SNS to inform the designer that their 3D model is ready. Designers can view, rotate, interact with, and download both the generated image and 3D model.

## Stage A — Sketch to Image

- **Model**: [FLUX.2 Klein 4B Distilled](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B) (Apache 2.0)
- **Instance**: `ml.g7e.12xlarge` (2× NVIDIA RTX PRO 6000 Blackwell, ~204 GB VRAM, CC 12.0 / sm_120)
- **Inference time**: ~2s per image (4 diffusion steps at CFG=1.0), ~17s for 5 variants in parallel

Generates 5 variant display images in multi-display mode (3 with user params + different seeds, 2 with random color/material). Supports 25 pattern options and 8 curated moodboard presets (Quiet Luxury, Dark Romance, etc.). The display image is then sent directly to TRELLIS.2 — preserving the FLUX-rendered lighting cues instead of re-rendering them.

## Stage B — Image to 3D

- **Model**: [TRELLIS.2-4B](https://huggingface.co/microsoft/TRELLIS.2-4B) (MIT)
- **Instance**: `ml.g7e.12xlarge` (2× NVIDIA RTX PRO 6000 Blackwell, ~204 GB VRAM, CC 12.0 / sm_120)
- **Output**: GLB mesh with baked textures (500K triangles, 2048px textures)

## Real-time notifications

S3 events trigger Lambda functions that update DynamoDB and push mutations through AppSync. The React frontend subscribes via WebSocket and renders results as they arrive. Optional SMS notification when the 3D model is ready.

## Stacks

| Stack | Resources |
|-------|-----------|
| `Sketch3D-Backend` | SageMaker execution role, main S3 bucket, FLUX ECR repo, CodeBuild project, VPC with endpoints, SNS alerts |
| `Sketch3D-ImageGeneration` | S3 upload trigger Lambda with DLQ and CloudWatch alarm |
| `Sketch3D-3DGeneration` | TRELLIS ECR repo, CodeBuild project, trigger Lambda, S3 notification |
| `Sketch3D-API` | AppSync API, DynamoDB with Streams, `publish_update` + `stream_handler` + `analyze_sketch` Lambdas |
| `Sketch3D-Capture` | Phone capture: API Gateway, token Lambda, Pillow + opencv preprocessing Lambda (ARM64), DynamoDB sessions |

## Project Structure

```
backend/                          # Backend (CDK + SageMaker)
  app.py                          # CDK app entry point
  config.py                       # Centralized configuration
  config.env.example              # Template for new deployments
  stacks/
    sketch_to_image_stack.py      # SageMaker + S3 + ECR + IAM + VPC
    s3_trigger_stack.py           # S3 upload -> SageMaker trigger
    trellis_stack.py              # TRELLIS.2 trigger Lambda
    appsync_stack.py              # AppSync + DynamoDB + S3 notifications
    capture_stack.py              # Phone sketch capture
  containers/
    sketch_to_image/              # FLUX.2 Klein 4B (predict, predict_multi_display)
    trellis/                      # TRELLIS.2-4B container
  lambdas/
    s3_trigger/                   # User upload -> SageMaker (standard/multi_display/finalize)
    trellis_trigger/              # Display image -> TRELLIS.2 invoke
    publish_update/               # SageMaker output -> DynamoDB + AppSync + SMS notify
    stream_handler/               # DynamoDB Streams -> AppSync subscriptions
    capture_token/                # Phone capture session tokens
    preprocess_sketch/            # Pillow + opencv sketch cleanup from phone photos
    analyze_sketch/               # Bedrock Claude Haiku 4.5 garment detection
  scripts/                        # Deployment and management scripts
  graphql/schema.graphql          # AppSync schema

frontend/                         # Frontend (React + Amplify)
  src/
    components/                   # SketchUpload, ProductOptions, Gallery, queue/, editor/...
    hooks/useJobQueue.js          # Multi-job state machine + AppSync subscriptions
    services/                     # GraphQL + S3 storage
    data/                         # Starter sketches, moodboard presets, pattern data
  deploy-frontend.sh              # Amplify deployment
```

## Security

- S3 encryption at rest (AES-256) with Block Public Access and SSL enforcement
- IAM least-privilege roles for all Lambda functions
- Cognito authentication with Identity Pool for scoped S3 access
- Cognito password policy: 12 chars minimum, upper + lower + digit + symbol
- Cognito MFA available (TOTP, optional at signup)
- HuggingFace tokens stored in SSM Parameter Store (not in code)
- CORS restricted to the Amplify domain (post-first-deploy)
- CloudWatch alarms on Lambda errors, throttles, DLQ depth, DynamoDB throttling, AppSync 5XX
- Subscription `onJobUpdate` carries a `cognitoSub` guard on each Job record
- Secrets excluded from git via `.gitignore`

## Costs

| Component | Cost | Notes |
|-----------|------|-------|
| SageMaker `ml.g7e.12xlarge` (FLUX) | ~$10.7/h | sketch-to-image endpoint |
| SageMaker `ml.g7e.12xlarge` (TRELLIS) | ~$10.7/h | image-to-3D endpoint |
| Bedrock Claude Haiku 4.5 | ~$0.001 / sketch | sketch garment classification |
| S3, DynamoDB, AppSync, Amplify | < $5/month | Negligible at moderate usage |
| SMS (transactional) | ~$0.06/SMS FR, $0.01 US | Defaults $1/mo, raise via support |

**Monthly estimate** (2h/day endpoint usage): ~$44/month SageMaker + ~$5/month services.

Always **stop endpoints** when not in use (`scripts/stop_endpoint.py`, `stop_trellis_endpoint.py`).

## Tests

```bash
# Sketch-to-image handler tests
cd backend/containers/sketch_to_image
python -m pytest test_handler.py -v

# publish_update Lambda tests
cd backend/lambdas/publish_update
python -m pytest test_handler.py -v

# All tests
python -m pytest backend/ -v --tb=short
```
