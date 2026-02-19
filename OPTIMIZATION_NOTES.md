# 4. Short Optimization Notes

## How to Reduce Latency

The current pipeline processes each stage sequentially and makes blocking calls to external APIs. Several strategies can bring end-to-end latency from minutes down to seconds.

### 1. Parallelize Visual and Text Analysis

Currently `AnalysisService.analyze()` runs visual analysis (frame extraction + Sightengine) and text analysis (Sightengine + keyword detection) sequentially. These two branches are independent and can run concurrently:

```python
import asyncio

visual_task = asyncio.create_task(self._run_visual(video_path))
text_task = asyncio.create_task(self._run_text(content, content_id))
visual_result, text_result = await asyncio.gather(visual_task, text_task)
```

**Expected improvement:** ~40-50% reduction in analysis stage latency, since visual and text analysis currently take similar time.

### 2. Concurrent Frame Uploads to Sightengine

Frames are currently analyzed one-by-one in a `for` loop. Sightengine's API supports concurrent requests. Using `asyncio.gather()` or a `ThreadPoolExecutor` with a concurrency limit of 5-10 would process all frames in parallel:

```python
from concurrent.futures import ThreadPoolExecutor, as_completed

with ThreadPoolExecutor(max_workers=8) as pool:
    futures = {pool.submit(self.analyze_image, path): path for path in frame_paths}
    for future in as_completed(futures):
        results.append(future.result())
```

**Expected improvement:** For a 79-second video (16 frames), frame analysis drops from ~16 x 2s = 32s sequential to ~4s with 8 workers.

### 3. Adaptive Frame Sampling

Instead of extracting frames at a fixed 5-second interval, use scene-change detection to only extract visually distinct frames. ffmpeg supports this natively:

```bash
ffmpeg -i video.mp4 -vf "select='gt(scene,0.3)'" -vsync vfr frame_%04d.jpg
```

This reduces the number of frames (and Sightengine API calls) while maintaining analysis quality. A 79-second talking-head video might drop from 16 frames to 4-6.

### 4. Pipeline Orchestration With a Single Endpoint

Add a `POST /api/v1/pipeline` endpoint that chains all four stages in one request, eliminating HTTP round-trips and enabling the server to stream partial results:

```
Client → POST /pipeline {url}
         → ingest → transcribe → analyze → summarize
         ← SSE stream: {stage: "ingest", result: ...}
         ← SSE stream: {stage: "transcribe", result: ...}
         ← SSE stream: {stage: "analyze", result: ...}
         ← SSE stream: {stage: "summarize", result: ...}
```

### 5. Pre-warm Service Singletons

Services are currently lazy-initialized on first request (cold start adds 1-2s). Move initialization to a FastAPI `@app.on_event("startup")` handler to eliminate the first-request penalty.

### 6. Cache Repeated Analysis

If the same content URL is submitted twice, skip the entire pipeline and return the cached result from DynamoDB. Add an `If-None-Match` / ETag mechanism for GET endpoints.

---

## How to Control AI-Related Costs

### Current Per-Request Cost Breakdown

Based on a typical 79-second TikTok video (16 frames, ~150 words of transcript, ~500 words combined text for summary):

| Service | Operation | Unit Price | Units | Cost per Video | Pricing Source |
|---------|-----------|-----------|-------|---------------|----------------|
| **AssemblyAI** | Transcription (pre-recorded) | $0.006/min | 1.32 min | **$0.0079** | [assemblyai.com/pricing](https://assemblyai.com/pricing) |
| **AssemblyAI** | Speaker diarization (included) | $0.00 | — | **$0.00** | Included in base rate |
| **Sightengine** | Visual moderation (per frame) | $0.002/op | 16 ops | **$0.032** | [sightengine.com/pricing](https://sightengine.com/pricing) |
| **Sightengine** | Text moderation (per 1K chars) | $0.002/op | 1 op | **$0.002** | [sightengine.com/pricing](https://sightengine.com/pricing) |
| **Anthropic Claude** | Sonnet input tokens | $3.00/1M tokens | ~1,200 tokens | **$0.0036** | [docs.anthropic.com/pricing](https://docs.anthropic.com/en/docs/about-claude/pricing) |
| **Anthropic Claude** | Sonnet output tokens | $15.00/1M tokens | ~400 tokens | **$0.0060** | [docs.anthropic.com/pricing](https://docs.anthropic.com/en/docs/about-claude/pricing) |
| | | | **Total** | **~$0.051** | |

### Cost at Scale

| Volume | Videos/month | Estimated Monthly Cost | Dominant Cost |
|--------|-------------|----------------------|---------------|
| Small | 100 | ~$5 | Sightengine visual |
| Medium | 1,000 | ~$51 | Sightengine visual |
| Large | 10,000 | ~$510 | Sightengine visual |
| Enterprise | 100,000 | ~$5,100 | Sightengine visual |

Sightengine visual analysis is the largest cost driver (63% of total) because every frame is an individual API call.

### Cost Control Strategies

**1. Reduce Sightengine frame count** — The adaptive frame sampling strategy from the latency section directly cuts costs. Analyzing 6 scene-change frames instead of 16 fixed-interval frames reduces visual costs by ~60%.

**2. Use Anthropic Prompt Caching** — Claude supports prompt caching at $0.30/1M tokens (90% discount vs. $3.00 input). The system preamble and instructions (~300 tokens) are identical across requests and can be cached.

**3. Use Anthropic Batch API** — For non-real-time analysis, batch requests get a 50% discount. Process accumulated content in hourly or daily batches instead of one-by-one.

**4. Sightengine plan selection** — At 10,000+ videos/month (160,000+ frame operations), the Pro plan ($399/month for 200,000 ops at $0.0015/op overage) becomes more economical than pay-as-you-go.

**5. Skip redundant stages** — If content is text-only (no video), skip transcription and visual analysis entirely. If a transcript already exists for a `content_id`, skip re-transcription.

**6. AssemblyAI volume discounts** — At 10,000+ hours/month, negotiated rates drop to $0.003-$0.004/min (35-50% savings).

---

## What to Improve Next

### Priority 1: Migrate to GPU-Based Self-Hosted Models

The largest ongoing cost and the biggest external dependency risk is the reliance on three paid API services. Migrating to self-hosted GPU models on AWS eliminates per-request pricing, reduces vendor lock-in, and improves data privacy.

#### Proposed Architecture: Ephemeral GPU Workers

Instead of running GPU instances 24/7, spin up EC2 GPU instances on-demand for each batch of videos, then terminate them when the batch completes:

```mermaid
flowchart LR
    SQS["SQS Queue<br/>(video batch)"] --> Lambda["Lambda<br/>(orchestrator)"]
    Lambda --> EC2["EC2 g5.xlarge<br/>GPU Worker"]
    EC2 --> Whisper["faster-whisper<br/>large-v3-turbo"]
    EC2 --> LlamaGuard["LlamaGuard 3<br/>Visual + Text Moderation"]
    EC2 --> S3["Results → S3"]
    Lambda --> Terminate["Terminate Instance"]
```

- **Start:** Lambda triggers an EC2 `g5.xlarge` ($1.006/hr on-demand, $0.30/hr spot) with a pre-built AMI
- **Process:** Worker pulls videos from SQS, runs transcription + moderation locally
- **Stop:** After the queue is drained, the instance self-terminates

This "burst compute" pattern means you only pay for GPU time while processing, with zero cost during idle periods.

#### Transcription: faster-whisper (replacing AssemblyAI)

| | AssemblyAI API | Self-Hosted faster-whisper |
|---|---|---|
| **Model** | Proprietary | Whisper large-v3-turbo (open source) |
| **Speed** | ~1x real-time | ~8-13x real-time on NVIDIA A10G |
| **Cost (100 videos)** | $0.79 | ~$0.05 (3 min GPU at $1.00/hr) |
| **Cost (10K videos)** | $79.00 | ~$5.00 (5 hrs GPU at $1.00/hr) |
| **Accuracy** | High (proprietary optimizations) | Comparable (WER within 1-2% of API) |
| **Speaker diarization** | Included | Add pyannote-audio (open source) |
| **Setup** | Zero (API key) | AMI build + inference server |

**faster-whisper** uses CTranslate2 for 4x speedup over vanilla Whisper with int8 quantization. A 79-second video transcribes in ~6-10 seconds on a single A10G GPU. Batch processing multiple videos concurrently pushes throughput even higher.

#### Visual & Text Moderation: LlamaGuard 3 (replacing Sightengine)

| | Sightengine API | Self-Hosted LlamaGuard 3 |
|---|---|---|
| **Model** | Proprietary ensemble | Meta LlamaGuard 3 (open source, 8B params) |
| **Capabilities** | Nudity, violence, gore, weapons, AI-generated, text profanity/hate | Configurable safety taxonomy: sexual, violence, hate, self-harm, weapons, and custom categories |
| **Cost (100 videos, 16 frames each)** | $3.40 | ~$0.10 (6 min GPU at $1.00/hr) |
| **Cost (10K videos)** | $340.00 | ~$10.00 (10 hrs GPU at $1.00/hr) |
| **Accuracy** | Production-grade | Competitive; customizable to domain |
| **Text moderation** | Separate text API | Same model handles both image and text |
| **Setup** | Zero (API key) | vLLM serving + Docker container |

LlamaGuard 3 is a multimodal safety model that handles both image and text classification in a single pass. It supports custom safety taxonomies, so brand mentions, disclosure compliance, and political content detection can be trained as custom categories rather than relying on regex patterns.

#### Cost Comparison at Scale

| Volume | Current (3 APIs) | Self-Hosted GPU (g5.xlarge spot) | Savings |
|--------|-----------------|----------------------------------|---------|
| 100 videos/mo | ~$5.10 | ~$1.50 (instance + storage) | 70% |
| 1,000 videos/mo | ~$51 | ~$8 | 84% |
| 10,000 videos/mo | ~$510 | ~$45 | 91% |
| 100,000 videos/mo | ~$5,100 | ~$350 | 93% |

At scale, the self-hosted approach is an order of magnitude cheaper. The crossover point where self-hosting becomes more cost-effective is around **200-300 videos/month**.

### Priority 2: Full Pipeline Endpoint With Background Processing

Add `POST /api/v1/pipeline` that accepts a URL and runs all four stages in one call. For production use, offload to a background task queue:

```
POST /api/v1/pipeline {url, campaign_id}
  → Returns immediately: { "job_id": "...", "status": "queued" }

GET /api/v1/pipeline/{job_id}
  → Returns current state: { "status": "analyzing", "completed_stages": ["ingest", "transcribe"] }

GET /api/v1/pipeline/{job_id}
  → Final: { "status": "complete", "content_id": "...", "summary": {...}, "report": {...} }
```

Implementation: FastAPI BackgroundTasks or Celery with Redis broker for multi-worker scaling.

### Priority 3: Multi-Post Campaign Aggregation

The current system analyzes one post at a time. A campaign may have 10-50 posts from the same creator. Add:

- `POST /api/v1/campaign/analyze` — batch-ingest all posts for a campaign
- Aggregate scores across all posts (e.g., "creator's overall brand safety: 92%")
- Detect cross-post patterns (e.g., consistent political messaging across videos)

### Priority 4: Webhook and Real-Time Notifications

Add webhook callbacks so external systems can subscribe to pipeline events:

```json
{
  "webhook_url": "https://client-app.com/hooks/safety",
  "events": ["analysis.complete", "summary.complete", "risk.detected"]
}
```

When a risk flag crosses the Unsafe threshold, fire an immediate notification rather than requiring the client to poll.

### Priority 5: Feedback Loop for Model Improvement

Store human review decisions (analyst marks a flag as "false positive" or "confirmed") and use them to:

- Fine-tune LlamaGuard 3 on domain-specific content
- Adjust scoring thresholds based on false positive/negative rates
- Build a labeled dataset for training custom brand-safety classifiers

---

## AWS Amplify Deployment

The project includes a ready-to-use AWS Amplify Gen 2 deployment that packages the FastAPI backend as an AWS Lambda function with a public Function URL.

### Architecture

```mermaid
flowchart TB
    Client["Client / Frontend"] -- "HTTPS" --> FnUrl["Lambda Function URL"]
    FnUrl --> Lambda["Lambda Function<br/>Python 3.12"]
    Lambda --> Mangum["Mangum ASGI Adapter"]
    Mangum --> FastAPI["FastAPI App<br/>(src/main.py)"]

    Lambda --> S3["S3 Bucket<br/>content-safety-media"]
    Lambda --> DDB["DynamoDB Table<br/>content-metadata"]
    Lambda --> ffmpeg["ffmpeg Layer<br/>(audio + frames)"]

    FastAPI --> AAI["AssemblyAI API"]
    FastAPI --> SE["Sightengine API"]
    FastAPI --> Claude["Anthropic Claude API"]

    subgraph Amplify["Amplify Gen 2 (CDK)"]
        FnUrl
        Lambda
        S3
        DDB
        ffmpeg
    end
```

### File Layout

```
project/
├── lambda_handler.py           # Lambda entry point (Mangum → FastAPI)
├── deploy.sh                   # One-command deploy script
├── amplify/
│   ├── backend.ts              # CDK infrastructure definition
│   └── package.json            # Amplify + CDK dependencies
├── layers/
│   └── ffmpeg/
│       └── bin/ffmpeg           # Static ffmpeg binary (built by deploy.sh)
├── src/                         # Application code (unchanged)
├── requirements.txt             # Python deps (includes mangum)
└── .env                         # API keys (never committed)
```

### What Gets Deployed

| Resource | Type | Details |
|----------|------|---------|
| **Lambda Function** | `content-safety-api` | Python 3.12, 1 GB RAM, 5 min timeout, 1 GB ephemeral storage |
| **Function URL** | Public HTTPS | No API Gateway needed — direct Lambda invocation via HTTPS |
| **S3 Bucket** | `content-safety-media-{account_id}` | Videos, thumbnails; `tmp/` prefix auto-expires after 1 day |
| **DynamoDB Table** | `content-metadata` | PAY_PER_REQUEST billing, point-in-time recovery enabled |
| **GSI** | `record-type-index` | Enables efficient queries by `record_type` (content, transcript, analysis, summary) |
| **ffmpeg Layer** | Lambda Layer | Static ffmpeg binary for audio extraction and frame extraction |

### How It Works

**`lambda_handler.py`** wraps the existing FastAPI app using [Mangum](https://mangum.fastapiexpert.com/), which translates Lambda Function URL events into ASGI requests:

```python
from mangum import Mangum
from src.main import app

handler = Mangum(app, lifespan="off")
```

No changes to application code are needed — the same `src/` codebase runs locally with `uvicorn` and on Lambda with Mangum.

**`amplify/backend.ts`** defines all AWS infrastructure using CDK:
- Creates the S3 bucket with CORS and lifecycle rules
- Creates the DynamoDB table with a GSI for `record_type` queries
- Builds the ffmpeg Lambda layer
- Creates the Lambda function pointing to `lambda_handler.handler`
- Grants S3 read/write and DynamoDB read/write permissions to the function
- Adds a public Function URL with CORS

### Quick Start

```bash
# 1. Clone and configure
cp .env.example .env
# Edit .env with your API keys

# 2. Deploy to sandbox (dev environment)
./deploy.sh

# 3. Set API keys on the deployed Lambda
./deploy.sh --secrets

# 4. Test the endpoint
curl https://<function-url>/health
curl https://<function-url>/docs       # OpenAPI docs
```

### Deploy Commands

| Command | Action |
|---------|--------|
| `./deploy.sh` | Build ffmpeg layer, install deps, deploy to Amplify sandbox |
| `./deploy.sh --prod` | Full production deployment to the `main` branch |
| `./deploy.sh --secrets` | Push API keys from `.env` to Lambda environment variables |
| `./deploy.sh --layer` | Build only the ffmpeg Lambda layer |
| `./deploy.sh --endpoint` | Show the deployed Function URL |

### Setting API Keys

API keys are **never hardcoded** in the CDK definition. After deployment, set them via the deploy script or the AWS Console:

```bash
# Option A: From .env file (recommended)
./deploy.sh --secrets

# Option B: AWS CLI directly
aws lambda update-function-configuration \
    --function-name content-safety-api \
    --environment "Variables={
        ASSEMBLYAI_API_KEY=your_key,
        SIGHTENGINE_API_USER=your_user,
        SIGHTENGINE_API_SECRET=your_secret,
        ANTHROPIC_API_KEY=your_key
    }"
```

For production, use AWS Secrets Manager or SSM Parameter Store instead of Lambda environment variables, and fetch secrets at runtime.

### Local Development vs. Lambda

The same codebase works in both environments without modification:

| | Local | Lambda |
|---|---|---|
| **Start** | `uvicorn src.main:app` | Amplify deploys `lambda_handler.handler` |
| **HTTP** | Uvicorn ASGI server | Mangum translates Function URL events |
| **ffmpeg** | System install (`brew install ffmpeg`) | Lambda Layer (`layers/ffmpeg/bin/ffmpeg`) |
| **Storage** | `/tmp/downloads` | `/tmp/downloads` (Lambda ephemeral storage) |
| **Config** | `.env` file | Lambda environment variables |
| **AWS creds** | `~/.aws/credentials` or `.env` | Lambda execution role (automatic) |
