from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import assemblyai as aai

logger = logging.getLogger(__name__)


class TranscriptionError(Exception):
    """Raised when AssemblyAI transcription fails."""


@dataclass
class TranscriptWordResult:
    text: str
    start_ms: int
    end_ms: int
    confidence: float


@dataclass
class TranscriptUtteranceResult:
    speaker: str
    text: str
    start_ms: int
    end_ms: int
    words: list[TranscriptWordResult] = field(default_factory=list)


@dataclass
class TranscriptResult:
    """Structured output from AssemblyAI transcription."""

    text: str
    language: str | None = None
    confidence: float | None = None
    duration_ms: int | None = None
    words: list[TranscriptWordResult] = field(default_factory=list)
    utterances: list[TranscriptUtteranceResult] = field(default_factory=list)


class AssemblyAITranscriber:
    """Wraps AssemblyAI's pre-recorded transcription SDK."""

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise TranscriptionError("ASSEMBLYAI_API_KEY is not configured")
        aai.settings.api_key = api_key

    def transcribe(self, audio_path: Path) -> TranscriptResult:
        logger.info("Submitting %s to AssemblyAI for transcription", audio_path.name)

        config = aai.TranscriptionConfig(
            language_detection=True,
            speaker_labels=True,
        )

        transcriber = aai.Transcriber()
        transcript = transcriber.transcribe(str(audio_path), config=config)

        if transcript.status == aai.TranscriptStatus.error:
            raise TranscriptionError(
                f"AssemblyAI transcription failed: {transcript.error}"
            )

        words = [
            TranscriptWordResult(
                text=w.text,
                start_ms=w.start,
                end_ms=w.end,
                confidence=w.confidence,
            )
            for w in (transcript.words or [])
        ]

        utterances = [
            TranscriptUtteranceResult(
                speaker=u.speaker,
                text=u.text,
                start_ms=u.start,
                end_ms=u.end,
                words=[
                    TranscriptWordResult(
                        text=w.text,
                        start_ms=w.start,
                        end_ms=w.end,
                        confidence=w.confidence,
                    )
                    for w in (u.words or [])
                ],
            )
            for u in (transcript.utterances or [])
        ]

        duration_ms = None
        if transcript.audio_duration:
            duration_ms = int(transcript.audio_duration * 1000)

        result = TranscriptResult(
            text=transcript.text or "",
            language=getattr(transcript, "language_code", None),
            confidence=transcript.confidence,
            duration_ms=duration_ms,
            words=words,
            utterances=utterances,
        )

        logger.info(
            "Transcription complete: %d words, %d utterances, language=%s",
            len(words),
            len(utterances),
            result.language,
        )
        return result
