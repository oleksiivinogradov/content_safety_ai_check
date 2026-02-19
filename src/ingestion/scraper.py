from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

import yt_dlp

from src.config import Settings

logger = logging.getLogger(__name__)

TIKTOK_URL_PATTERN = re.compile(
    r"https?://(?:www\.)?tiktok\.com/@[\w.]+/video/\d+"
)
INSTAGRAM_URL_PATTERN = re.compile(
    r"https?://(?:www\.)?instagram\.com/(?:p|reel)/[\w-]+"
)


@dataclass
class ScrapedContent:
    """Raw data returned by yt-dlp after extraction/download."""

    video_path: Path | None = None
    title: str = ""
    description: str = ""
    creator_handle: str = ""
    creator_name: str = ""
    hashtags: list[str] = field(default_factory=list)
    thumbnail_url: str = ""
    duration_seconds: float | None = None
    view_count: int | None = None
    like_count: int | None = None
    comment_count: int | None = None
    platform: str = ""
    original_url: str = ""


class ScraperError(Exception):
    """Raised when scraping fails."""


class TikTokScraper:
    """Wraps yt-dlp to extract metadata and download TikTok/Instagram videos."""

    def __init__(self, settings: Settings) -> None:
        self._download_dir = settings.ensure_download_dir()

    @staticmethod
    def detect_platform(url: str) -> str:
        if TIKTOK_URL_PATTERN.search(url):
            return "tiktok"
        if INSTAGRAM_URL_PATTERN.search(url):
            return "instagram"
        raise ScraperError(f"Unsupported URL format: {url}")

    def extract_metadata(self, url: str) -> ScrapedContent:
        platform = self.detect_platform(url)
        opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except yt_dlp.utils.DownloadError as exc:
            raise ScraperError(f"Failed to extract metadata: {exc}") from exc

        return self._parse_info(info, platform, url)

    def download_video(self, url: str) -> ScrapedContent:
        platform = self.detect_platform(url)
        output_template = str(self._download_dir / "%(id)s.%(ext)s")
        opts = {
            "quiet": True,
            "no_warnings": True,
            "outtmpl": output_template,
            "format": "best[ext=mp4]/best",
            "merge_output_format": "mp4",
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
        except yt_dlp.utils.DownloadError as exc:
            raise ScraperError(f"Failed to download video: {exc}") from exc

        content = self._parse_info(info, platform, url)

        downloaded = self._download_dir / f"{info.get('id', 'unknown')}.mp4"
        if downloaded.exists():
            content.video_path = downloaded
        else:
            candidates = sorted(
                self._download_dir.glob(f"{info.get('id', '')}.*"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if candidates:
                content.video_path = candidates[0]
            else:
                logger.warning("Video file not found after download for %s", url)

        return content

    @staticmethod
    def _parse_info(
        info: dict, platform: str, url: str
    ) -> ScrapedContent:
        if info is None:
            raise ScraperError("yt-dlp returned no information")

        description = info.get("description", "") or ""
        hashtags = re.findall(r"#(\w+)", description)

        return ScrapedContent(
            title=info.get("title", "") or "",
            description=description,
            creator_handle=info.get("uploader", "") or info.get("uploader_id", "") or "",
            creator_name=info.get("channel", "") or info.get("artist", "") or info.get("uploader", "") or "",
            hashtags=hashtags,
            thumbnail_url=info.get("thumbnail", "") or "",
            duration_seconds=info.get("duration"),
            view_count=info.get("view_count"),
            like_count=info.get("like_count"),
            comment_count=info.get("comment_count"),
            platform=platform,
            original_url=url,
        )
