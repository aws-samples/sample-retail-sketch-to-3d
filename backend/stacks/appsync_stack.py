"""AppSync GraphQL API with DynamoDB Streams for real-time subscriptions."""
from aws_cdk import (
    Stack,
    Duration,
    CfnOutput,
    RemovalPolicy,
    Tags,
    aws_appsync as appsync,
    aws_dynamodb as dynamodb,
    aws_lambda as lambda_,
    aws_lambda_event_sources as lambda_events,
    aws_iam as iam,
    aws_logs as logs,
    aws_cognito as cognito,
    aws_s3 as s3,
    aws_s3_notifications as s3n,
    aws_sqs as sqs,
    aws_cloudwatch as cloudwatch,
    aws_sns as sns,
    aws_cloudwatch_actions as cloudwatch_actions,
)
from constructs import Construct
import os
import config


class AppSyncStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        user_pool_id: str,
        cdk_bucket_name: str,
        alert_topic_arn: str,
        **kwargs
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        alert_topic = sns.Topic.from_topic_arn(self, "AlertTopic", alert_topic_arn)

        user_pool = cognito.UserPool.from_user_pool_id(
            self, "UserPool", user_pool_id
        )

        jobs_table = dynamodb.Table(
            self, "JobsTable",
            partition_key=dynamodb.Attribute(
                name="jobId",
                type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            point_in_time_recovery=True,
            time_to_live_attribute="ttl",
            stream=dynamodb.StreamViewType.NEW_AND_OLD_IMAGES,
            removal_policy=RemovalPolicy.RETAIN,
        )

        jobs_table.add_global_secondary_index(
            index_name="imageKey-index",
            partition_key=dynamodb.Attribute(
                name="imageKey",
                type=dynamodb.AttributeType.STRING,
            ),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        schema = appsync.SchemaFile.from_asset(
            os.path.join(os.path.dirname(__file__), "../graphql/schema.graphql")
        )

        api = appsync.GraphqlApi(
            self, "Sketch3DApi",
            name="sketch-to-3d-api",
            definition=appsync.Definition.from_schema(schema),
            authorization_config=appsync.AuthorizationConfig(
                default_authorization=appsync.AuthorizationMode(
                    authorization_type=appsync.AuthorizationType.USER_POOL,
                    user_pool_config=appsync.UserPoolConfig(
                        user_pool=user_pool
                    )
                ),
                additional_authorization_modes=[
                    appsync.AuthorizationMode(
                        authorization_type=appsync.AuthorizationType.IAM
                    )
                ]
            ),
            log_config=appsync.LogConfig(
                field_log_level=appsync.FieldLogLevel.ERROR,
            ),
            xray_enabled=True,
        )

        ddb_source = api.add_dynamo_db_data_source(
            "JobsDataSource",
            jobs_table
        )

        ddb_source.create_resolver(
            "GetJobResolver",
            type_name="Query",
            field_name="getJob",
            request_mapping_template=appsync.MappingTemplate.dynamo_db_get_item(
                "jobId", "jobId"
            ),
            response_mapping_template=appsync.MappingTemplate.dynamo_db_result_item(),
        )

        ddb_source.create_resolver(
            "CreateJobResolver",
            type_name="Mutation",
            field_name="createJob",
            request_mapping_template=appsync.MappingTemplate.from_string("""
#set($status = $util.defaultIfNull($ctx.args.status, "PENDING"))
#set($now = $util.time.nowISO8601())
#set($ttlVal = $util.time.nowEpochSeconds() + 86400)
#set($attrs = {
    "status": $util.dynamodb.toDynamoDB($status),
    "createdAt": $util.dynamodb.toDynamoDB($now),
    "updatedAt": $util.dynamodb.toDynamoDB($now),
    "ttl": $util.dynamodb.toDynamoDB($ttlVal)
})
## Capture cognitoSub for per-user subscription filtering and SMS notifications.
#if($ctx.identity && $ctx.identity.sub)
  $util.qr($attrs.put("cognitoSub", $util.dynamodb.toDynamoDB($ctx.identity.sub)))
#end

{
    "version": "2017-02-28",
    "operation": "PutItem",
    "key": {
        "jobId": $util.dynamodb.toDynamoDBJson($ctx.args.jobId)
    },
    "attributeValues": $util.toJson($attrs)
}
            """),
            response_mapping_template=appsync.MappingTemplate.dynamo_db_result_item(),
        )

        ddb_source.create_resolver(
            "UpdateJobResolver",
            type_name="Mutation",
            field_name="updateJob",
            request_mapping_template=appsync.MappingTemplate.from_string("""
## Build update expression dynamically to preserve existing fields.
#set($expNames = {"#status": "status"})
#set($expValues = {":status": $util.dynamodb.toDynamoDB($ctx.args.input.status)})
#set($updateExp = "SET #status = :status, updatedAt = :updatedAt, #ttl = :ttl")

$util.qr($expNames.put("#ttl", "ttl"))
$util.qr($expValues.put(":updatedAt", $util.dynamodb.toDynamoDB($util.time.nowISO8601())))
#set($ttlVal = $util.time.nowEpochSeconds() + 86400)
$util.qr($expValues.put(":ttl", $util.dynamodb.toDynamoDB($ttlVal)))

#if($ctx.args.input.imageUrl)
  #set($updateExp = "$updateExp, imageUrl = :imageUrl")
  $util.qr($expValues.put(":imageUrl", $util.dynamodb.toDynamoDB($ctx.args.input.imageUrl)))
#end

#if($ctx.args.input.modelUrl)
  #set($updateExp = "$updateExp, modelUrl = :modelUrl")
  $util.qr($expValues.put(":modelUrl", $util.dynamodb.toDynamoDB($ctx.args.input.modelUrl)))
#end

#if($ctx.args.input.videoUrl)
  #set($updateExp = "$updateExp, videoUrl = :videoUrl")
  $util.qr($expValues.put(":videoUrl", $util.dynamodb.toDynamoDB($ctx.args.input.videoUrl)))
#end

#if($ctx.args.input.videoS3Key)
  #set($updateExp = "$updateExp, videoS3Key = :videoS3Key")
  $util.qr($expValues.put(":videoS3Key", $util.dynamodb.toDynamoDB($ctx.args.input.videoS3Key)))
#end

#if($ctx.args.input.metadata)
  #set($updateExp = "$updateExp, metadata = :metadata")
  $util.qr($expValues.put(":metadata", $util.dynamodb.toDynamoDB($ctx.args.input.metadata)))
#end

#if($ctx.args.input.errorMessage)
  #set($updateExp = "$updateExp, errorMessage = :errorMessage")
  $util.qr($expValues.put(":errorMessage", $util.dynamodb.toDynamoDB($ctx.args.input.errorMessage)))
#end

#if($ctx.args.input.variantUrls)
  #set($updateExp = "$updateExp, variantUrls = :variantUrls")
  $util.qr($expValues.put(":variantUrls", $util.dynamodb.toDynamoDB($ctx.args.input.variantUrls)))
#end

#if($ctx.args.input.variantMeta)
  #set($updateExp = "$updateExp, variantMeta = :variantMeta")
  $util.qr($expValues.put(":variantMeta", $util.dynamodb.toDynamoDB($ctx.args.input.variantMeta)))
#end

## Re-persist cognitoSub when supplied so it is present in $ctx.result (the
## payload AppSync evaluates the onJobUpdate subscription filter against).
#if($ctx.args.input.cognitoSub)
  #set($updateExp = "$updateExp, cognitoSub = :cognitoSub")
  $util.qr($expValues.put(":cognitoSub", $util.dynamodb.toDynamoDB($ctx.args.input.cognitoSub)))
#end

{
    "version": "2017-02-28",
    "operation": "UpdateItem",
    "key": {
        "jobId": $util.dynamodb.toDynamoDBJson($ctx.args.input.jobId)
    },
    "update": {
        "expression": "$updateExp",
        "expressionNames": $util.toJson($expNames),
        "expressionValues": $util.toJson($expValues)
    }
}
            """),
            response_mapping_template=appsync.MappingTemplate.dynamo_db_result_item(),
        )

        none_source = api.add_none_data_source("CaptureNoneDataSource")
        none_source.create_resolver(
            "CaptureCompletedResolver",
            type_name="Mutation",
            field_name="captureCompleted",
            request_mapping_template=appsync.MappingTemplate.from_string("""{
    "version": "2018-05-29",
    "payload": {
        "sessionId": $util.toJson($ctx.args.sessionId),
        "status": "COMPLETED",
        "s3Key": $util.toJson($ctx.args.s3Key)
    }
}"""),
            response_mapping_template=appsync.MappingTemplate.from_string(
                "$util.toJson($ctx.result)"
            ),
        )

        # Server-side Enhanced Subscription Filter. The filters below are AND-ed:
        #  - cognitoSub eq the subscriber's identity -> a user only ever receives
        #    their own jobs' events (knowing another user's jobId is not enough).
        #  - jobId eq the subscription's jobId argument -> each onJobUpdate(jobId)
        #    subscription receives ONLY that job's events. Without this, a user
        #    running two concurrent jobs gets BOTH jobs' updates on EACH
        #    subscription, and the client cross-applies them (wrong thumbnail /
        #    status landing on the wrong job card).
        subscription_source = api.add_none_data_source("SubscriptionFilterDataSource")
        subscription_source.create_resolver(
            "OnJobUpdateFilterResolver",
            type_name="Subscription",
            field_name="onJobUpdate",
            request_mapping_template=appsync.MappingTemplate.from_string("""{
    "version": "2018-05-29",
    "payload": {}
}"""),
            response_mapping_template=appsync.MappingTemplate.from_string("""
$extensions.setSubscriptionFilter({
    "filterGroup": [
        {
            "filters": [
                {
                    "fieldName": "cognitoSub",
                    "operator": "eq",
                    "value": "$ctx.identity.sub"
                },
                {
                    "fieldName": "jobId",
                    "operator": "eq",
                    "value": "$ctx.args.jobId"
                }
            ]
        }
    ]
})
$util.toJson(null)
"""),
        )

        # Bedrock cross-region inference profile prefix is region-locked:
        # "us." works in us-east-*; eu-* must override with an "eu." profile,
        # ap-* with "apac.", etc.
        bedrock_model_id = os.environ.get(
            "BEDROCK_MODEL_ID",
            "us.anthropic.claude-haiku-4-5-20251001-v1:0",
        )
        bedrock_profile_prefix = bedrock_model_id.split(".", 1)[0]

        analyze_lambda = lambda_.Function(
            self, "AnalyzeSketchLambda",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="handler.handler",
            code=lambda_.Code.from_asset(
                os.path.join(os.path.dirname(__file__), "../lambdas/analyze_sketch"),
                exclude=["test_*.py", "__pycache__"],
            ),
            timeout=Duration.seconds(10),
            memory_size=128,
            environment={
                "BEDROCK_MODEL_ID": bedrock_model_id,
            },
            log_retention=logs.RetentionDays.ONE_WEEK,
        )

        analyze_lambda.add_to_role_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["bedrock:InvokeModel"],
                resources=[
                    "arn:aws:bedrock:*::foundation-model/anthropic.claude-*",
                    f"arn:aws:bedrock:*:{self.account}:inference-profile/{bedrock_profile_prefix}.anthropic.claude-*",
                ],
            )
        )

        analyze_source = api.add_lambda_data_source(
            "AnalyzeSketchDataSource",
            analyze_lambda,
        )

        analyze_source.create_resolver(
            "AnalyzeSketchResolver",
            type_name="Mutation",
            field_name="analyzeSketch",
        )

        publish_dlq = sqs.Queue(
            self, "PublishUpdateDLQ",
            queue_name="sketch-to-3d-publish-update-dlq",
            retention_period=Duration.days(14),
            encryption=sqs.QueueEncryption.SQS_MANAGED,
        )
        publish_lambda = lambda_.Function(
            self, "PublishUpdateLambda",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="handler.handler",
            code=lambda_.Code.from_asset(
                os.path.join(os.path.dirname(__file__), "../lambdas/publish_update")
            ),
            timeout=Duration.seconds(120),
            memory_size=256,
            reserved_concurrent_executions=5,
            environment={
                "JOBS_TABLE": jobs_table.table_name,
                "CDK_BUCKET": cdk_bucket_name,
                "MODELS_BUCKET": config.MODELS_BUCKET,
                "USER_BUCKET": config.USER_UPLOADS_BUCKET,
                "COGNITO_USER_POOL_ID": user_pool_id,
            },
            dead_letter_queue=publish_dlq,
            dead_letter_queue_enabled=True,
            retry_attempts=2,
            log_retention=logs.RetentionDays.ONE_WEEK,
        )

        jobs_table.grant_read_write_data(publish_lambda)

        # SMS via direct-to-phone sns:Publish has no topic ARN to scope to,
        # and sns:Protocol is only populated for topic publishes — so "*" is
        # the only workable resource. The handler only ever calls
        # sns.publish(PhoneNumber=...).
        publish_lambda.add_to_role_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["sns:Publish"],
                resources=["*"],
            )
        )
        publish_lambda.add_to_role_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["cognito-idp:AdminGetUser"],
                resources=[user_pool.user_pool_arn],
            )
        )

        stream_dlq = sqs.Queue(
            self, "StreamHandlerDLQ",
            queue_name="sketch-to-3d-stream-handler-dlq",
            retention_period=Duration.days(14),
            encryption=sqs.QueueEncryption.SQS_MANAGED,
        )

        stream_lambda = lambda_.Function(
            self, "StreamHandlerLambda",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="handler.handler",
            code=lambda_.Code.from_asset(
                os.path.join(os.path.dirname(__file__), "../lambdas/stream_handler")
            ),
            timeout=Duration.seconds(60),
            memory_size=256,
            reserved_concurrent_executions=5,
            environment={
                "APPSYNC_API_URL": api.graphql_url,
            },
            log_retention=logs.RetentionDays.ONE_WEEK,
        )

        stream_lambda.add_to_role_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["appsync:GraphQL"],
                resources=[f"{api.arn}/*"]
            )
        )

        stream_lambda.add_event_source(
            lambda_events.DynamoEventSource(
                jobs_table,
                starting_position=lambda_.StartingPosition.LATEST,
                batch_size=1,
                retry_attempts=3,
                on_failure=lambda_events.SqsDlq(stream_dlq),
            )
        )

        publish_dlq_alarm = cloudwatch.Alarm(
            self, "PublishUpdateDLQAlarm",
            metric=publish_dlq.metric_approximate_number_of_messages_visible(),
            threshold=1,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            alarm_description="Messages in PublishUpdate DLQ — indicates failed publish_update Lambda invocations",
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )
        publish_dlq_alarm.add_alarm_action(cloudwatch_actions.SnsAction(alert_topic))

        stream_dlq_alarm = cloudwatch.Alarm(
            self, "StreamHandlerDLQAlarm",
            metric=stream_dlq.metric_approximate_number_of_messages_visible(),
            threshold=1,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            alarm_description="Messages in StreamHandler DLQ — indicates failed stream_handler Lambda invocations",
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )
        stream_dlq_alarm.add_alarm_action(cloudwatch_actions.SnsAction(alert_topic))

        for fn_id, fn in [
            ("PublishUpdate", publish_lambda),
            ("StreamHandler", stream_lambda),
            ("AnalyzeSketch", analyze_lambda),
        ]:
            alarm = cloudwatch.Alarm(
                self, f"{fn_id}ErrorsAlarm",
                metric=fn.metric_errors(period=Duration.minutes(5)),
                threshold=5,
                evaluation_periods=1,
                comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
                alarm_description=f"{fn_id} Lambda errors — investigate logs",
                treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
            )
            alarm.add_alarm_action(cloudwatch_actions.SnsAction(alert_topic))

        for fn_id, fn in [
            ("PublishUpdate", publish_lambda),
            ("StreamHandler", stream_lambda),
        ]:
            alarm = cloudwatch.Alarm(
                self, f"{fn_id}ThrottlesAlarm",
                metric=fn.metric_throttles(period=Duration.minutes(5)),
                threshold=1,
                evaluation_periods=1,
                comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
                alarm_description=f"{fn_id} Lambda throttled — concurrency limit hit",
                treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
            )
            alarm.add_alarm_action(cloudwatch_actions.SnsAction(alert_topic))

        # Throttles on a pay-per-request table indicate hot partition keys.
        jobs_throttle_alarm = cloudwatch.Alarm(
            self, "JobsTableThrottleAlarm",
            metric=cloudwatch.Metric(
                namespace="AWS/DynamoDB",
                metric_name="ThrottledRequests",
                dimensions_map={"TableName": jobs_table.table_name},
                statistic="Sum",
                period=Duration.minutes(5),
            ),
            threshold=1,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            alarm_description="Jobs table throttled — check for hot partition keys",
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )
        jobs_throttle_alarm.add_alarm_action(cloudwatch_actions.SnsAction(alert_topic))

        appsync_5xx_alarm = cloudwatch.Alarm(
            self, "AppSync5XXAlarm",
            metric=cloudwatch.Metric(
                namespace="AWS/AppSync",
                metric_name="5XXError",
                dimensions_map={"GraphQLAPIId": api.api_id},
                statistic="Sum",
                period=Duration.minutes(5),
            ),
            threshold=5,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            alarm_description="AppSync API 5XX errors — downstream resolver failures",
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )
        appsync_5xx_alarm.add_alarm_action(cloudwatch_actions.SnsAction(alert_topic))

        async_bucket = s3.Bucket.from_bucket_name(
            self, "AsyncBucket",
            config.ASYNC_BUCKET
        )

        images_bucket = s3.Bucket.from_bucket_name(
            self, "ImagesBucket",
            config.TRELLIS_INPUT_BUCKET
        )

        cdk_bucket = s3.Bucket.from_bucket_name(
            self, "CdkBucket",
            cdk_bucket_name
        )

        publish_lambda.add_to_role_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["s3:GetObject", "s3:ListBucket"],
                resources=[
                    async_bucket.bucket_arn,
                    f"{async_bucket.bucket_arn}/*",
                    images_bucket.bucket_arn,
                    f"{images_bucket.bucket_arn}/*",
                    cdk_bucket.bucket_arn,
                    f"{cdk_bucket.bucket_arn}/*",
                ]
            )
        )

        async_bucket.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.LambdaDestination(publish_lambda),
            s3.NotificationKeyFilter(prefix="async-inference/output/", suffix=".out")
        )

        async_bucket.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.LambdaDestination(publish_lambda),
            s3.NotificationKeyFilter(prefix="async-inference/failure/", suffix=".out")
        )

        # Trellis failure only — success is signalled by the GLB/MP4 triggers
        # below, since the container uploads those directly to S3.
        async_bucket.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.LambdaDestination(publish_lambda),
            s3.NotificationKeyFilter(prefix="trellis-inference/failure/", suffix=".out")
        )

        models_bucket = s3.Bucket.from_bucket_name(
            self, "ModelsBucket",
            config.MODELS_BUCKET
        )

        publish_lambda.add_to_role_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["s3:GetObject", "s3:ListBucket"],
                resources=[
                    models_bucket.bucket_arn,
                    f"{models_bucket.bucket_arn}/*",
                ]
            )
        )

        models_bucket.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.LambdaDestination(publish_lambda),
            s3.NotificationKeyFilter(prefix="models/", suffix=".glb")
        )

        models_bucket.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.LambdaDestination(publish_lambda),
            s3.NotificationKeyFilter(prefix="videos/", suffix=".mp4")
        )

        # Separate from TRELLIS_INPUT_BUCKET to avoid double-triggering
        display_bucket = s3.Bucket.from_bucket_name(
            self, "DisplayBucket",
            config.DISPLAY_BUCKET
        )

        publish_lambda.add_to_role_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["s3:GetObject", "s3:ListBucket"],
                resources=[
                    display_bucket.bucket_arn,
                    f"{display_bucket.bucket_arn}/*",
                ]
            )
        )

        # Display image triggers early publish so the UI shows the image
        # before 3D generation completes.
        display_bucket.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.LambdaDestination(publish_lambda),
            s3.NotificationKeyFilter(suffix="_display.png")
        )

        # TRELLIS 3D generation is triggered from TRELLIS_INPUT_BUCKET; that
        # notification is owned by TrellisStack to avoid bucket-notification
        # conflicts.

        user_bucket = s3.Bucket.from_bucket_name(
            self, "UserBucket",
            config.USER_UPLOADS_BUCKET
        )

        publish_lambda.add_to_role_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["s3:PutObject", "s3:GetObject"],
                resources=[
                    f"{user_bucket.bucket_arn}/public/users/*/outputs/*",
                ]
            )
        )

        Tags.of(self).add("Project", "sketch-to-3d")
        Tags.of(self).add("Environment", "production")
        Tags.of(self).add("ManagedBy", "CDK")

        self.api = api
        self.api_url = api.graphql_url
        self.api_id = api.api_id
        self.jobs_table = jobs_table
        self.publish_lambda = publish_lambda
        self.stream_lambda = stream_lambda

        CfnOutput(self, "GraphQLApiUrl", value=api.graphql_url)
        CfnOutput(self, "GraphQLApiId", value=api.api_id)
        CfnOutput(self, "JobsTableName", value=jobs_table.table_name)
        CfnOutput(self, "StreamLambdaName", value=stream_lambda.function_name)
