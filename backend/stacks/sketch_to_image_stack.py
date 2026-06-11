"""Shared infrastructure: VPC, S3, ECR, IAM, CloudWatch, and CodeBuild for SageMaker endpoints."""
from aws_cdk import (
    Duration,
    Stack,
    Tags,
    RemovalPolicy,
    CfnOutput,
    aws_s3 as s3,
    aws_ecr as ecr,
    aws_iam as iam,
    aws_ec2 as ec2,
    aws_logs as logs,
    aws_sns as sns,
    aws_sns_subscriptions as subscriptions,
    aws_codebuild as codebuild,
    aws_cloudtrail as cloudtrail,
)
from constructs import Construct
import config


class SketchToImageStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        Tags.of(self).add("Project", "sketch-to-3d")
        Tags.of(self).add("Environment", "production")
        Tags.of(self).add("ManagedBy", "CDK")

        self.alert_topic = sns.Topic(
            self,
            "AlertTopic",
            topic_name="sketch-to-3d-alerts",
            display_name="Sketch-to-3D Alerts",
        )
        # Skip the placeholder so fresh deploys do not create pending
        # ops@example.com subscriptions.
        if config.ALERT_EMAIL and config.ALERT_EMAIL != "ops@example.com":
            self.alert_topic.add_subscription(
                subscriptions.EmailSubscription(config.ALERT_EMAIL)
            )

        self.vpc = ec2.Vpc(
            self,
            "Sketch3DVpc",
            max_azs=2,
            nat_gateways=1,
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    name="Private",
                    subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
                    cidr_mask=24,
                ),
                ec2.SubnetConfiguration(
                    name="Public",
                    subnet_type=ec2.SubnetType.PUBLIC,
                    cidr_mask=24,
                ),
            ],
        )

        self.vpc.add_gateway_endpoint(
            "S3Endpoint",
            service=ec2.GatewayVpcEndpointAwsService.S3,
        )

        self.vpc.add_interface_endpoint(
            "ECREndpoint",
            service=ec2.InterfaceVpcEndpointAwsService.ECR,
        )

        self.vpc.add_interface_endpoint(
            "ECRDockerEndpoint",
            service=ec2.InterfaceVpcEndpointAwsService.ECR_DOCKER,
        )

        self.vpc.add_interface_endpoint(
            "SageMakerRuntimeEndpoint",
            service=ec2.InterfaceVpcEndpointAwsService.SAGEMAKER_RUNTIME,
        )

        self.sagemaker_sg = ec2.SecurityGroup(
            self,
            "Sketch3DSageMakerSG",
            vpc=self.vpc,
            description="Security group for Sketch-to-3D SageMaker endpoints",
            allow_all_outbound=True,
        )

        # Inbound only from within VPC; no public access.
        self.sagemaker_sg.add_ingress_rule(
            peer=ec2.Peer.ipv4(self.vpc.vpc_cidr_block),
            connection=ec2.Port.tcp(443),
            description="Allow HTTPS from VPC",
        )

        self.bucket = s3.Bucket(
            self,
            "Sketch3DBucket",
            removal_policy=RemovalPolicy.RETAIN,
            encryption=s3.BucketEncryption.S3_MANAGED,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            enforce_ssl=True,
            versioned=True,
            cors=[
                s3.CorsRule(
                    allowed_methods=[s3.HttpMethods.GET, s3.HttpMethods.PUT, s3.HttpMethods.POST],
                    allowed_origins=config.CORS_ORIGINS,
                    allowed_headers=["*"],
                )
            ],
        )

        trail_log_group = logs.LogGroup(
            self,
            "CloudTrailLogGroup",
            log_group_name="/aws/cloudtrail/sketch-to-3d",
            retention=logs.RetentionDays.THREE_MONTHS,
            removal_policy=RemovalPolicy.DESTROY,
        )

        trail = cloudtrail.Trail(
            self,
            "Sketch3DTrail",
            trail_name="sketch-to-3d-audit",
            send_to_cloud_watch_logs=True,
            cloud_watch_log_group=trail_log_group,
            is_multi_region_trail=False,
            include_global_service_events=True,
            management_events=cloudtrail.ReadWriteType.ALL,
        )

        # Audit attribution for AI-generated content uploaded to the bucket.
        trail.add_s3_event_selector(
            [cloudtrail.S3EventSelector(bucket=self.bucket)],
            read_write_type=cloudtrail.ReadWriteType.ALL,
            include_management_events=False,
        )

        self.ecr_repo = ecr.Repository(
            self,
            "SketchToImageRepo",
            repository_name=config.ECR_REPO_NAME,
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

        self.sagemaker_role = iam.Role(
            self,
            "SageMakerExecutionRole",
            assumed_by=iam.ServicePrincipal("sagemaker.amazonaws.com"),
        )

        self.bucket.grant_read_write(self.sagemaker_role)
        self.ecr_repo.grant_pull(self.sagemaker_role)

        # TRELLIS ECR repo lives in TrellisStack; scoped policy avoids the
        # cross-stack dependency that grant_pull would create.
        self.sagemaker_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "ecr:BatchGetImage",
                    "ecr:GetDownloadUrlForLayer",
                    "ecr:BatchCheckLayerAvailability",
                ],
                resources=[
                    f"arn:aws:ecr:{self.region}:{self.account}:repository/{config.TRELLIS_ECR_REPO_NAME}",
                ],
            )
        )
        # ecr:GetAuthorizationToken is a wildcard-only action.
        self.sagemaker_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["ecr:GetAuthorizationToken"],
                resources=["*"],
            )
        )

        # SageMaker Async Inference requires s3:ListBucket on the output
        # bucket (ASYNC_BUCKET below); ListBucket needs the bucket ARN with
        # no /*, while Get/PutObject need the bucket-contents ARN.
        self.sagemaker_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["s3:GetObject", "s3:PutObject"],
                resources=[
                    f"arn:aws:s3:::{config.DISPLAY_BUCKET}/*",
                    f"arn:aws:s3:::{config.TRELLIS_INPUT_BUCKET}/*",
                ],
            )
        )

        self.sagemaker_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["s3:PutObject", "s3:GetObject"],
                resources=[
                    f"arn:aws:s3:::{config.MODELS_BUCKET}/*",
                ],
            )
        )

        self.sagemaker_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["s3:GetObject", "s3:PutObject", "s3:ListBucket"],
                resources=[
                    f"arn:aws:s3:::{config.ASYNC_BUCKET}",
                    f"arn:aws:s3:::{config.ASYNC_BUCKET}/*",
                ],
            )
        )

        self.sagemaker_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "logs:CreateLogGroup",
                    "logs:CreateLogStream",
                    "logs:PutLogEvents",
                ],
                resources=[
                    f"arn:aws:logs:{self.region}:{self.account}:log-group:/aws/sagemaker/*"
                ],
            )
        )

        self.sagemaker_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "ec2:CreateNetworkInterface",
                    "ec2:CreateNetworkInterfacePermission",
                    "ec2:DeleteNetworkInterface",
                    "ec2:DeleteNetworkInterfacePermission",
                    "ec2:DescribeNetworkInterfaces",
                    "ec2:DescribeVpcs",
                    "ec2:DescribeDhcpOptions",
                    "ec2:DescribeSubnets",
                    "ec2:DescribeSecurityGroups",
                ],
                resources=["*"],
            )
        )

        self.log_group = logs.LogGroup(
            self,
            "Sketch3DSageMakerLogGroup",
            log_group_name="/aws/sagemaker/sketch-to-3d",
            retention=logs.RetentionDays.ONE_MONTH,
            removal_policy=RemovalPolicy.DESTROY,
        )

        codebuild_source_bucket = s3.Bucket.from_bucket_name(
            self, "CodeBuildSourceBucket",
            config.CODEBUILD_SOURCE_BUCKET,
        )

        codebuild_role = iam.Role(
            self, "SketchCodeBuildRole",
            assumed_by=iam.ServicePrincipal("codebuild.amazonaws.com"),
        )
        self.ecr_repo.grant_pull_push(codebuild_role)
        codebuild_source_bucket.grant_read(codebuild_role)
        codebuild_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "ecr:GetAuthorizationToken",
                ],
                resources=["*"],
            )
        )
        codebuild_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "ssm:GetParameter",
                    "ssm:GetParameters",
                ],
                resources=[
                    f"arn:aws:ssm:{self.region}:{self.account}:parameter{config.SSM_HF_TOKEN_PATH}",
                ],
            )
        )
        codebuild_role.add_to_policy(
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

        self.sketch_codebuild_project = codebuild.Project(
            self, "SketchToImageBuildProject",
            project_name=config.CODEBUILD_SKETCH_PROJECT,
            role=codebuild_role,
            environment=codebuild.BuildEnvironment(
                build_image=codebuild.LinuxBuildImage.STANDARD_7_0,
                compute_type=codebuild.ComputeType.LARGE,
                privileged=True,  # Docker-in-Docker
                environment_variables={
                    "ECR_REGISTRY": codebuild.BuildEnvironmentVariable(
                        value=f"{self.account}.dkr.ecr.{self.region}.amazonaws.com"
                    ),
                    "IMAGE_REPO_NAME": codebuild.BuildEnvironmentVariable(
                        value=config.ECR_REPO_NAME
                    ),
                    "IMAGE_TAG": codebuild.BuildEnvironmentVariable(
                        value="latest"
                    ),
                    "AWS_DEFAULT_REGION": codebuild.BuildEnvironmentVariable(
                        value=self.region
                    ),
                    # Pass the (overridable) SSM token path so the buildspec
                    # reads the same parameter the IAM policy below is scoped to.
                    "SSM_HF_TOKEN_PATH": codebuild.BuildEnvironmentVariable(
                        value=config.SSM_HF_TOKEN_PATH
                    ),
                },
            ),
            source=codebuild.Source.s3(
                bucket=codebuild_source_bucket,
                path="sketch-to-image-source.zip",
            ),
            build_spec=codebuild.BuildSpec.from_source_filename("buildspec.yml"),
            timeout=Duration.hours(2),
            logging=codebuild.LoggingOptions(
                cloud_watch=codebuild.CloudWatchLoggingOptions(
                    log_group=logs.LogGroup(
                        self, "SketchCodeBuildLogGroup",
                        log_group_name=f"/aws/codebuild/{config.CODEBUILD_SKETCH_PROJECT}",
                        retention=logs.RetentionDays.ONE_WEEK,
                        removal_policy=RemovalPolicy.DESTROY,
                    )
                )
            ),
        )

        CfnOutput(self, "BucketName", value=self.bucket.bucket_name)
        CfnOutput(self, "BucketArn", value=self.bucket.bucket_arn)
        CfnOutput(self, "ECRRepoUri", value=self.ecr_repo.repository_uri)
        CfnOutput(self, "ECRRepoName", value=self.ecr_repo.repository_name)
        CfnOutput(self, "SageMakerRoleArn", value=self.sagemaker_role.role_arn)
        CfnOutput(self, "VpcId", value=self.vpc.vpc_id)
        CfnOutput(
            self,
            "PrivateSubnetIds",
            value=",".join([s.subnet_id for s in self.vpc.private_subnets]),
        )
        CfnOutput(self, "SecurityGroupId", value=self.sagemaker_sg.security_group_id)
        CfnOutput(self, "AlertTopicArn", value=self.alert_topic.topic_arn)
        CfnOutput(
            self, "SketchCodeBuildProjectName",
            value=self.sketch_codebuild_project.project_name,
        )
