import { defineBackend } from "@aws-amplify/backend";
import * as cdk from "aws-cdk-lib";
import * as dynamodb from "aws-cdk-lib/aws-dynamodb";
import * as iam from "aws-cdk-lib/aws-iam";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as s3 from "aws-cdk-lib/aws-s3";

// ---------------------------------------------------------------------------
// 1. Define the Amplify backend (auth, data, etc. can be added here)
// ---------------------------------------------------------------------------

const backend = defineBackend({
  // Add Amplify auth/data resources here if needed:
  // auth,
  // data,
});

const stack = backend.createStack("ContentSafetyStack");

// ---------------------------------------------------------------------------
// 2. S3 bucket for media storage (videos, thumbnails, frames)
// ---------------------------------------------------------------------------

const mediaBucket = new s3.Bucket(stack, "ContentSafetyMediaBucket", {
  bucketName: `content-safety-media-${cdk.Aws.ACCOUNT_ID}`,
  removalPolicy: cdk.RemovalPolicy.RETAIN,
  autoDeleteObjects: false,
  versioned: false,
  lifecycleRules: [
    {
      id: "cleanup-temp-files",
      prefix: "tmp/",
      expiration: cdk.Duration.days(1),
    },
  ],
  cors: [
    {
      allowedHeaders: ["*"],
      allowedMethods: [s3.HttpMethods.GET, s3.HttpMethods.PUT],
      allowedOrigins: ["*"],
      maxAge: 3600,
    },
  ],
});

// ---------------------------------------------------------------------------
// 3. DynamoDB table for content metadata, transcripts, analysis, summaries
// ---------------------------------------------------------------------------

const metadataTable = new dynamodb.Table(stack, "ContentMetadataTable", {
  tableName: "content-metadata",
  partitionKey: { name: "content_id", type: dynamodb.AttributeType.STRING },
  billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
  removalPolicy: cdk.RemovalPolicy.RETAIN,
  pointInTimeRecoverySpecification: { pointInTimeRecoveryEnabled: true },
});

metadataTable.addGlobalSecondaryIndex({
  indexName: "record-type-index",
  partitionKey: { name: "record_type", type: dynamodb.AttributeType.STRING },
  sortKey: { name: "content_id", type: dynamodb.AttributeType.STRING },
  projectionType: dynamodb.ProjectionType.ALL,
});

// ---------------------------------------------------------------------------
// 4. Lambda layer for ffmpeg binary (needed for audio/frame extraction)
// ---------------------------------------------------------------------------

const ffmpegLayer = new lambda.LayerVersion(stack, "FfmpegLayer", {
  code: lambda.Code.fromAsset("layers/ffmpeg"),
  compatibleRuntimes: [lambda.Runtime.PYTHON_3_12],
  description: "ffmpeg binary for audio extraction and frame extraction",
});

// ---------------------------------------------------------------------------
// 5. Lambda function — FastAPI app wrapped with Mangum
// ---------------------------------------------------------------------------

const apiFunction = new lambda.Function(stack, "ContentSafetyApiFunction", {
  functionName: "content-safety-api",
  runtime: lambda.Runtime.PYTHON_3_12,
  handler: "lambda_handler.handler",
  code: lambda.Code.fromAsset(".", {
    exclude: [
      "node_modules",
      "amplify",
      "venv",
      ".venv",
      ".git",
      "__pycache__",
      "*.md",
      "layers",
      "deploy.sh",
    ],
  }),
  layers: [ffmpegLayer],
  memorySize: 1024,
  timeout: cdk.Duration.minutes(5),
  ephemeralStorageSize: cdk.Size.mebibytes(1024),
  environment: {
    AWS_REGION_NAME: cdk.Aws.REGION,
    S3_BUCKET_NAME: mediaBucket.bucketName,
    DYNAMODB_TABLE_NAME: metadataTable.tableName,
    DOWNLOAD_DIR: "/tmp/downloads",
    LOG_LEVEL: "INFO",
    // API keys are set via deploy.sh or the Amplify console — never hardcoded
    ASSEMBLYAI_API_KEY: "",
    SIGHTENGINE_API_USER: "",
    SIGHTENGINE_API_SECRET: "",
    ANTHROPIC_API_KEY: "",
  },
});

// ---------------------------------------------------------------------------
// 6. Grant permissions
// ---------------------------------------------------------------------------

mediaBucket.grantReadWrite(apiFunction);
metadataTable.grantReadWriteData(apiFunction);

apiFunction.addToRolePolicy(
  new iam.PolicyStatement({
    effect: iam.Effect.ALLOW,
    actions: ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
    resources: ["*"],
  })
);

// ---------------------------------------------------------------------------
// 7. Lambda Function URL (public HTTPS endpoint, no API Gateway needed)
// ---------------------------------------------------------------------------

const functionUrl = apiFunction.addFunctionUrl({
  authType: lambda.FunctionUrlAuthType.NONE,
  cors: {
    allowedOrigins: ["*"],
    allowedMethods: [lambda.HttpMethod.ALL],
    allowedHeaders: ["*"],
    maxAge: cdk.Duration.hours(1),
  },
});

// ---------------------------------------------------------------------------
// 8. Outputs
// ---------------------------------------------------------------------------

new cdk.CfnOutput(stack, "ApiEndpoint", {
  value: functionUrl.url,
  description: "Content Safety API endpoint URL",
});

new cdk.CfnOutput(stack, "MediaBucketName", {
  value: mediaBucket.bucketName,
  description: "S3 bucket for media storage",
});

new cdk.CfnOutput(stack, "MetadataTableName", {
  value: metadataTable.tableName,
  description: "DynamoDB table for content metadata",
});
