"""Trellis 3D generation: ECR repo, CodeBuild project, trigger Lambda, and S3 notification."""
from aws_cdk import (
    Stack,
    Duration,
    RemovalPolicy,
    Tags,
    aws_cloudwatch as cloudwatch,
    aws_cloudwatch_actions as cloudwatch_actions,
    aws_codebuild as codebuild,
    aws_lambda as lambda_,
    aws_ecr as ecr,
    aws_iam as iam,
    aws_logs as logs,
    aws_s3 as s3,
    aws_s3_notifications as s3n,
    aws_sns as sns,
    aws_sqs as sqs,
)
from constructs import Construct
import os
import config


class TrellisStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        trellis_endpoint_name: str,
        cdk_bucket_name: str = "",
        alert_topic_arn: str = "",
        **kwargs
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        alert_topic = sns.Topic.from_topic_arn(self, "AlertTopic", alert_topic_arn)

        # DESTROY + empty_on_delete: the repository name is fixed, so RETAIN would
        # orphan it on `cdk destroy` and the next deploy of this stack would fail
        # with RepositoryAlreadyExistsException. Images are rebuilt from source, so
        # there is no data-loss concern in destroying the repository.
        self.ecr_repo = ecr.Repository(
            self, "TrellisECRRepo",
            repository_name=config.TRELLIS_ECR_REPO_NAME,
            removal_policy=RemovalPolicy.DESTROY,
            empty_on_delete=True,
            image_scan_on_push=True,
            encryption=ecr.RepositoryEncryption.AES_256,
        )
        self.ecr_repo.add_lifecycle_rule(
            tag_status=ecr.TagStatus.UNTAGGED,
            max_image_age=Duration.days(1),
            rule_priority=1,
            description="Remove untagged images after 1 day",
        )
        self.ecr_repo.add_lifecycle_rule(
            max_image_count=5,
            rule_priority=2,
            description="Keep last 5 images",
        )

        codebuild_source_bucket = s3.Bucket.from_bucket_name(
            self, "TrellisCodeBuildSourceBucket",
            config.CODEBUILD_SOURCE_BUCKET,
        )

        trellis_codebuild_role = iam.Role(
            self, "TrellisCodeBuildRole",
            assumed_by=iam.ServicePrincipal("codebuild.amazonaws.com"),
        )
        self.ecr_repo.grant_pull_push(trellis_codebuild_role)
        codebuild_source_bucket.grant_read(trellis_codebuild_role)
        trellis_codebuild_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["ecr:GetAuthorizationToken"],
                resources=["*"],
            )
        )
        trellis_codebuild_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["ssm:GetParameter", "ssm:GetParameters"],
                resources=[
                    f"arn:aws:ssm:{self.region}:{self.account}:parameter{config.SSM_HF_TOKEN_TRELLIS_PATH}",
                ],
            )
        )
        trellis_codebuild_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "logs:CreateLogGroup",
                    "logs:CreateLogStream",
                    "logs:PutLogEvents",
                ],
                resources=["*"],
            )
        )

        self.trellis_codebuild_project = codebuild.Project(
            self, "TrellisBuildProject",
            project_name=config.CODEBUILD_TRELLIS_PROJECT,
            role=trellis_codebuild_role,
            environment=codebuild.BuildEnvironment(
                build_image=codebuild.LinuxBuildImage.STANDARD_7_0,
                compute_type=codebuild.ComputeType.X2_LARGE,
                privileged=True,  # Docker-in-Docker
                environment_variables={
                    "ECR_REGISTRY": codebuild.BuildEnvironmentVariable(
                        value=f"{self.account}.dkr.ecr.{self.region}.amazonaws.com"
                    ),
                    "IMAGE_REPO_NAME": codebuild.BuildEnvironmentVariable(
                        value=config.TRELLIS_ECR_REPO_NAME
                    ),
                    "IMAGE_TAG": codebuild.BuildEnvironmentVariable(
                        value="latest"
                    ),
                    "AWS_DEFAULT_REGION": codebuild.BuildEnvironmentVariable(
                        value=self.region
                    ),
                    # Pass the (overridable) SSM token path so the buildspec
                    # reads the same parameter that setup_prerequisites created
                    # and the IAM policy below is scoped to — not a hardcoded path.
                    "SSM_HF_TOKEN_TRELLIS_PATH": codebuild.BuildEnvironmentVariable(
                        value=config.SSM_HF_TOKEN_TRELLIS_PATH
                    ),
                },
            ),
            source=codebuild.Source.s3(
                bucket=codebuild_source_bucket,
                path="trellis-source.zip",
            ),
            build_spec=codebuild.BuildSpec.from_source_filename("buildspec.yml"),
            timeout=Duration.hours(3),  # TRELLIS build typically takes 40–60 min
            logging=codebuild.LoggingOptions(
                cloud_watch=codebuild.CloudWatchLoggingOptions(
                    log_group=logs.LogGroup(
                        self, "TrellisCodeBuildLogGroup",
                        log_group_name=f"/aws/codebuild/{config.CODEBUILD_TRELLIS_PROJECT}",
                        retention=logs.RetentionDays.ONE_WEEK,
                        removal_policy=RemovalPolicy.DESTROY,
                    )
                )
            ),
        )

        lambda_role = iam.Role(
            self, "TrellisLambdaRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AWSLambdaBasicExecutionRole"
                )
            ]
        )

        s3_get_resources = [
            f"arn:aws:s3:::{config.TRELLIS_INPUT_BUCKET}/*",
            f"arn:aws:s3:::{config.TRELLIS_INPUT_BUCKET}",
        ]
        if cdk_bucket_name:
            s3_get_resources.append(f"arn:aws:s3:::{cdk_bucket_name}/*")
            s3_get_resources.append(f"arn:aws:s3:::{cdk_bucket_name}")

        lambda_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["s3:GetObject"],
                resources=s3_get_resources,
            )
        )

        lambda_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["s3:PutObject"],
                resources=[
                    f"arn:aws:s3:::{config.ASYNC_BUCKET}/*",
                    f"arn:aws:s3:::{config.ASYNC_BUCKET}",
                ]
            )
        )

        lambda_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "sagemaker:InvokeEndpointAsync",
                ],
                resources=[
                    f"arn:aws:sagemaker:{self.region}:{self.account}:endpoint/{trellis_endpoint_name}"
                ]
            )
        )

        trigger_dlq = sqs.Queue(
            self, "TrellisTriggerDLQ",
            queue_name="sketch-to-3d-trellis-trigger-dlq",
            retention_period=Duration.days(14),
            encryption=sqs.QueueEncryption.SQS_MANAGED,
        )

        self.trigger_lambda = lambda_.Function(
            self, "TrellisTriggerLambda",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="handler.handler",
            code=lambda_.Code.from_asset(
                os.path.join(os.path.dirname(__file__), "../lambdas/trellis_trigger")
            ),
            timeout=Duration.seconds(30),
            memory_size=256,
            environment={
                "TRELLIS_ENDPOINT_NAME": trellis_endpoint_name,
                "TRELLIS_ASYNC_BUCKET": config.ASYNC_BUCKET,
                "CDK_BUCKET": cdk_bucket_name,
                "TRELLIS_USE_SAGEMAKER": str(getattr(config, "TRELLIS_USE_SAGEMAKER", True)).lower(),
            },
            role=lambda_role,
            dead_letter_queue=trigger_dlq,
            dead_letter_queue_enabled=True,
            retry_attempts=2,
            reserved_concurrent_executions=3,
            log_retention=logs.RetentionDays.ONE_WEEK,
        )

        # This stack owns all notifications on TRELLIS_INPUT_BUCKET to avoid
        # PutBucketNotificationConfiguration conflicts across stacks.
        trellis_input_bucket = s3.Bucket.from_bucket_name(
            self, "TrellisInputBucket",
            config.TRELLIS_INPUT_BUCKET,
        )

        trellis_input_bucket.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.LambdaDestination(self.trigger_lambda),
            s3.NotificationKeyFilter(suffix=".png"),
        )

        trellis_dlq_alarm = cloudwatch.Alarm(
            self, "TrellisDLQAlarm",
            metric=trigger_dlq.metric_approximate_number_of_messages_visible(),
            threshold=1,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            alarm_description="Messages in Trellis DLQ — indicates failed trellis_trigger Lambda invocations",
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )
        trellis_dlq_alarm.add_alarm_action(cloudwatch_actions.SnsAction(alert_topic))

        Tags.of(self).add("Project", "sketch-to-3d")
        Tags.of(self).add("Environment", "production")
        Tags.of(self).add("ManagedBy", "CDK")
