from __future__ import annotations

import json
import logging

from src.config import Settings
from src.ingestion.storage import DynamoDBStorage
from src.models.content import SummaryItem, SummarizeResponse
from src.summary.prompt import build_summary_prompt
from src.summary.summarizer import ClaudeSummarizer, SummarizerError

logger = logging.getLogger(__name__)


class SummaryService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._summarizer = ClaudeSummarizer(settings.anthropic_api_key)
        self._dynamo = DynamoDBStorage(settings)

    def summarize(self, content_id: str) -> SummarizeResponse:
        errors: list[str] = []

        content = self._dynamo.get_content(content_id)
        if content is None:
            return SummarizeResponse(
                status="error", errors=[f"Content {content_id} not found"]
            )

        transcript = self._dynamo.get_transcript_by_content(content_id)
        if transcript is None:
            errors.append("No transcript found — summary will lack spoken-word context")

        report = self._dynamo.get_analysis_by_content(content_id)
        if report is None:
            errors.append("No analysis report found — summary will lack safety scores")

        prompt = build_summary_prompt(content, transcript, report)

        try:
            raw_response = self._summarizer.summarize(prompt)
        except SummarizerError as exc:
            return SummarizeResponse(
                status="error", errors=[f"Claude summarization failed: {exc}"]
            )

        summary = self._parse_response(raw_response, content_id)

        try:
            self._dynamo.save_summary(summary)
        except Exception as exc:
            msg = f"DynamoDB save failed: {exc}"
            logger.error(msg)
            errors.append(msg)

        status = "success" if not errors else "partial"
        return SummarizeResponse(status=status, summary=summary, errors=errors)

    def get_summary(self, summary_id: str) -> SummaryItem | None:
        return self._dynamo.get_summary(summary_id)

    def get_summary_by_content(self, content_id: str) -> SummaryItem | None:
        return self._dynamo.get_summary_by_content(content_id)

    @staticmethod
    def _parse_response(raw: str, content_id: str) -> SummaryItem:
        """Parse Claude's JSON response into a SummaryItem.

        Falls back gracefully if the response isn't valid JSON.
        """
        text = raw.strip()
        if text.startswith("```"):
            first_nl = text.index("\n") if "\n" in text else 3
            text = text[first_nl + 1 :]
            if text.endswith("```"):
                text = text[:-3]
            text = text.strip()

        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            logger.warning("Claude returned non-JSON response; using raw text as content_meaning")
            return SummaryItem(
                content_id=content_id,
                content_meaning=raw[:2000],
                transcript_summary="",
                risk_flags=[],
                overall_recommendation="Could not parse structured summary from AI response.",
            )

        risk_flags = data.get("risk_flags", [])
        if isinstance(risk_flags, str):
            risk_flags = [risk_flags] if risk_flags else []

        return SummaryItem(
            content_id=content_id,
            content_meaning=str(data.get("content_meaning", "")),
            transcript_summary=str(data.get("transcript_summary", "")),
            risk_flags=[str(f) for f in risk_flags],
            overall_recommendation=str(data.get("overall_recommendation", "")),
        )
