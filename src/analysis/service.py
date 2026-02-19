from __future__ import annotations

import logging
import shutil
from pathlib import Path

from src.config import Settings
from src.ingestion.storage import DynamoDBStorage, S3Storage
from src.models.content import (
    AnalysisReport,
    AnalyzeResponse,
    TextAnalysisResult,
    VisualAnalysisResult,
)

from .frame_extractor import FrameExtractionError, FrameExtractor
from .scoring import (
    TEXT_THRESHOLDS,
    TEXT_WEIGHTS,
    VISUAL_THRESHOLDS,
    VISUAL_WEIGHTS,
    assign_status,
    compute_overall,
    compute_text_scores,
    compute_visual_scores,
)
from .text_analyzer import KeywordDetector, SightengineTextAnalyzer
from .visual_analyzer import SightengineVisualAnalyzer

logger = logging.getLogger(__name__)


class AnalysisService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._s3 = S3Storage(settings)
        self._dynamo = DynamoDBStorage(settings)
        self._frame_extractor = FrameExtractor()
        self._visual_analyzer = SightengineVisualAnalyzer(
            settings.sightengine_api_user, settings.sightengine_api_secret
        )
        self._text_analyzer = SightengineTextAnalyzer(
            settings.sightengine_api_user, settings.sightengine_api_secret
        )
        self._keyword_detector = KeywordDetector()
        self._download_dir = settings.ensure_download_dir()

    def analyze(self, content_id: str) -> AnalyzeResponse:
        errors: list[str] = []

        # 1. Look up content metadata
        content = self._dynamo.get_content(content_id)
        if content is None:
            return AnalyzeResponse(
                status="error", errors=[f"Content {content_id} not found"]
            )

        # 2. Download video from S3
        video_path: Path | None = None
        if content.video_url:
            s3_key = content.video_url.split("//", 1)[-1].split("/", 1)[-1]
            video_path = self._download_dir / f"{content_id}_analysis.mp4"
            try:
                self._s3.download_file(s3_key, video_path)
            except Exception as exc:
                errors.append(f"Failed to download video from S3: {exc}")
                video_path = None

        frames_dir: Path | None = None
        visual_result: VisualAnalysisResult | None = None
        text_result: TextAnalysisResult | None = None

        try:
            # 3. Extract frames and run visual analysis
            if video_path and video_path.exists():
                try:
                    frame_paths = self._frame_extractor.extract_frames(video_path)
                    frames_dir = frame_paths[0].parent if frame_paths else None

                    frame_results = self._visual_analyzer.analyze_frames(frame_paths)
                    visual_scores = compute_visual_scores(frame_results)
                    overall_visual = compute_overall(visual_scores, VISUAL_WEIGHTS)

                    visual_result = VisualAnalysisResult(
                        categories=visual_scores,
                        overall_score=overall_visual,
                        overall_status=assign_status(
                            overall_visual, VISUAL_THRESHOLDS
                        ),
                        frames_analyzed=len(frame_results),
                    )
                except FrameExtractionError as exc:
                    errors.append(f"Frame extraction failed: {exc}")
                except Exception as exc:
                    errors.append(f"Visual analysis failed: {exc}")
                    logger.exception("Visual analysis error")
            else:
                errors.append("No video available for visual analysis")

            # 4. Gather text: caption + transcript
            text_parts: list[str] = []
            if content.caption:
                text_parts.append(content.caption)

            transcript = self._dynamo.get_transcript_by_content(content_id)
            if transcript and transcript.full_text:
                text_parts.append(transcript.full_text)

            combined_text = "\n".join(text_parts)

            # 5. Run text analysis
            if combined_text.strip():
                try:
                    sightengine_text = self._text_analyzer.analyze_text(combined_text)
                except Exception as exc:
                    errors.append(f"Sightengine text analysis failed: {exc}")
                    sightengine_text = None

                keyword_results = {
                    "brands": self._keyword_detector.detect_brand_mentions(
                        combined_text
                    ),
                    "disclosure": self._keyword_detector.detect_disclosure(
                        combined_text
                    ),
                    "political": self._keyword_detector.detect_political_content(
                        combined_text
                    ),
                }

                text_scores = compute_text_scores(sightengine_text, keyword_results)
                overall_text = compute_overall(text_scores, TEXT_WEIGHTS)
                text_result = TextAnalysisResult(
                    categories=text_scores,
                    overall_score=overall_text,
                    overall_status=assign_status(overall_text, TEXT_THRESHOLDS),
                )
            else:
                errors.append("No text content available for text analysis")

            # 6. Build report
            report = AnalysisReport(
                content_id=content_id,
                visual=visual_result,
                text=text_result,
            )

            # 7. Save to DynamoDB
            try:
                self._dynamo.save_analysis(report)
            except Exception as exc:
                errors.append(f"DynamoDB save failed: {exc}")
                logger.error("Failed to save analysis: %s", exc)

            status = "success" if not errors else "partial"
            return AnalyzeResponse(status=status, report=report, errors=errors)

        finally:
            # 8. Cleanup
            if video_path and video_path.exists():
                video_path.unlink(missing_ok=True)
            if frames_dir and frames_dir.exists():
                shutil.rmtree(frames_dir, ignore_errors=True)

    def get_analysis(self, report_id: str) -> AnalysisReport | None:
        return self._dynamo.get_analysis(report_id)

    def get_analysis_by_content(self, content_id: str) -> AnalysisReport | None:
        return self._dynamo.get_analysis_by_content(content_id)
