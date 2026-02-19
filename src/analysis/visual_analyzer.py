from __future__ import annotations

import logging
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

SIGHTENGINE_CHECK_URL = "https://api.sightengine.com/1.0/check.json"
VISUAL_MODELS = "nudity-2.1,wad,violence,gore-2.0,genai"


class VisualAnalysisError(Exception):
    """Raised when Sightengine visual analysis fails."""


class SightengineVisualAnalyzer:
    """Wraps Sightengine's image moderation API."""

    def __init__(self, api_user: str, api_secret: str) -> None:
        if not api_user or not api_secret:
            raise VisualAnalysisError(
                "SIGHTENGINE_API_USER / SIGHTENGINE_API_SECRET not configured"
            )
        self._api_user = api_user
        self._api_secret = api_secret

    def analyze_image(self, image_path: Path) -> dict:
        """Upload a single image to Sightengine and return the raw response."""
        params = {
            "models": VISUAL_MODELS,
            "api_user": self._api_user,
            "api_secret": self._api_secret,
        }
        with open(image_path, "rb") as f:
            resp = requests.post(
                SIGHTENGINE_CHECK_URL,
                files={"media": f},
                data=params,
                timeout=30,
            )

        resp.raise_for_status()
        data = resp.json()

        if data.get("status") != "success":
            raise VisualAnalysisError(
                f"Sightengine returned non-success: {data.get('error', data)}"
            )
        return data

    def analyze_frames(self, frame_paths: list[Path]) -> list[dict]:
        """Analyze multiple frames, skipping individual failures."""
        results: list[dict] = []
        for i, path in enumerate(frame_paths):
            try:
                result = self.analyze_image(path)
                results.append(result)
            except Exception as exc:
                logger.warning(
                    "Frame %d/%d (%s) analysis failed: %s",
                    i + 1,
                    len(frame_paths),
                    path.name,
                    exc,
                )
        logger.info(
            "Visual analysis complete: %d/%d frames succeeded",
            len(results),
            len(frame_paths),
        )
        return results
