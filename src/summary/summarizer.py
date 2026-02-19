from __future__ import annotations

import logging

import anthropic

logger = logging.getLogger(__name__)

CLAUDE_MODEL = "claude-sonnet-4-20250514"
MAX_TOKENS = 2048


class SummarizerError(Exception):
    """Raised when Claude AI summarization fails."""


class ClaudeSummarizer:
    """Wraps the Anthropic Messages API for content safety summarization."""

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise SummarizerError("ANTHROPIC_API_KEY is not configured")
        self._client = anthropic.Anthropic(api_key=api_key)

    def summarize(self, prompt: str) -> str:
        """Send a prompt to Claude and return the text response."""
        logger.info("Sending summarization request to Claude (%s)", CLAUDE_MODEL)

        try:
            message = self._client.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=MAX_TOKENS,
                messages=[{"role": "user", "content": prompt}],
            )
        except anthropic.AuthenticationError as exc:
            raise SummarizerError(f"Anthropic authentication failed: {exc}") from exc
        except anthropic.RateLimitError as exc:
            raise SummarizerError(f"Anthropic rate limit exceeded: {exc}") from exc
        except anthropic.APITimeoutError as exc:
            raise SummarizerError(f"Anthropic API timed out: {exc}") from exc
        except anthropic.APIError as exc:
            raise SummarizerError(f"Anthropic API error: {exc}") from exc

        text = message.content[0].text if message.content else ""
        logger.info(
            "Claude response received: %d chars, stop_reason=%s",
            len(text),
            message.stop_reason,
        )
        return text
