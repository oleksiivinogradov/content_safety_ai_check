from __future__ import annotations

import logging
from pathlib import Path

from src.config import Settings
from src.ingestion.storage import DynamoDBStorage, S3Storage
from src.models.content import (
    TranscribeResponse,
    TranscriptItem,
    TranscriptUtterance,
    TranscriptWord,
)
from src.transcription.audio_extractor import AudioExtractionError, AudioExtractor
from src.transcription.transcriber import AssemblyAITranscriber, TranscriptionError

logger = logging.getLogger(__name__)


class TranscriptionService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._extractor = AudioExtractor()
        self._transcriber = AssemblyAITranscriber(settings.assemblyai_api_key)
        self._s3 = S3Storage(settings)
        self._dynamo = DynamoDBStorage(settings)
        self._download_dir = settings.ensure_download_dir()

    def transcribe(self, content_id: str) -> TranscribeResponse:
        errors: list[str] = []

        # 1. Look up content metadata
        content = self._dynamo.get_content(content_id)
        if content is None:
            return TranscribeResponse(
                status="error",
                errors=[f"Content {content_id} not found"],
            )

        # 2. Download video from S3
        if not content.video_url:
            return TranscribeResponse(
                status="error",
                errors=["Content has no video_url -- nothing to transcribe"],
            )

        s3_key = content.video_url.split("//", 1)[-1].split("/", 1)[-1]
        video_path = self._download_dir / f"{content_id}.mp4"

        try:
            self._s3.download_file(s3_key, video_path)
        except Exception as exc:
            return TranscribeResponse(
                status="error",
                errors=[f"Failed to download video from S3: {exc}"],
            )

        audio_path: Path | None = None
        try:
            # 3. Extract audio
            try:
                audio_path = self._extractor.extract(video_path)
            except AudioExtractionError as exc:
                return TranscribeResponse(
                    status="error",
                    errors=[f"Audio extraction failed: {exc}"],
                )

            # 4. Transcribe with AssemblyAI
            try:
                result = self._transcriber.transcribe(audio_path)
            except TranscriptionError as exc:
                return TranscribeResponse(
                    status="error",
                    errors=[f"Transcription failed: {exc}"],
                )

            # 5. Build TranscriptItem
            transcript = TranscriptItem(
                content_id=content_id,
                full_text=result.text,
                language=result.language,
                confidence=result.confidence,
                duration_ms=result.duration_ms,
                words=[
                    TranscriptWord(
                        text=w.text,
                        start_ms=w.start_ms,
                        end_ms=w.end_ms,
                        confidence=w.confidence,
                    )
                    for w in result.words
                ],
                utterances=[
                    TranscriptUtterance(
                        speaker=u.speaker,
                        text=u.text,
                        start_ms=u.start_ms,
                        end_ms=u.end_ms,
                        words=[
                            TranscriptWord(
                                text=w.text,
                                start_ms=w.start_ms,
                                end_ms=w.end_ms,
                                confidence=w.confidence,
                            )
                            for w in u.words
                        ],
                    )
                    for u in result.utterances
                ],
            )

            # 6. Persist transcript to DynamoDB
            try:
                self._dynamo.save_transcript(transcript)
            except Exception as exc:
                msg = f"DynamoDB save failed: {exc}"
                logger.error(msg)
                errors.append(msg)

            status = "success" if not errors else "partial"
            return TranscribeResponse(
                status=status, transcript=transcript, errors=errors
            )

        finally:
            # 7. Clean up temp files
            self._cleanup(video_path)
            if audio_path:
                self._cleanup(audio_path)

    def get_transcript(self, transcript_id: str) -> TranscriptItem | None:
        return self._dynamo.get_transcript(transcript_id)

    def get_transcript_by_content(self, content_id: str) -> TranscriptItem | None:
        return self._dynamo.get_transcript_by_content(content_id)

    @staticmethod
    def _cleanup(path: Path) -> None:
        if path.exists():
            try:
                path.unlink()
                logger.debug("Cleaned up %s", path)
            except OSError as exc:
                logger.warning("Failed to clean up %s: %s", path, exc)
