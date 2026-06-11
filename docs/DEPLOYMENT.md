# Deployment guide

Detailed walkthrough with every step, the gotchas, and post-deploy hardening. For the happy-path quickstart, see the main [README](../README.md).

## Prerequisites

### Tools

- Python 3.10+
- Node.js 20+ (for CDK CLI)
- AWS CLI v2 configured (`aws configure`)
- AWS CDK CLI (`npm install -g aws-cdk`)
- **Docker Desktop running** — CDK bundles Pillow + opencv for ARM64 via a local Docker container. If Docker is stopped, `cdk synth` fails with `docker exited with status 1`.

### AWS account

- Access to SageMaker, S3, AppSync, DynamoDB, Cognito, Bedrock, Amplify Hosting, ECR, CodeBuild, SSM, SNS, IAM
- **`cdk bootstrap aws://<ACCOUNT>/<REGION>`** completed for the target account/region (see step 4 below)
- **SageMaker endpoint quota** for the configured GPU instance type. Defaults run on `ml.g7e.12xlarge` for both endpoints, so request via Service Quotas console (Amazon SageMaker):
  - `ml.g7e.12xlarge for endpoint usage` ≥ 2
  - 24–72 h typical approval delay; the request fails silently as `ResourceLimitExceeded` at `create_endpoint.py` time otherwise
- **Bedrock model access** for `Claude Haiku 4.5` (`anthropic.claude-haiku-4-5-20251001-v1:0`):
  - In the Bedrock console (target region) → *Model access* → *Manage model access* → enable Claude Haiku 4.5
  - The lambda uses a cross-region inference profile (`us.anthropic.*`). For non-US regions, override `BEDROCK_MODEL_ID` in `config.env` (`eu.anthropic.*` for eu-*, `apac.anthropic.*` for ap-*) — model access is per-region
- **SES + SNS SMS sandboxes** (only if you plan to use email confirmations or SMS notifications in production): open a support ticket to exit the sandbox, otherwise SMS only reach pre-verified numbers and the spend cap is $1/month

### HuggingFace

- HuggingFace account + read token (`hf_*`) — used by both containers, stored in SSM Parameter Store
- **Gated/click-through licence acceptance** (without these, the TRELLIS endpoint silently fails on cold-start ~15 min in):
  - [facebook/dinov3-vitl16-pretrain-lvd1689m](https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m) — Meta licence, manual approval, can take >24 h. **Single biggest blocker for first deploy** — request it before anything else.
  - [briaai/RMBG-2.0](https://huggingface.co/briaai/RMBG-2.0) — BRIA Community licence, instant click-through. Commercial use requires a paid BRIA licence.
  - [black-forest-labs/FLUX.2-klein-4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B) — Apache 2.0 but HF still asks for a click on first access.
  - [microsoft/TRELLIS.2-4B](https://huggingface.co/microsoft/TRELLIS.2-4B) — MIT, click-through.

## Step-by-step deploy

### 1. Clone and install

```bash
git clone https://github.com/aws-samples/sample-retail-sketch-to-3d.git
cd sample-retail-sketch-to-3d

# Backend (CDK + scripts)
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Frontend
cd ../frontend
npm install
cd ..
```

### 2. Store the HuggingFace token in SSM

Both containers need an HF token: TRELLIS pulls `microsoft/TRELLIS.2-4B` plus the gated `facebook/dinov3-*` and `briaai/RMBG-2.0` at runtime, and FLUX needs the token for `dinov3` / `RMBG-2.0` too. The same token can be reused across both parameters.

```bash
aws ssm put-parameter \
  --name /sketch-to-3d/hf-token \
  --type SecureString \
  --value "hf_xxxxxxxxxxxx" \
  --region us-east-1

aws ssm put-parameter \
  --name /sketch-to-3d/hf-token-trellis \
  --type SecureString \
  --value "hf_xxxxxxxxxxxx" \
  --region us-east-1
```

### 3. Create prerequisite resources

```bash
cd backend
python3 scripts/setup_prerequisites.py --skip-ssm
```

Creates six account-scoped S3 buckets (the seventh, `…-raw-captures-…`, is created later by the `Sketch3D-Capture` stack), a Cognito User Pool + Identity Pool (12-char password policy, TOTP MFA optional, SMS phone verification), and the IAM role Cognito uses to publish SMS OTPs. Writes the resulting IDs to `config.env`. Use `--dry-run` first to preview.

Optionally set `ALERT_EMAIL=you@example.com` in `config.env` so CloudWatch alarms (DLQ depth, Lambda errors) have a subscriber.

### 4. Bootstrap CDK and deploy the stacks

```bash
cdk bootstrap aws://<ACCOUNT_ID>/<REGION>
cdk deploy --all
python3 scripts/sync_config.py
```

Deploys five stacks (see [ARCHITECTURE.md](ARCHITECTURE.md) for the list). ~10–15 min total. On first deploy `AMPLIFY_APP_ID` is empty, so CDK falls back to `CORS_ORIGINS=["*"]` — you will tighten this in step 7.5.

`sync_config.py` pulls CloudFormation outputs (`CDK_BUCKET`, `APPSYNC_ENDPOINT`, `CAPTURE_API_URL`) into `config.env`.

### 5. Deploy the FLUX (sketch-to-image) endpoint

```bash
cd containers/sketch_to_image
./build_and_push.sh --codebuild --wait
cd ../..
python3 scripts/create_endpoint.py
```

~30–40 min CodeBuild + 15–20 min endpoint weight download.

### 6. Deploy the TRELLIS (image-to-3D) endpoint

```bash
cd containers/trellis
./build_and_push.sh --codebuild --wait
cd ../..
python3 scripts/create_trellis_endpoint.py
```

~50–70 min CodeBuild (PyTorch, flash-attn, four CUDA extensions, four pre-downloaded model repos).

> The two builds can run in parallel. Drop `--wait` to return immediately with a build ID; poll with `aws codebuild batch-get-builds`.

### 7. Deploy the frontend

```bash
cd frontend
python3 ../backend/scripts/generate_frontend_env.py
bash deploy-frontend.sh
```

`deploy-frontend.sh` auto-creates the Amplify Hosting app on first run, installs SPA rewrite rules (so `/capture/:token` and other React Router paths resolve to `index.html`), and writes the Amplify app ID back to `config.env`.

### 7.5 Lock CORS to the Amplify origin

The first `cdk deploy --all` ran with `AMPLIFY_APP_ID=""` and therefore opened CORS to `["*"]`. Now that the Amplify app exists, tighten it:

```bash
cd ../backend
cdk deploy --all                                     # refreshes CDK-managed CORS
python3 scripts/setup_prerequisites.py --skip-ssm    # refreshes S3 bucket CORS
```

### 8. Narrow the Cognito auth role to this specific AppSync API

```bash
python3 scripts/update_identity_pool_policy.py
```

`setup_prerequisites.py` initially grants `appsync:GraphQL` on all APIs in your account (the ARN doesn't exist yet). After the AppSync stack is up, this script swaps the wildcard for the exact API ARN.

### 9. Create your first user

Self sign-up is disabled on the Cognito User Pool for security reasons — this prevents unauthorized accounts from being created against your deployment. You must create users manually via the AWS CLI:

```bash
aws cognito-idp admin-create-user --user-pool-id <YOUR_USER_POOL_ID> \
  --username "you@example.com" \
  --temporary-password "TempPass123!!" \
  --user-attributes Name=email,Value=you@example.com Name=email_verified,Value=true \
  --region us-east-1
```

Replace `<YOUR_USER_POOL_ID>` with the value of `COGNITO_USER_POOL_ID` from `config.env`.

On first login at the Amplify URL, you will be prompted to set a permanent password (minimum 12 characters, must include uppercase, lowercase, number, and symbol).

### 10. Confirm CloudWatch alerts (optional)

If you set `ALERT_EMAIL`, check the SNS confirmation email (`AWS Notification - Subscription Confirmation`) and click the link. Without confirming, alarms fire but nothing reaches you.

### 11. SMS notification sandbox (optional)

New AWS accounts start in the SMS sandbox — SMS only reach pre-verified numbers. Whitelist each test number:

```bash
aws sns create-sms-sandbox-phone-number --phone-number +33XXXXXXXXX --language-code fr-FR --region us-east-1
# Enter the OTP you receive:
aws sns verify-sms-sandbox-phone-number --phone-number +33XXXXXXXXX --one-time-password 123456 --region us-east-1
```

Exit the sandbox via an AWS Support ticket when you go to production.

**SMS monthly spend** defaults to **$1/month** (~50 transactional SMS). Raise it via a support ticket before a real launch (category: *Service limit increase → SNS → SMS*).

### 12. Stop endpoints when not in use (critical)

```bash
python3 scripts/stop_endpoint.py           # FLUX
python3 scripts/stop_trellis_endpoint.py   # TRELLIS
```

The two SageMaker endpoints cost **~$22/h combined** on `ml.g7e.12xlarge` (≈$10.7/h each, on-demand us-east-1). The rest of the infrastructure (S3, AppSync, DynamoDB, Amplify) costs <$5/month.

> **Tip:** EventBridge Scheduler can stop/start them on a cron (e.g. stop 02:00, start 07:45 local time). Two `aws scheduler create-schedule` invocations targeting `aws-sdk:sagemaker:deleteEndpoint` (stop) and a small Lambda that re-creates the endpoint from the latest `endpoint-config` (start) brings the bill from ~$16k/mo (24/7) down to ~$5k/mo (workday hours, ~10 h/day, 5 d/wk).

## Scripts reference

| Script | Description |
|--------|-------------|
| `setup_prerequisites.py` | Create S3 buckets, Cognito pools + SMS role, and optionally SSM params (`--dry-run`, `--skip-ssm`) |
| `sync_config.py` | Pull CloudFormation outputs into `config.env` |
| `update_identity_pool_policy.py` | Narrow the Cognito auth role to the specific AppSync API + S3 prefix (post-deploy) |
| `create_endpoint.py` | Create/update FLUX SageMaker endpoint from the latest ECR image |
| `create_trellis_endpoint.py` | Create/update TRELLIS SageMaker endpoint |
| `update_endpoint.py` | Fast update of FLUX endpoint config without re-creating the model |
| `update_trellis_endpoint.py` | Fast update of TRELLIS endpoint config |
| `stop_endpoint.py` | Stop FLUX endpoint (stops billing) |
| `stop_trellis_endpoint.py` | Stop TRELLIS endpoint (stops billing) |
| `generate_frontend_env.py` | Generate `frontend/.env` from backend config |
| `test_endpoint.py` | Smoke test sketch-to-image endpoint |
| `test_trellis_endpoint.py` | Smoke test TRELLIS endpoint |

## Troubleshooting

| Problem | Cause / Solution |
|---------|------------------|
| `ResourceLimitExceeded` on endpoint create | Request SageMaker quota increase for the configured instance type (default: `ml.g7e.12xlarge for endpoint usage` ≥ 2). Default new-account quota is 0. |
| `AccessDeniedException` on `bedrock:InvokeModel` from `analyze_sketch` lambda | Bedrock model access not enabled. In the Bedrock console (same region as the deploy), *Manage model access* → enable Claude Haiku 4.5. For non-US regions, also set `BEDROCK_MODEL_ID` in `config.env` to the matching profile (`eu.anthropic.*` / `apac.anthropic.*`). |
| `AccessDenied` when running `build_and_push.sh --codebuild` | CodeBuild source bucket (`sketch-to-3d-codebuild-<account>`) doesn't exist. Run `scripts/setup_prerequisites.py` first. |
| `GatedRepoError: 403` during TRELLIS CodeBuild | DINOv3 access not granted on HuggingFace. Request access and wait for Meta approval. |
| TRELLIS CodeBuild fails with `ParameterNotFound /sketch-to-3d/hf-token-trellis` | Create the SSM parameter manually (see step 2). |
| Endpoint `Failed` with `Role … has no s3:ListBucket permission` | Backend stack out of date. Run `cdk deploy Sketch3D-Backend` to refresh the IAM policy. |
| `create_trellis_endpoint.py` fails with `Role cannot pull …trellis@sha256:…` | Same as above — backend stack grants ECR pull on both repos; redeploy it. |
| `SignatureDoesNotMatch: Signature expired` | Local clock drift. `sudo sntp -sS time.apple.com` (macOS) or `sudo chronyc -a makestep` (Linux). |
| `cdk synth` fails with `docker exited with status 1` on `preprocess_sketch/Code` | Docker Desktop not running. Start Docker Desktop — the Pillow + opencv ARM64 bundling needs it. |
| `BucketAlreadyExists` / `BucketAlreadyOwnedByYou` | Bucket names include the account ID suffix; if an older deployment exists on the same account, inspect and reuse or delete manually. |
| Image generated but not displayed in UI | AppSync subscription dropped. Refresh the page or check CloudWatch logs for `stream_handler` Lambda. |
| `Access Denied` on S3 from the frontend | Redeploy the API stack (`cdk deploy Sketch3D-API`) and re-run `generate_frontend_env.py`. |
| CORS error on S3 upload from the browser | Rerun `python3 scripts/setup_prerequisites.py --skip-ssm` to refresh bucket CORS with the current Amplify origin. |
| Phone capture "Failed to fetch" on mobile | CORS on API Gateway still has the placeholder domain. Re-run step 7.5. |
| Page blank when scanning the phone capture QR | Amplify SPA rewrite rules missing. Re-run `bash deploy-frontend.sh` — it installs them idempotently. |
| `NoSignedUser: No current user` in the browser console | Identity Pool lost its IAM role binding. Re-run `setup_prerequisites.py --skip-ssm`, sign out and back in. |
| `No stacks match` (CDK) | Use full stack names: `Sketch3D-Backend`, `Sketch3D-ImageGeneration`, `Sketch3D-3DGeneration`, `Sketch3D-API`, `Sketch3D-Capture`. |
