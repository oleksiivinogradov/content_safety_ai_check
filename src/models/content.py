from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field, HttpUrl


class Platform(str, Enum):
    TIKTOK = "tiktok"
    INSTAGRAM = "instagram"


class IngestRequest(BaseModel):
    url: HttpUrl
    campaign_id: str | None = None


class ContentItem(BaseModel):
    content_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    platform: Platform
    creator_handle: str
    creator_name: str = ""
    caption: str = ""
    hashtags: list[str] = Field(default_factory=list)
    video_url: str = ""
    thumbnail_urls: list[str] = Field(default_factory=list)
    duration_seconds: float | None = None
    view_count: int | None = None
    like_count: int | None = None
    comment_count: int | None = None
    original_url: str
    ingested_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    campaign_id: str | None = None


class IngestResponse(BaseModel):
    status: str = "success"
    content: ContentItem | None = None
    errors: list[str] = Field(default_factory=list)


# --------------- Transcription models ---------------


class TranscriptWord(BaseModel):
    text: str
    start_ms: int
    end_ms: int
    confidence: float


class TranscriptUtterance(BaseModel):
    speaker: str
    text: str
    start_ms: int
    end_ms: int
    words: list[TranscriptWord] = Field(default_factory=list)


class TranscriptItem(BaseModel):
    transcript_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    content_id: str
    full_text: str = ""
    language: str | None = None
    confidence: float | None = None
    duration_ms: int | None = None
    words: list[TranscriptWord] = Field(default_factory=list)
    utterances: list[TranscriptUtterance] = Field(default_factory=list)
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class TranscribeRequest(BaseModel):
    content_id: str


class TranscribeResponse(BaseModel):
    status: str = "success"
    transcript: TranscriptItem | None = None
    errors: list[str] = Field(default_factory=list)


# --------------- Analysis models ---------------


class CategoryScore(BaseModel):
    category: str
    score: float = 100.0
    status: str = "Safe"
    explanation: str = ""


class VisualAnalysisResult(BaseModel):
    categories: list[CategoryScore] = Field(default_factory=list)
    overall_score: float = 100.0
    overall_status: str = "Safe"
    frames_analyzed: int = 0


class TextAnalysisResult(BaseModel):
    categories: list[CategoryScore] = Field(default_factory=list)
    overall_score: float = 100.0
    overall_status: str = "Safe"


class AnalysisReport(BaseModel):
    report_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    content_id: str
    visual: VisualAnalysisResult | None = None
    text: TextAnalysisResult | None = None
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class AnalyzeRequest(BaseModel):
    content_id: str


class AnalyzeResponse(BaseModel):
    status: str = "success"
    report: AnalysisReport | None = None
    errors: list[str] = Field(default_factory=list)


# --------------- Summary models ---------------


class SummaryItem(BaseModel):
    summary_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    content_id: str
    content_meaning: str = ""
    transcript_summary: str = ""
    risk_flags: list[str] = Field(default_factory=list)
    overall_recommendation: str = ""
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class SummarizeRequest(BaseModel):
    content_id: str


class SummarizeResponse(BaseModel):
    status: str = "success"
    summary: SummaryItem | None = None
    errors: list[str] = Field(default_factory=list)
