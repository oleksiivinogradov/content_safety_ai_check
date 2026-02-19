from __future__ import annotations

import json
import logging
import time
from decimal import Decimal
from pathlib import Path

import boto3
import httpx
from botocore.exceptions import ClientError

from src.config import Settings
from src.models.content import AnalysisReport, ContentItem, SummaryItem, TranscriptItem

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
BACKOFF_BASE = 0.5


def _retry_on_transient(func):
    """Decorator that retries on transient AWS errors with exponential backoff."""

    def wrapper(*args, **kwargs):
        last_exc: Exception | None = None
        for attempt in range(MAX_RETRIES):
            try:
                return func(*args, **kwargs)
            except ClientError as exc:
                error_code = exc.response["Error"]["Code"]
                if error_code in (
                    "ThrottlingException",
                    "ProvisionedThroughputExceededException",
                    "InternalServerError",
                    "ServiceUnavailable",
                ):
                    wait = BACKOFF_BASE * (2**attempt)
                    logger.warning(
                        "Transient AWS error %s on attempt %d, retrying in %.1fs",
                        error_code,
                        attempt + 1,
                        wait,
                    )
                    time.sleep(wait)
                    last_exc = exc
                else:
                    raise
        raise last_exc  # type: ignore[misc]

    return wrapper


class S3Storage:
    def __init__(self, settings: Settings) -> None:
        session_kwargs: dict = {"region_name": settings.aws_region}
        if settings.aws_access_key_id and settings.aws_secret_access_key:
            session_kwargs["aws_access_key_id"] = settings.aws_access_key_id
            session_kwargs["aws_secret_access_key"] = settings.aws_secret_access_key

        session = boto3.Session(**session_kwargs)
        self._client = session.client("s3")
        self._bucket = settings.s3_bucket_name

    @_retry_on_transient
    def upload_file(self, local_path: Path, s3_key: str) -> str:
        logger.info("Uploading %s -> s3://%s/%s", local_path, self._bucket, s3_key)
        self._client.upload_file(str(local_path), self._bucket, s3_key)
        return f"s3://{self._bucket}/{s3_key}"

    def upload_thumbnail(self, thumbnail_url: str, s3_key: str) -> str:
        """Download a thumbnail from a URL and upload it to S3."""
        logger.info("Downloading thumbnail from %s", thumbnail_url)
        response = httpx.get(thumbnail_url, timeout=30, follow_redirects=True)
        response.raise_for_status()

        return self._upload_bytes(response.content, s3_key, content_type="image/jpeg")

    @_retry_on_transient
    def _upload_bytes(self, data: bytes, s3_key: str, content_type: str = "") -> str:
        extra_args = {}
        if content_type:
            extra_args["ContentType"] = content_type

        self._client.put_object(
            Bucket=self._bucket,
            Key=s3_key,
            Body=data,
            **extra_args,
        )
        return f"s3://{self._bucket}/{s3_key}"

    @_retry_on_transient
    def download_file(self, s3_key: str, local_path: Path) -> Path:
        """Download an object from S3 to a local path."""
        logger.info("Downloading s3://%s/%s -> %s", self._bucket, s3_key, local_path)
        local_path.parent.mkdir(parents=True, exist_ok=True)
        self._client.download_file(self._bucket, s3_key, str(local_path))
        return local_path


class DynamoDBStorage:
    def __init__(self, settings: Settings) -> None:
        session_kwargs: dict = {"region_name": settings.aws_region}
        if settings.aws_access_key_id and settings.aws_secret_access_key:
            session_kwargs["aws_access_key_id"] = settings.aws_access_key_id
            session_kwargs["aws_secret_access_key"] = settings.aws_secret_access_key

        session = boto3.Session(**session_kwargs)
        resource = session.resource("dynamodb")
        self._table = resource.Table(settings.dynamodb_table_name)

    @_retry_on_transient
    def save_content(self, item: ContentItem) -> None:
        logger.info("Saving content %s to DynamoDB", item.content_id)
        raw = json.loads(json.dumps(item.model_dump()), parse_float=Decimal)
        self._table.put_item(Item=raw)

    @_retry_on_transient
    def get_content(self, content_id: str) -> ContentItem | None:
        response = self._table.get_item(Key={"content_id": content_id})
        data = response.get("Item")
        if data is None:
            return None
        return ContentItem(**data)

    @_retry_on_transient
    def save_transcript(self, item: TranscriptItem) -> None:
        logger.info("Saving transcript %s to DynamoDB", item.transcript_id)
        raw = json.loads(json.dumps(item.model_dump()), parse_float=Decimal)
        raw["record_type"] = "transcript"
        self._table.put_item(Item=raw)

    @_retry_on_transient
    def get_transcript(self, transcript_id: str) -> TranscriptItem | None:
        response = self._table.get_item(Key={"content_id": transcript_id})
        data = response.get("Item")
        if data is None:
            return None
        data.pop("record_type", None)
        return TranscriptItem(**data)

    @_retry_on_transient
    def get_transcript_by_content(self, content_id: str) -> TranscriptItem | None:
        response = self._table.scan(
            FilterExpression="content_id = :cid AND record_type = :rt",
            ExpressionAttributeValues={
                ":cid": content_id,
                ":rt": "transcript",
            },
            Limit=1,
        )
        items = response.get("Items", [])
        if not items:
            return None
        data = items[0]
        data.pop("record_type", None)
        return TranscriptItem(**data)

    # --------------- Analysis operations ---------------

    @_retry_on_transient
    def save_analysis(self, report: AnalysisReport) -> None:
        logger.info("Saving analysis %s to DynamoDB", report.report_id)
        raw = json.loads(json.dumps(report.model_dump()), parse_float=Decimal)
        raw["record_type"] = "analysis"
        self._table.put_item(Item=raw)

    @_retry_on_transient
    def get_analysis(self, report_id: str) -> AnalysisReport | None:
        response = self._table.get_item(Key={"content_id": report_id})
        data = response.get("Item")
        if data is None:
            return None
        data.pop("record_type", None)
        return AnalysisReport(**data)

    @_retry_on_transient
    def get_analysis_by_content(self, content_id: str) -> AnalysisReport | None:
        response = self._table.scan(
            FilterExpression="content_id = :cid AND record_type = :rt",
            ExpressionAttributeValues={
                ":cid": content_id,
                ":rt": "analysis",
            },
            Limit=1,
        )
        items = response.get("Items", [])
        if not items:
            return None
        data = items[0]
        data.pop("record_type", None)
        return AnalysisReport(**data)

    # --------------- Summary operations ---------------

    @_retry_on_transient
    def save_summary(self, item: SummaryItem) -> None:
        logger.info("Saving summary %s to DynamoDB", item.summary_id)
        raw = json.loads(json.dumps(item.model_dump()), parse_float=Decimal)
        raw["record_type"] = "summary"
        self._table.put_item(Item=raw)

    @_retry_on_transient
    def get_summary(self, summary_id: str) -> SummaryItem | None:
        response = self._table.get_item(Key={"content_id": summary_id})
        data = response.get("Item")
        if data is None:
            return None
        data.pop("record_type", None)
        return SummaryItem(**data)

    @_retry_on_transient
    def get_summary_by_content(self, content_id: str) -> SummaryItem | None:
        response = self._table.scan(
            FilterExpression="content_id = :cid AND record_type = :rt",
            ExpressionAttributeValues={
                ":cid": content_id,
                ":rt": "summary",
            },
            Limit=1,
        )
        items = response.get("Items", [])
        if not items:
            return None
        data = items[0]
        data.pop("record_type", None)
        return SummaryItem(**data)
