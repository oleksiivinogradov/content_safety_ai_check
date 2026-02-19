from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


class AudioExtractionError(Exception):
    """Raised when ffmpeg audio extraction fails."""


class AudioExtractor:
    """Extracts audio from video files using ffmpeg (subprocess)."""

    @staticmethod
    def _ensure_ffmpeg() -> str:
        path = shutil.which("ffmpeg")
        if path is None:
            raise AudioExtractionError(
                "ffmpeg not found -- install via: brew install ffmpeg (macOS) "
                "or apt-get install ffmpeg (Linux)"
            )
        return path

    def extract(self, video_path: Path) -> Path:
        """Extract audio from *video_path* as 16 kHz mono WAV.

        Returns the path to the generated ``.wav`` file (placed next to the
        source video in the same directory).
        """
        ffmpeg_bin = self._ensure_ffmpeg()

        output_path = video_path.with_suffix(".wav")

        cmd = [
            ffmpeg_bin,
            "-i", str(video_path),
            "-vn",              # drop video stream
            "-ac", "1",         # mono
            "-ar", "16000",     # 16 kHz sample rate
            "-f", "wav",        # WAV container
            "-y",               # overwrite if exists
            str(output_path),
        ]

        logger.info("Extracting audio: %s -> %s", video_path.name, output_path.name)

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,
            )
        except FileNotFoundError as exc:
            raise AudioExtractionError(
                "ffmpeg binary disappeared during execution"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise AudioExtractionError(
                "ffmpeg timed out after 300 seconds"
            ) from exc

        if result.returncode != 0:
            stderr = result.stderr.strip()
            if "does not contain any stream" in stderr or "no audio" in stderr.lower():
                raise AudioExtractionError("Video contains no audio track")
            raise AudioExtractionError(
                f"ffmpeg exited with code {result.returncode}: {stderr[-500:]}"
            )

        if not output_path.exists() or output_path.stat().st_size == 0:
            raise AudioExtractionError("ffmpeg produced an empty or missing output file")

        logger.info(
            "Audio extracted: %s (%.1f KB)",
            output_path.name,
            output_path.stat().st_size / 1024,
        )
        return output_path
