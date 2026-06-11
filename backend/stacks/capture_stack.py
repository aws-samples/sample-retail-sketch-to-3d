"""Phone sketch capture — API Gateway, token Lambda, preprocessing Lambda, DynamoDB."""
from aws_cdk import (
    Stack,
    Duration,
    CfnOutput,
    RemovalPolicy,
    Tags,
    BundlingOptions,
    aws_apigateway as apigw,
    aws_dynamodb as dynamodb,
    aws_lambda as lambda_,
    aws_iam as iam,
    aws_logs as logs,
    aws_cognito as cognito,
    aws_s3 as s3,
    aws_s3_notifications as s3n,
)
from constructs import Construct
import os
import config


class CaptureStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        user_pool_id: str,
        appsync_api_url: str,
        appsync_api_arn: str,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        user_pool = cognito.UserPool.from_user_pool_id(self, "UserPool", user_pool_id)

        sessions_table = dynamodb.Table(
            self, "CaptureSessionsTable",
            partition_key=dynamodb.Attribute(
                name="sessionId", type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute="ttl",
            removal_policy=RemovalPolicy.DESTROY,
        )
        sessions_table.add_global_secondary_index(
            index_name="token-index",
            partition_key=dynamodb.Attribute(
                name="token", type=dynamodb.AttributeType.STRING
            ),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        # 1-day lifecycle is a safety net; the preprocessing Lambda
        # deletes objects after pushing the cleaned PNG to user_uploads.
        raw_captures_bucket = s3.Bucket(
            self, "RawCapturesBucket",
            bucket_name=config.RAW_CAPTURES_BUCKET,
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
            lifecycle_rules=[
                s3.LifecycleRule(expiration=Duration.days(1)),
            ],
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            # The phone uploads its photo via a presigned PUT from the
            # /capture/:token page (same Amplify origin). The browser sends a
            # CORS preflight for that PUT, so the rule must cover the request:
            # GET/PUT/HEAD, expose ETag, and include the Amplify wildcard
            # origin (preview branches) in addition to config.CORS_ORIGINS.
            cors=[
                s3.CorsRule(
                    allowed_methods=[
                        s3.HttpMethods.PUT,
                        s3.HttpMethods.GET,
                        s3.HttpMethods.HEAD,
                    ],
                    allowed_origins=config.CORS_ORIGINS,
                    allowed_headers=["*"],
                    exposed_headers=["ETag"],
                    max_age=300,
                ),
            ],
        )

        user_uploads_bucket = s3.Bucket.from_bucket_name(
            self, "UserUploadsBucket", config.USER_UPLOADS_BUCKET
        )

        token_lambda = lambda_.Function(
            self, "CaptureTokenLambda",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="handler.handler",
            code=lambda_.Code.from_asset(
                os.path.join(os.path.dirname(__file__), "../lambdas/capture_token")
            ),
            timeout=Duration.seconds(10),
            memory_size=128,
            environment={
                "SESSIONS_TABLE": sessions_table.table_name,
                "RAW_CAPTURES_BUCKET": raw_captures_bucket.bucket_name,
                "CORS_ORIGIN": config.CORS_ORIGINS[0] if config.CORS_ORIGINS else "*",
            },
            log_retention=logs.RetentionDays.ONE_WEEK,
            reserved_concurrent_executions=3,
        )
        sessions_table.grant_read_write_data(token_lambda)
        raw_captures_bucket.grant_put(token_lambda)

        preprocess_lambda = lambda_.Function(
            self, "PreprocessSketchLambda",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="handler.handler",
            code=lambda_.Code.from_asset(
                os.path.join(os.path.dirname(__file__), "../lambdas/preprocess_sketch"),
                bundling=BundlingOptions(
                    image=lambda_.Runtime.PYTHON_3_12.bundling_image,
                    platform="linux/arm64",
                    command=[
                        "bash", "-c",
                        # opencv-python-headless avoids GUI deps; required for
                        # the perspective-correction step in _correct_perspective.
                        "pip install Pillow==11.1.0 numpy==2.1.3 opencv-python-headless==4.10.0.84 -t /asset-output && cp -au . /asset-output",
                    ],
                ),
            ),
            timeout=Duration.seconds(60),
            memory_size=1024,
            environment={
                "SESSIONS_TABLE": sessions_table.table_name,
                "USER_UPLOADS_BUCKET": config.USER_UPLOADS_BUCKET,
                "RAW_CAPTURES_BUCKET": raw_captures_bucket.bucket_name,
                "APPSYNC_API_URL": appsync_api_url,
            },
            log_retention=logs.RetentionDays.ONE_WEEK,
            reserved_concurrent_executions=3,
        )
        sessions_table.grant_read_write_data(preprocess_lambda)
        raw_captures_bucket.grant_read(preprocess_lambda)
        raw_captures_bucket.grant_delete(preprocess_lambda)
        user_uploads_bucket.grant_put(preprocess_lambda)

        preprocess_lambda.add_to_role_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["appsync:GraphQL"],
                resources=[f"{appsync_api_arn}/*"],
            )
        )

        raw_captures_bucket.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.LambdaDestination(preprocess_lambda),
            s3.NotificationKeyFilter(prefix="raw-captures/", suffix=".png"),
        )

        api = apigw.RestApi(
            self, "CaptureApi",
            rest_api_name="sketch-to-3d-capture",
            default_cors_preflight_options=apigw.CorsOptions(
                allow_origins=config.CORS_ORIGINS,
                allow_methods=["GET", "POST", "OPTIONS"],
                allow_headers=["Content-Type", "Authorization"],
            ),
            deploy_options=apigw.StageOptions(
                throttling_rate_limit=10,
                throttling_burst_limit=20,
            ),
        )

        authorizer = apigw.CognitoUserPoolsAuthorizer(
            self, "CaptureAuthorizer",
            cognito_user_pools=[user_pool],
        )

        # POST /session — Cognito-authorized (desktop must be signed in).
        session_resource = api.root.add_resource("session")
        session_resource.add_method(
            "POST",
            apigw.LambdaIntegration(token_lambda),
            authorizer=authorizer,
            authorization_type=apigw.AuthorizationType.COGNITO,
        )

        # GET /upload-url — public; token validates the request in Lambda.
        upload_url_resource = api.root.add_resource("upload-url")
        upload_url_resource.add_method(
            "GET",
            apigw.LambdaIntegration(token_lambda),
        )

        # GET /session-status — public; sessionId is an unguessable UUID.
        session_status_resource = api.root.add_resource("session-status")
        session_status_resource.add_method(
            "GET",
            apigw.LambdaIntegration(token_lambda),
        )

        Tags.of(self).add("Project", "sketch-to-3d")
        Tags.of(self).add("Environment", "production")
        Tags.of(self).add("ManagedBy", "CDK")

        self.api_url = api.url

        CfnOutput(self, "CaptureApiUrl", value=api.url)
        CfnOutput(self, "CaptureSessionsTableName", value=sessions_table.table_name)
        CfnOutput(self, "RawCapturesBucketName", value=raw_captures_bucket.bucket_name)
