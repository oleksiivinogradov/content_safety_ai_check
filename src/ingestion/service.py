from __future__ import annotations

import logging
from pathlib import Path

from src.config import Settings
from src.ingestion.scraper import ScraperError, TikTokScraper
from src.ingestion.storage import DynamoDBStorage, S3Storage
from src.models.content import ContentItem, IngestResponse, Platform

logger = logging.getLogger(__name__)


class IngestionService:
    def __init__(self, settings: Settings) -> None:
        self._scraper = TikTokScraper(settings)
        self._s3 = S3Storage(settings)
        self._dynamo = DynamoDBStorage(settings)

    def ingest(self, url: str, campaign_id: str | None = None) -> IngestResponse:
        errors: list[str] = []

        # 1. Scrape content
        try:
            scraped = self._scraper.download_video(url)
        except ScraperError as exc:
            logger.error("Scraping failed for %s: %s", url, exc)
            return IngestResponse(
                status="error",
                errors=[f"Scraping failed: {exc}"],
            )

        # Build the content item early so we have an ID for S3 keys
        platform = Platform(scraped.platform)
        content = ContentItem(
            platform=platform,
            creator_handle=scraped.creator_handle,
            creator_name=scraped.creator_name,
            caption=scraped.description,
            hashtags=scraped.hashtags,
            duration_seconds=scraped.duration_seconds,
            view_count=scraped.view_count,
            like_count=scraped.like_count,
            comment_count=scraped.comment_count,
            original_url=url,
            campaign_id=campaign_id,
        )

        prefix = f"campaigns/{campaign_id or 'default'}"

        # 2. Upload video to S3
        if scraped.video_path and scraped.video_path.exists():
            s3_key = f"{prefix}/videos/{content.content_id}.mp4"
            try:
                content.video_url = self._s3.upload_file(scraped.video_path, s3_key)
            except Exception as exc:
                msg = f"Video upload failed: {exc}"
                logger.error(msg)
                errors.append(msg)
        else:
            errors.append("No video file was downloaded")

        # 3. Upload thumbnail to S3
        if scraped.thumbnail_url:
            thumb_key = f"{prefix}/thumbnails/{content.content_id}_0.jpg"
            try:
                thumb_s3 = self._s3.upload_thumbnail(scraped.thumbnail_url, thumb_key)
                content.thumbnail_urls = [thumb_s3]
            except Exception as exc:
                msg = f"Thumbnail upload failed: {exc}"
                logger.warning(msg)
                errors.append(msg)

        # 4. Persist metadata to DynamoDB
        try:
            self._dynamo.save_content(content)
        except Exception as exc:
            msg = f"DynamoDB save failed: {exc}"
            logger.error(msg)
            errors.append(msg)

        # 5. Clean up temp files
        self._cleanup(scraped.video_path)

        status = "success" if not errors else "partial"
        return IngestResponse(status=status, content=content, errors=errors)

    def get_content(self, content_id: str) -> ContentItem | None:
        return self._dynamo.get_content(content_id)

    @staticmethod
    def _cleanup(video_path: Path | None) -> None:
        if video_path and video_path.exists():
            try:
                video_path.unlink()
                logger.debug("Cleaned up temp file %s", video_path)
            except OSError as exc:
                logger.warning("Failed to clean up %s: %s", video_path, exc)
