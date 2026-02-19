# 1. System Design

## High-Level Architecture

```mermaid
flowchart TB
    Client["Client / Frontend"]

    subgraph FastAPI["FastAPI Application (Python 3.11+)"]
        API["REST API Router<br/>/api/v1"]
        IS["IngestionService"]
        TS["TranscriptionService"]
        AS["AnalysisService"]
        SS["SummaryService"]
    end

    subgraph External["External AI Services"]
        AAI["AssemblyAI<br/>Speech-to-Text"]
        SE["Sightengine<br/>Visual &amp; Text Moderation"]
        Claude["Anthropic Claude<br/>AI Summarization"]
    end

    subgraph AWS["AWS Infrastructure"]
        S3["S3<br/>Media Storage"]
        DDB["DynamoDB<br/>Metadata &amp; Results"]
    end

    subgraph Local["Local Processing"]
        YTDLP["yt-dlp<br/>Video Scraping"]
        FFMPEG["ffmpeg<br/>Audio &amp; Frame Extraction"]
    end

    Client -- "HTTP" --> API
    API --> IS & TS & AS & SS

    IS --> YTDLP
    IS --> S3
    IS --> DDB

    TS --> S3
    TS --> FFMPEG
    TS --> AAI
    TS --> DDB

    AS --> S3
    AS --> FFMPEG
    AS --> SE
    AS --> DDB

    SS --> DDB
    SS --> Claude
```

## Backend Services

The backend is a single **FastAPI** application composed of four domain services, each responsible for one stage of the AI pipeline. All services share a common configuration layer and AWS storage adapters.

### Service Modules

| Module | Service Class | Purpose |
|--------|--------------|---------|
| `src/ingestion/` | `IngestionService` | Scrape TikTok/Instagram content, download video, upload to S3, store metadata in DynamoDB |
| `src/transcription/` | `TranscriptionService` | Download video from S3, extract audio via ffmpeg, transcribe via AssemblyAI, store transcript |
| `src/analysis/` | `AnalysisService` | Download video from S3, extract frames via ffmpeg, run visual moderation (Sightengine), run text moderation (Sightengine + custom keyword detectors), compute safety scores, store report |
| `src/summary/` | `SummaryService` | Gather all pipeline data from DynamoDB (content + transcript + analysis), build prompt, call Claude, parse structured summary, store result |

### Shared Infrastructure

| Module | Classes | Purpose |
|--------|---------|---------|
| `src/config.py` | `Settings` | Pydantic-settings class loading all credentials and config from `.env` |
| `src/ingestion/storage.py` | `S3Storage`, `DynamoDBStorage` | Reusable AWS adapters with retry logic, used by all services |
| `src/models/content.py` | 15 Pydantic models | Type-safe request/response schemas and internal data structures |

### Technology Stack

| Layer | Technology | Role |
|-------|-----------|------|
| Web Framework | FastAPI + Uvicorn | Async-capable REST API with automatic OpenAPI docs |
| Configuration | pydantic-settings | Type-safe `.env` loading with validation |
| Data Models | Pydantic v2 | Request/response validation, serialization |
| Video Scraping | yt-dlp | Download videos + extract metadata from TikTok/Instagram |
| Media Processing | ffmpeg (subprocess) | Audio extraction (16 kHz mono WAV) and frame extraction (JPEG) |
| Cloud Storage | AWS S3 (boto3) | Persistent media storage (videos, thumbnails) |
| Database | AWS DynamoDB (boto3) | Structured metadata, transcripts, analysis reports, summaries |
| HTTP Client | httpx, requests | Thumbnail downloads (httpx), Sightengine API calls (requests) |

---

## REST API Structure

All endpoints are prefixed under `/api/v1`. Each pipeline stage exposes a POST (trigger action) and a GET (retrieve result).

```
GET  /health                          → { "status": "ok" }

POST /api/v1/ingest                   → IngestResponse
GET  /api/v1/content/{content_id}     → IngestResponse

POST /api/v1/transcribe               → TranscribeResponse
GET  /api/v1/transcript/{transcript_id} → TranscribeResponse

POST /api/v1/analyze                  → AnalyzeResponse
GET  /api/v1/analysis/{report_id}     → AnalyzeResponse

POST /api/v1/summarize                → SummarizeResponse
GET  /api/v1/summary/{summary_id}     → SummarizeResponse
```

### Request / Response Patterns

Every POST endpoint accepts a JSON body and returns a response envelope with three fields:

```json
{
  "status": "success | partial | error",
  "<result_key>": { ... },
  "errors": ["list of non-fatal warnings"]
}
```

- **`success`** — pipeline stage completed without issues
- **`partial`** — stage completed but with non-fatal warnings (e.g., DynamoDB save failed but result is returned)
- **`error`** — stage could not complete; the API returns HTTP 502 with the error list

### Endpoint Details

| Endpoint | Method | Request Body | Description |
|----------|--------|-------------|-------------|
| `/api/v1/ingest` | POST | `{ "url": "https://tiktok.com/...", "campaign_id": "optional" }` | Scrape content, upload media to S3, store metadata |
| `/api/v1/content/{id}` | GET | — | Retrieve stored content metadata |
| `/api/v1/transcribe` | POST | `{ "content_id": "uuid" }` | Extract audio, transcribe via AssemblyAI |
| `/api/v1/transcript/{id}` | GET | — | Retrieve stored transcript |
| `/api/v1/analyze` | POST | `{ "content_id": "uuid" }` | Run visual + text safety analysis |
| `/api/v1/analysis/{id}` | GET | — | Retrieve stored analysis report |
| `/api/v1/summarize` | POST | `{ "content_id": "uuid" }` | Generate AI summary of all pipeline data |
| `/api/v1/summary/{id}` | GET | — | Retrieve stored summary |

---

## Data Flow Between Services

The pipeline is sequential — each stage reads the output of previous stages from DynamoDB, keyed by `content_id`.

```mermaid
sequenceDiagram
    participant C as Client
    participant API as FastAPI
    participant IS as IngestionService
    participant TS as TranscriptionService
    participant AS as AnalysisService
    participant SS as SummaryService
    participant S3 as AWS S3
    participant DB as DynamoDB
    participant ytdlp as yt-dlp
    participant ff as ffmpeg
    participant AAI as AssemblyAI
    participant SE as Sightengine
    participant Claude as Claude AI

    Note over C,Claude: Stage 1 — Content Ingestion
    C->>API: POST /ingest {url}
    API->>IS: ingest(url)
    IS->>ytdlp: download_video(url)
    ytdlp-->>IS: video file + metadata
    IS->>S3: upload video + thumbnails
    IS->>DB: save ContentItem
    IS-->>API: IngestResponse {content_id}

    Note over C,Claude: Stage 2 — Audio Transcription
    C->>API: POST /transcribe {content_id}
    API->>TS: transcribe(content_id)
    TS->>DB: get ContentItem
    TS->>S3: download video
    TS->>ff: extract audio (WAV 16kHz)
    TS->>AAI: transcribe(audio_file)
    AAI-->>TS: transcript + words + utterances
    TS->>DB: save TranscriptItem
    TS-->>API: TranscribeResponse

    Note over C,Claude: Stage 3 — Content & Visual Analysis
    C->>API: POST /analyze {content_id}
    API->>AS: analyze(content_id)
    AS->>DB: get ContentItem
    AS->>S3: download video
    AS->>ff: extract frames (1 per 5s)
    AS->>SE: analyze_frames (nudity, violence, gore, genai)
    AS->>DB: get TranscriptItem (for text)
    AS->>SE: analyze_text (profanity, hate speech)
    AS->>AS: keyword detection (brands, disclosure, political)
    AS->>AS: compute scores + weighted averages
    AS->>DB: save AnalysisReport
    AS-->>API: AnalyzeResponse

    Note over C,Claude: Stage 4 — AI Summary
    C->>API: POST /summarize {content_id}
    API->>SS: summarize(content_id)
    SS->>DB: get ContentItem + TranscriptItem + AnalysisReport
    SS->>SS: build structured prompt
    SS->>Claude: messages.create(prompt)
    Claude-->>SS: JSON summary
    SS->>DB: save SummaryItem
    SS-->>API: SummarizeResponse
```

### Data Stored in DynamoDB

All records share the same table, differentiated by `record_type`:

| Record Type | Primary Key | Key Fields |
|-------------|-----------|------------|
| Content | `content_id` | platform, creator, caption, hashtags, video_url, stats |
| Transcript | `content_id` (of transcript) | full_text, language, confidence, words[], utterances[] |
| Analysis | `content_id` (of report) | visual.categories[], text.categories[], overall scores |
| Summary | `content_id` (of summary) | content_meaning, transcript_summary, risk_flags[], recommendation |

---

## Where Each AI Tool Is Used

```mermaid
flowchart LR
    subgraph Pipeline
        I["1. Ingest"] --> T["2. Transcribe"] --> A["3. Analyze"] --> S["4. Summarize"]
    end

    ytdlp["yt-dlp"] -.-> I
    ffA["ffmpeg<br/>(audio)"] -.-> T
    ffF["ffmpeg<br/>(frames)"] -.-> A
    AAI["AssemblyAI"] -.-> T
    SEV["Sightengine<br/>Visual API"] -.-> A
    SET["Sightengine<br/>Text API"] -.-> A
    KW["Keyword<br/>Detectors"] -.-> A
    CL["Claude AI"] -.-> S

    style AAI fill:#4A90D9,color:#fff
    style SEV fill:#E67E22,color:#fff
    style SET fill:#E67E22,color:#fff
    style CL fill:#8E44AD,color:#fff
```

| AI Tool | Stage | Module | What It Does |
|---------|-------|--------|-------------|
| **yt-dlp** | Ingestion | `src/ingestion/scraper.py` | Downloads video and extracts metadata (title, description, hashtags, stats) from TikTok/Instagram URLs |
| **ffmpeg** | Transcription | `src/transcription/audio_extractor.py` | Extracts 16 kHz mono WAV audio from video for speech-to-text processing |
| **ffmpeg** | Analysis | `src/analysis/frame_extractor.py` | Extracts JPEG frames at 5-second intervals for visual moderation |
| **AssemblyAI** | Transcription | `src/transcription/transcriber.py` | Pre-recorded speech-to-text with automatic language detection and speaker diarization |
| **Sightengine** (Visual) | Analysis | `src/analysis/visual_analyzer.py` | Scans frames for nudity, violence, weapons, gore, and AI-generated content using models: `nudity-2.1`, `wad`, `violence`, `gore-2.0`, `genai` |
| **Sightengine** (Text) | Analysis | `src/analysis/text_analyzer.py` | ML + rules-based text moderation for profanity and hate speech using `general` and `self-harm` models |
| **Custom Keyword Detectors** | Analysis | `src/analysis/text_analyzer.py` | Regex-based detection for brand mentions, FTC disclosure compliance, and political content |
| **Scoring Engine** | Analysis | `src/analysis/scoring.py` | Computes per-category safety scores (0-100%), applies threshold-based statuses (Safe/Warning/Unsafe), and calculates weighted overall scores |
| **Anthropic Claude** | Summary | `src/summary/summarizer.py` | Generates a structured human-readable summary of content meaning, transcript, detected risks, and an overall recommendation using the Messages API (`claude-sonnet-4-20250514`) |

---

## Error Handling and Retries

### Layered Error Strategy

The system uses a three-layer approach to error handling:

```
┌─────────────────────────────────────────────────────┐
│  Layer 1: API Router (src/api/routes.py)            │
│  - Catches domain exceptions → HTTP 502             │
│  - Catches unexpected exceptions → HTTP 500         │
│  - Returns 404 for missing resources                │
├─────────────────────────────────────────────────────┤
│  Layer 2: Service Orchestrators                     │
│  - Partial failure support (status: "partial")      │
│  - Non-fatal errors collected in errors[] list      │
│  - Fatal errors return status: "error"              │
├─────────────────────────────────────────────────────┤
│  Layer 3: Infrastructure (storage, external APIs)   │
│  - Retry decorator for transient AWS errors         │
│  - Domain-specific exception classes                │
│  - Timeouts on all external HTTP calls              │
└─────────────────────────────────────────────────────┘
```

### AWS Retry Logic

All DynamoDB and S3 operations are wrapped with `@_retry_on_transient`:

- **Max retries:** 3
- **Backoff:** Exponential — 0.5s, 1.0s, 2.0s
- **Retried errors:** `ThrottlingException`, `ProvisionedThroughputExceededException`, `InternalServerError`, `ServiceUnavailable`
- **Non-retryable errors** (e.g., `ValidationException`, `AccessDeniedException`) are raised immediately

### External API Error Handling

| Service | Timeout | Error Handling |
|---------|---------|---------------|
| **yt-dlp** | Inherits yt-dlp defaults | `ScraperError` raised for download failures, network issues, unavailable content |
| **ffmpeg** | 300s per invocation | `AudioExtractionError` / `FrameExtractionError` for missing audio tracks, corrupt files, or binary failures |
| **AssemblyAI** | SDK default | `TranscriptionError` for API failures, empty transcripts, authentication errors |
| **Sightengine** | 30s per request | Per-frame resilience — individual frame failures are logged and skipped; remaining frames still processed |
| **Anthropic Claude** | SDK default | `SummarizerError` for auth failures, rate limits, timeouts; JSON parse fallback if response isn't structured |

### Partial Failure Support

Each service is designed to return maximum value even when parts of the pipeline fail:

- **Analysis:** If Sightengine text analysis fails, visual analysis still completes (and vice versa). Individual frame failures are skipped without aborting the batch.
- **Summary:** Operates with whatever data is available — if transcript or analysis is missing, the prompt adapts and the summary notes what was unavailable.
- **DynamoDB save failures:** Results are still returned to the client with the error noted in `errors[]` and `status: "partial"`.

### Temporary File Cleanup

All services that download media (Transcription, Analysis) use `try/finally` blocks to guarantee cleanup of temporary video files, audio files, and extracted frame directories — even when errors occur mid-pipeline.

### Domain Exception Hierarchy

```
Exception
├── ScraperError                    (ingestion)
├── AudioExtractionError            (transcription)
├── TranscriptionError              (transcription)
├── FrameExtractionError            (analysis)
├── VisualAnalysisError             (analysis)
├── TextAnalysisError               (analysis)
└── SummarizerError                 (summary)
```

Each exception type is caught at the API layer and mapped to the appropriate HTTP status code (502 for external service failures, 500 for unexpected internal errors).
