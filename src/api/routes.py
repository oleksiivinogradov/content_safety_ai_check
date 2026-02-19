from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from src.analysis.service import AnalysisService
from src.config import get_settings
from src.ingestion.scraper import ScraperError
from src.ingestion.service import IngestionService
from src.models.content import (
    AnalyzeRequest,
    AnalyzeResponse,
    IngestRequest,
    IngestResponse,
    SummarizeRequest,
    SummarizeResponse,
    TranscribeRequest,
    TranscribeResponse,
)
from src.summary.service import SummaryService
from src.summary.summarizer import SummarizerError
from src.transcription.service import TranscriptionService
from src.transcription.transcriber import TranscriptionError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["ingestion"])

_service: IngestionService | None = None
_tx_service: TranscriptionService | None = None
_analysis_service: AnalysisService | None = None
_summary_service: SummaryService | None = None


def _get_service() -> IngestionService:
    global _service
    if _service is None:
        _service = IngestionService(get_settings())
    return _service


def _get_tx_service() -> TranscriptionService:
    global _tx_service
    if _tx_service is None:
        _tx_service = TranscriptionService(get_settings())
    return _tx_service


def _get_analysis_service() -> AnalysisService:
    global _analysis_service
    if _analysis_service is None:
        _analysis_service = AnalysisService(get_settings())
    return _analysis_service


def _get_summary_service() -> SummaryService:
    global _summary_service
    if _summary_service is None:
        _summary_service = SummaryService(get_settings())
    return _summary_service


@router.post("/ingest", response_model=IngestResponse)
def ingest_content(request: IngestRequest) -> IngestResponse:
    url = str(request.url)
    logger.info("Ingest request for %s (campaign=%s)", url, request.campaign_id)

    try:
        response = _get_service().ingest(url, campaign_id=request.campaign_id)
    except ScraperError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:
        logger.exception("Unexpected error during ingestion")
        raise HTTPException(status_code=500, detail=f"Internal error: {exc}")

    if response.status == "error":
        raise HTTPException(status_code=502, detail=response.errors)

    return response


@router.get("/content/{content_id}", response_model=IngestResponse)
def get_content(content_id: str) -> IngestResponse:
    item = _get_service().get_content(content_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Content not found")
    return IngestResponse(content=item)


# --------------- Transcription endpoints ---------------


@router.post("/transcribe", response_model=TranscribeResponse)
def transcribe_content(request: TranscribeRequest) -> TranscribeResponse:
    logger.info("Transcribe request for content_id=%s", request.content_id)

    try:
        response = _get_tx_service().transcribe(request.content_id)
    except TranscriptionError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:
        logger.exception("Unexpected error during transcription")
        raise HTTPException(status_code=500, detail=f"Internal error: {exc}")

    if response.status == "error":
        raise HTTPException(status_code=502, detail=response.errors)

    return response


@router.get("/transcript/{transcript_id}", response_model=TranscribeResponse)
def get_transcript(transcript_id: str) -> TranscribeResponse:
    item = _get_tx_service().get_transcript(transcript_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Transcript not found")
    return TranscribeResponse(transcript=item)


# --------------- Analysis endpoints ---------------


@router.post("/analyze", response_model=AnalyzeResponse)
def analyze_content(request: AnalyzeRequest) -> AnalyzeResponse:
    logger.info("Analysis request for content_id=%s", request.content_id)

    try:
        response = _get_analysis_service().analyze(request.content_id)
    except Exception as exc:
        logger.exception("Unexpected error during analysis")
        raise HTTPException(status_code=500, detail=f"Internal error: {exc}")

    if response.status == "error":
        raise HTTPException(status_code=502, detail=response.errors)

    return response


@router.get("/analysis/{report_id}", response_model=AnalyzeResponse)
def get_analysis(report_id: str) -> AnalyzeResponse:
    report = _get_analysis_service().get_analysis(report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Analysis report not found")
    return AnalyzeResponse(report=report)


# --------------- Summary endpoints ---------------


@router.post("/summarize", response_model=SummarizeResponse)
def summarize_content(request: SummarizeRequest) -> SummarizeResponse:
    logger.info("Summary request for content_id=%s", request.content_id)

    try:
        response = _get_summary_service().summarize(request.content_id)
    except SummarizerError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:
        logger.exception("Unexpected error during summarization")
        raise HTTPException(status_code=500, detail=f"Internal error: {exc}")

    if response.status == "error":
        raise HTTPException(status_code=502, detail=response.errors)

    return response


@router.get("/summary/{summary_id}", response_model=SummarizeResponse)
def get_summary(summary_id: str) -> SummarizeResponse:
    item = _get_summary_service().get_summary(summary_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Summary not found")
    return SummarizeResponse(summary=item)
