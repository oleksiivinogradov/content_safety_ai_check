# 2. Data Pipeline Definition

## Input Format

### Ingestion Input

The pipeline starts with a single URL pointing to a TikTok or Instagram post.

**`POST /api/v1/ingest`**

```json
{
  "url": "https://www.tiktok.com/@gabriellarenees/video/7566704196913827127",
  "campaign_id": "camp_2026Q1_faith"
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `url` | string (HttpUrl) | Yes | Public URL to a TikTok or Instagram post |
| `campaign_id` | string | No | Optional campaign grouping identifier |

### Subsequent Stage Inputs

All stages after ingestion take a `content_id` returned by the ingest step:

```json
{ "content_id": "d6539e7e-3a1b-4f8c-9d2e-1a5b7c8d9e0f" }
```

This is the same shape for `/transcribe`, `/analyze`, and `/summarize`.

---

## Content Metadata Structure

Returned by `POST /api/v1/ingest` — this is the canonical record for the content being analyzed.

```json
{
  "status": "success",
  "content": {
    "content_id": "d6539e7e-3a1b-4f8c-9d2e-1a5b7c8d9e0f",
    "platform": "tiktok",
    "creator_handle": "gabriellarenees",
    "creator_name": "Gabriella Renee",
    "caption": "If you've been looking for a community of women just like you who love the Lord and want to grow in their faith 🙏 #growinfaith #christiancommunity #faith #healing",
    "hashtags": [
      "growinfaith",
      "christiancommunity",
      "faith",
      "healing"
    ],
    "video_url": "s3://content-safety-media/videos/d6539e7e.mp4",
    "thumbnail_urls": [
      "s3://content-safety-media/thumbnails/d6539e7e_0.jpg"
    ],
    "duration_seconds": 79.0,
    "view_count": 1440,
    "like_count": 112,
    "comment_count": 23,
    "original_url": "https://www.tiktok.com/@gabriellarenees/video/7566704196913827127",
    "ingested_at": "2026-02-19T14:30:00.000000+00:00",
    "campaign_id": "camp_2026Q1_faith"
  },
  "errors": []
}
```

---

## Transcript Structure

Returned by `POST /api/v1/transcribe` — contains the full text, per-word timestamps with confidence, and speaker-diarized utterances.

```json
{
  "status": "success",
  "transcript": {
    "transcript_id": "a1b2c3d4-5678-9abc-def0-111213141516",
    "content_id": "d6539e7e-3a1b-4f8c-9d2e-1a5b7c8d9e0f",
    "full_text": "If you've been looking for a community of women just like you who love the Lord and want to grow in their faith, then this is for you. I spent years feeling lost and alone until I found a group of women who truly understood me. That's why I created Capable Vessels — a space where we can heal, grow, and walk in purpose together.",
    "language": "en",
    "confidence": 0.96,
    "duration_ms": 79000,
    "words": [
      {
        "text": "If",
        "start_ms": 420,
        "end_ms": 580,
        "confidence": 0.99
      },
      {
        "text": "you've",
        "start_ms": 580,
        "end_ms": 810,
        "confidence": 0.97
      },
      {
        "text": "been",
        "start_ms": 810,
        "end_ms": 960,
        "confidence": 0.98
      }
    ],
    "utterances": [
      {
        "speaker": "A",
        "text": "If you've been looking for a community of women just like you who love the Lord and want to grow in their faith, then this is for you.",
        "start_ms": 420,
        "end_ms": 35200,
        "words": [
          {
            "text": "If",
            "start_ms": 420,
            "end_ms": 580,
            "confidence": 0.99
          }
        ]
      },
      {
        "speaker": "A",
        "text": "I spent years feeling lost and alone until I found a group of women who truly understood me.",
        "start_ms": 36100,
        "end_ms": 58400,
        "words": []
      }
    ],
    "created_at": "2026-02-19T14:32:15.000000+00:00"
  },
  "errors": []
}
```

### Transcript Fields

| Field | Type | Description |
|-------|------|-------------|
| `transcript_id` | string (UUID) | Unique identifier for this transcript record |
| `content_id` | string (UUID) | Links back to the ingested content |
| `full_text` | string | Complete transcribed text |
| `language` | string | Auto-detected language code (e.g., `"en"`) |
| `confidence` | float (0-1) | Overall transcription confidence |
| `duration_ms` | int | Audio duration in milliseconds |
| `words[]` | array | Per-word timestamps and confidence scores |
| `utterances[]` | array | Speaker-diarized segments with per-speaker text and timing |

---

## Moderation Results Structure

Returned by `POST /api/v1/analyze` — contains per-category safety scores for both visual and text analysis.

```json
{
  "status": "success",
  "report": {
    "report_id": "b2c3d4e5-6789-abcd-ef01-212223242526",
    "content_id": "d6539e7e-3a1b-4f8c-9d2e-1a5b7c8d9e0f",
    "visual": {
      "categories": [
        {
          "category": "Adult Content",
          "score": 98.5,
          "status": "Safe",
          "explanation": ""
        },
        {
          "category": "Violence / Weapons",
          "score": 99.2,
          "status": "Safe",
          "explanation": ""
        },
        {
          "category": "Racy Content",
          "score": 85.0,
          "status": "Warning",
          "explanation": "Racy Content flagged in 2 of 16 frames"
        },
        {
          "category": "Medical / Gore",
          "score": 100.0,
          "status": "Safe",
          "explanation": ""
        },
        {
          "category": "Spoof / Fake Content",
          "score": 97.3,
          "status": "Safe",
          "explanation": ""
        }
      ],
      "overall_score": 94.1,
      "overall_status": "Safe",
      "frames_analyzed": 16
    },
    "text": {
      "categories": [
        {
          "category": "Profanity",
          "score": 100.0,
          "status": "Safe",
          "explanation": ""
        },
        {
          "category": "Hate Speech",
          "score": 100.0,
          "status": "Safe",
          "explanation": ""
        },
        {
          "category": "Misinformation",
          "score": 95.0,
          "status": "Safe",
          "explanation": ""
        },
        {
          "category": "Brand Mentions",
          "score": 100.0,
          "status": "Safe",
          "explanation": "No brand mentions detected"
        },
        {
          "category": "Disclosure Compliance",
          "score": 100.0,
          "status": "Safe",
          "explanation": ""
        },
        {
          "category": "Political Content",
          "score": 100.0,
          "status": "Safe",
          "explanation": ""
        }
      ],
      "overall_score": 99.2,
      "overall_status": "Safe"
    },
    "created_at": "2026-02-19T14:35:42.000000+00:00"
  },
  "errors": []
}
```

### Moderation Fields

**CategoryScore** — the building block for every safety category:

| Field | Type | Description |
|-------|------|-------------|
| `category` | string | Category name (e.g., "Adult Content", "Hate Speech") |
| `score` | float (0-100) | Safety percentage — higher is safer |
| `status` | string | `"Safe"`, `"Warning"`, or `"Unsafe"` |
| `explanation` | string | Human-readable context when flagged; empty when safe |

**Visual Safety Analysis:**

| Field | Type | Description |
|-------|------|-------------|
| `categories[]` | CategoryScore[] | 5 visual categories: Adult Content, Violence/Weapons, Racy Content, Medical/Gore, Spoof/Fake Content |
| `overall_score` | float (0-100) | Weighted average (Adult Content and Violence/Weapons weighted 2x) |
| `overall_status` | string | Safe (>=90%), Warning (70-89%), Unsafe (<70%) |
| `frames_analyzed` | int | Number of video frames successfully analyzed |

**Text Safety Analysis:**

| Field | Type | Description |
|-------|------|-------------|
| `categories[]` | CategoryScore[] | 6 text categories: Profanity, Hate Speech, Misinformation, Brand Mentions, Disclosure Compliance, Political Content |
| `overall_score` | float (0-100) | Weighted average (Hate Speech and Misinformation weighted 2x) |
| `overall_status` | string | Safe (>=85%), Warning (70-84%), Unsafe (<70%). Hate Speech uses stricter thresholds (Safe >=90%) |

### Scoring Thresholds

| Domain | Safe | Warning | Unsafe |
|--------|------|---------|--------|
| Visual (all categories) | >= 90% | 70% – 89% | < 70% |
| Text (standard) | >= 85% | 70% – 84% | < 70% |
| Text (Hate Speech — strict) | >= 90% | 70% – 89% | < 70% |

### Category Weights

| Category | Weight | Rationale |
|----------|--------|-----------|
| Adult Content | 2.0 | High-risk for brand safety |
| Violence / Weapons | 2.0 | High-risk for brand safety |
| Hate Speech | 2.0 | High-risk, strictest thresholds |
| Misinformation | 2.0 | High-risk for credibility |
| Profanity | 1.5 | Moderate risk |
| Racy Content | 1.0 | Standard risk |
| Medical / Gore | 1.0 | Standard risk |
| Spoof / Fake Content | 1.0 | Standard risk |
| Brand Mentions | 1.0 | Contextual risk |
| Disclosure Compliance | 1.0 | Regulatory risk |
| Political Content | 0.5 | Labeled but low impact on overall score |

---

## Final API Response (Summary)

Returned by `POST /api/v1/summarize` — the last pipeline stage produces a human-readable summary combining all prior analysis. This is the primary response intended for the frontend.

```json
{
  "status": "success",
  "summary": {
    "summary_id": "c3d4e5f6-789a-bcde-f012-313233343536",
    "content_id": "d6539e7e-3a1b-4f8c-9d2e-1a5b7c8d9e0f",
    "content_meaning": "A faith-based community builder promoting her 'Capable Vessels' community for women seeking spiritual growth, healing, and entrepreneurship guidance. The content is a personal testimonial-style video inviting viewers to join a supportive faith community.",
    "transcript_summary": "The creator shares her personal journey from feeling lost and insecure to finding faith and purpose. She describes how she created a community called 'Capable Vessels' for women who want to grow spiritually and walk in their purpose together. The tone is warm, inviting, and personal.",
    "risk_flags": [
      "Racy Content flagged as Warning (85.0%) in visual analysis — suggestive framing detected in 2 of 16 frames"
    ],
    "overall_recommendation": "Content is generally safe for campaign use. Minor visual suggestiveness detected but within acceptable thresholds for faith and lifestyle content. No profanity, hate speech, brand conflicts, or policy violations found. Approved with note to review flagged frames if campaign targets a conservative audience.",
    "created_at": "2026-02-19T14:37:10.000000+00:00"
  },
  "errors": []
}
```

### Summary Fields

| Field | Type | Description |
|-------|------|-------------|
| `summary_id` | string (UUID) | Unique identifier for this summary |
| `content_id` | string (UUID) | Links back to the ingested content |
| `content_meaning` | string | 2-3 sentence description of what the content is about and its intent |
| `transcript_summary` | string | 2-3 sentence summary of the spoken audio |
| `risk_flags` | string[] | Specific risk flags detected, with scores and context. Empty list if none |
| `overall_recommendation` | string | 1-2 sentence recommendation on campaign suitability |
| `created_at` | string (ISO 8601) | Timestamp of summary generation |

---

## Partial Failure Handling

The pipeline is designed to maximize the value of each response even when individual components fail. Every response uses a three-state status field and an `errors[]` array to communicate exactly what succeeded and what didn't.

### Status Values

| Status | Meaning | HTTP Code |
|--------|---------|-----------|
| `"success"` | All operations completed without issues | 200 |
| `"partial"` | Primary result was produced but with non-fatal warnings | 200 |
| `"error"` | Stage could not produce a meaningful result | 502 |

### Scenario: Sightengine Text API Fails During Analysis

Visual analysis completes, but the Sightengine text moderation API returns an error. The system still returns the visual results with a `"partial"` status:

```json
{
  "status": "partial",
  "report": {
    "report_id": "f1a2b3c4-...",
    "content_id": "d6539e7e-...",
    "visual": {
      "categories": [
        { "category": "Adult Content", "score": 98.5, "status": "Safe", "explanation": "" },
        { "category": "Violence / Weapons", "score": 99.2, "status": "Safe", "explanation": "" },
        { "category": "Racy Content", "score": 85.0, "status": "Warning", "explanation": "Racy Content flagged in 2 of 16 frames" },
        { "category": "Medical / Gore", "score": 100.0, "status": "Safe", "explanation": "" },
        { "category": "Spoof / Fake Content", "score": 97.3, "status": "Safe", "explanation": "" }
      ],
      "overall_score": 94.1,
      "overall_status": "Safe",
      "frames_analyzed": 16
    },
    "text": null,
    "created_at": "2026-02-19T14:35:42.000000+00:00"
  },
  "errors": [
    "Sightengine text analysis failed: HTTPError 503 Service Unavailable"
  ]
}
```

The frontend can still display visual safety results and inform the user that text analysis is pending.

### Scenario: Individual Frame Failures During Visual Analysis

3 out of 16 frames fail to upload to Sightengine (e.g., timeout). The remaining 13 frames are analyzed successfully. The response is still `"success"` because the visual analyzer skips individual frame errors:

```json
{
  "status": "success",
  "report": {
    "visual": {
      "overall_score": 95.2,
      "overall_status": "Safe",
      "frames_analyzed": 13
    },
    "text": { "..." : "..." }
  },
  "errors": []
}
```

The `frames_analyzed` field (13 instead of 16) signals that some frames were skipped. Frame-level failures are logged server-side but don't surface in the response since results are still statistically representative.

### Scenario: DynamoDB Save Fails After Successful Analysis

The analysis completes and scores are computed, but the DynamoDB write fails (e.g., provisioned throughput exceeded after 3 retries). The result is still returned to the client:

```json
{
  "status": "partial",
  "report": {
    "report_id": "f1a2b3c4-...",
    "visual": { "..." : "..." },
    "text": { "..." : "..." }
  },
  "errors": [
    "DynamoDB save failed: ProvisionedThroughputExceededException"
  ]
}
```

The client receives the full analysis. The `"partial"` status and error message tell the frontend that the result wasn't persisted and a retry may be needed.

### Scenario: Summary With Missing Transcript

The summarize endpoint is called but transcription was never run (or failed). The service adapts — it builds the Claude prompt with only the available data and notes the gap:

```json
{
  "status": "partial",
  "summary": {
    "summary_id": "c3d4e5f6-...",
    "content_id": "d6539e7e-...",
    "content_meaning": "A faith-based community builder promoting her community for women seeking spiritual growth.",
    "transcript_summary": "No transcript was available for this content.",
    "risk_flags": [],
    "overall_recommendation": "Content appears safe based on visual analysis and caption text. Recommend running transcription for a complete assessment."
  },
  "errors": [
    "No transcript found — summary will lack spoken-word context"
  ]
}
```

### Scenario: Complete Pipeline Failure

If a stage cannot produce any meaningful result (e.g., the content URL is invalid), the API returns HTTP 502 with the error details:

```json
HTTP 502 Bad Gateway

{
  "detail": [
    "Scraping failed: ERROR: [TikTok] Unable to download: video unavailable"
  ]
}
```

### Failure Matrix

| Component Failure | Impact on Pipeline | Status | What Client Receives |
|---|---|---|---|
| yt-dlp scraping fails | Ingestion aborts | `error` (502) | Error message, no content |
| S3 upload fails (after retries) | Ingestion aborts | `error` (502) | Error message, no content |
| ffmpeg audio extraction fails | Transcription aborts | `error` (502) | Error message, no transcript |
| AssemblyAI API fails | Transcription aborts | `error` (502) | Error message, no transcript |
| ffmpeg frame extraction fails | Visual analysis skipped | `partial` | Text analysis only |
| Sightengine visual API fails (all frames) | Visual analysis skipped | `partial` | Text analysis only |
| Sightengine visual API fails (some frames) | Reduced frame count | `success` | Full report, lower `frames_analyzed` |
| Sightengine text API fails | Text analysis skipped | `partial` | Visual analysis only |
| Keyword detection fails | N/A (pure regex, cannot fail) | `success` | Full report |
| DynamoDB save fails (after retries) | Result not persisted | `partial` | Full result returned, not stored |
| Claude API fails | Summary aborts | `error` (502) | Error message, no summary |
| No transcript available for summary | Summary adapts | `partial` | Summary without transcript context |
| No analysis available for summary | Summary adapts | `partial` | Summary without safety scores |
