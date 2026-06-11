"""S3 trigger Lambda that routes user uploads to SageMaker async inference."""
from aws_cdk import (
    Stack,
    Duration,
    RemovalPolicy,
    Tags,
    aws_lambda as lambda_,
    aws_s3 as s3,
    aws_s3_notifications as s3n,
    aws_iam as iam,
    aws_logs as logs,
    aws_sqs as sqs,
    aws_sns as sns,
    aws_dynamodb as dynamodb,
    aws_cloudwatch as cloudwatch,
    aws_cloudwatch_actions as cloudwatch_actions,
)
from constructs import Construct
import os
import config


class S3TriggerStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        sagemaker_endpoint_name: str,
        cdk_bucket_name: str = "",
        alert_topic_arn: str = "",
        **kwargs
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        user_uploads_bucket = s3.Bucket.from_bucket_name(
            self, "UserUploadsBucket",
            config.USER_UPLOADS_BUCKET
        )

        rate_limit_table = dynamodb.Table(
            self, "RateLimitTable",
            table_name="sketch-to-3d-rate-limits",
            partition_key=dynamodb.Attribute(
                name="pk", type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute="ttl",
            removal_policy=RemovalPolicy.DESTROY,
        )

        lambda_role = iam.Role(
            self, "S3TriggerLambdaRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AWSLambdaBasicExecutionRole"
                )
            ]
        )

        lambda_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "s3:GetObject",
                    "s3:PutObject",
                    "s3:ListBucket"
                ],
                resources=[
                    f"arn:aws:s3:::{config.USER_UPLOADS_BUCKET}/*",
                    f"arn:aws:s3:::{config.USER_UPLOADS_BUCKET}",
                    f"arn:aws:s3:::{config.ASYNC_BUCKET}/*",
                    f"arn:aws:s3:::{config.ASYNC_BUCKET}",
                ]
            )
        )

        # CDK bucket stores async metadata for correlating SageMaker responses.
        if cdk_bucket_name:
            lambda_role.add_to_policy(
                iam.PolicyStatement(
                    effect=iam.Effect.ALLOW,
                    actions=["s3:PutObject"],
                    resources=[f"arn:aws:s3:::{cdk_bucket_name}/async-metadata/*"]
                )
            )

        lambda_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "sagemaker:InvokeEndpointAsync",
                ],
                resources=[
                    f"arn:aws:sagemaker:{self.region}:{self.account}:endpoint/{sagemaker_endpoint_name}"
                ]
            )
        )

        rate_limit_table.grant_read_write_data(lambda_role)

        trigger_dlq = sqs.Queue(
            self, "S3TriggerDLQ",
            queue_name="sketch-to-3d-s3-trigger-dlq",
            retention_period=Duration.days(14),
            encryption=sqs.QueueEncryption.SQS_MANAGED,
        )

        trigger_lambda = lambda_.Function(
            self, "S3TriggerLambda",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="handler.handler",
            code=lambda_.Code.from_asset(
                os.path.join(os.path.dirname(__file__), "../lambdas/s3_trigger")
            ),
            timeout=Duration.seconds(30),
            memory_size=512,
            environment={
                "SAGEMAKER_ENDPOINT": sagemaker_endpoint_name,
                "ASYNC_BUCKET": config.ASYNC_BUCKET,
                "CDK_BUCKET": cdk_bucket_name,
                "DISPLAY_BUCKET": config.DISPLAY_BUCKET,
                "RATE_LIMIT_TABLE": rate_limit_table.table_name,
                "DAILY_GENERATION_LIMIT": "200",
            },
            role=lambda_role,
            dead_letter_queue=trigger_dlq,
            dead_letter_queue_enabled=True,
            retry_attempts=2,
            log_retention=logs.RetentionDays.ONE_WEEK,
            reserved_concurrent_executions=5,
        )

        # JSON job manifests are uploaded under the Amplify public/ prefix.
        user_uploads_bucket.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.LambdaDestination(trigger_lambda),
            s3.NotificationKeyFilter(prefix="public/users/", suffix=".json")
        )

        if alert_topic_arn:
            alert_topic = sns.Topic.from_topic_arn(self, "AlertTopic", alert_topic_arn)

            s3_trigger_dlq_alarm = cloudwatch.Alarm(
                self, "S3TriggerDLQAlarm",
                metric=trigger_dlq.metric_approximate_number_of_messages_visible(),
                threshold=1,
                evaluation_periods=1,
                comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
                alarm_description="Messages in S3Trigger DLQ — indicates failed s3_trigger Lambda invocations",
                treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
            )
            s3_trigger_dlq_alarm.add_alarm_action(cloudwatch_actions.SnsAction(alert_topic))

        Tags.of(self).add("Project", "sketch-to-3d")
        Tags.of(self).add("Environment", "production")
        Tags.of(self).add("ManagedBy", "CDK")
