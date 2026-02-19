from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


class FrameExtractionError(Exception):
    """Raised when ffmpeg frame extraction fails."""


class FrameExtractor:
    """Extracts key frames from video files using ffmpeg."""

    @staticmethod
    def _ensure_ffmpeg() -> str:
        path = shutil.which("ffmpeg")
        if path is None:
            raise FrameExtractionError(
                "ffmpeg not found -- install via: brew install ffmpeg (macOS) "
                "or apt-get install ffmpeg (Linux)"
            )
        return path

    def extract_frames(
        self, video_path: Path, interval_seconds: float = 5.0
    ) -> list[Path]:
        """Extract one JPEG frame every *interval_seconds* from the video.

        Returns a sorted list of paths to the extracted frame files.
        """
        ffmpeg_bin = self._ensure_ffmpeg()

        output_dir = video_path.parent / f"{video_path.stem}_frames"
        output_dir.mkdir(parents=True, exist_ok=True)

        output_pattern = str(output_dir / "frame_%04d.jpg")

        cmd = [
            ffmpeg_bin,
            "-i", str(video_path),
            "-vf", f"fps=1/{interval_seconds}",
            "-q:v", "2",
            "-y",
            output_pattern,
        ]

        logger.info(
            "Extracting frames from %s every %.1fs", video_path.name, interval_seconds
        )

        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=300
            )
        except FileNotFoundError as exc:
            raise FrameExtractionError("ffmpeg binary not found") from exc
        except subprocess.TimeoutExpired as exc:
            raise FrameExtractionError("ffmpeg timed out after 300s") from exc

        if result.returncode != 0:
            raise FrameExtractionError(
                f"ffmpeg exited with code {result.returncode}: "
                f"{result.stderr.strip()[-500:]}"
            )

        frames = sorted(output_dir.glob("frame_*.jpg"))
        if not frames:
            raise FrameExtractionError("ffmpeg produced no frame files")

        logger.info("Extracted %d frames from %s", len(frames), video_path.name)
        return frames
