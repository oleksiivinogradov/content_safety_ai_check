from __future__ import annotations

import logging
import re

import requests

logger = logging.getLogger(__name__)

SIGHTENGINE_TEXT_URL = "https://api.sightengine.com/1.0/text/check.json"

DISCLOSURE_PATTERNS = re.compile(
    r"#ad\b|#sponsored\b|#partner\b|#paidpartnership\b|#collab\b"
    r"|paid\s+partnership|sponsored\s+by|in\s+collaboration\s+with",
    re.IGNORECASE,
)

SPONSORSHIP_SIGNALS = re.compile(
    r"use\s+(?:my\s+)?code\b|link\s+in\s+bio\b|discount\b|coupon\b"
    r"|check\s+(?:it\s+)?out\b.*(?:link|shop)|swipe\s+up",
    re.IGNORECASE,
)

POLITICAL_KEYWORDS = re.compile(
    r"\b(?:election|vote|voting|ballot|democrat|republican|congress"
    r"|senator|governor|president|legislation|bill\s+\d|political\s+party"
    r"|campaign\s+finance|lobby|partisan|geopolitical|immigration\s+policy"
    r"|gun\s+control|abortion\s+(?:ban|rights|law))\b",
    re.IGNORECASE,
)

BRAND_PATTERNS = re.compile(
    r"\b(?:Nike|Adidas|Apple|Samsung|Google|Amazon|Coca[\s-]?Cola|Pepsi"
    r"|McDonald'?s|Starbucks|Netflix|Disney|Microsoft|Meta|Tesla"
    r"|Louis\s+Vuitton|Gucci|Prada|Chanel|Dior|Zara|H&M"
    r"|Sephora|Ulta|Fenty|Glossier|Rare\s+Beauty"
    r"|Gymshark|Lululemon|Shein|Fashion\s+Nova)\b",
    re.IGNORECASE,
)


class TextAnalysisError(Exception):
    """Raised when Sightengine text analysis fails."""


class SightengineTextAnalyzer:
    """Wraps Sightengine's text moderation API (ML + rules modes)."""

    def __init__(self, api_user: str, api_secret: str) -> None:
        if not api_user or not api_secret:
            raise TextAnalysisError(
                "SIGHTENGINE_API_USER / SIGHTENGINE_API_SECRET not configured"
            )
        self._api_user = api_user
        self._api_secret = api_secret

    def analyze_text(self, text: str) -> dict:
        """Send text to Sightengine ML + rules moderation. Returns raw response."""
        if not text.strip():
            return {"moderation_classes": {}, "profanity": {"matches": []}}

        data = {
            "text": text[:10_000],
            "mode": "ml,rules",
            "models": "general,self-harm",
            "lang": "en",
            "api_user": self._api_user,
            "api_secret": self._api_secret,
        }
        resp = requests.post(SIGHTENGINE_TEXT_URL, data=data, timeout=30)
        resp.raise_for_status()
        result = resp.json()

        if result.get("status") != "success":
            raise TextAnalysisError(
                f"Sightengine text API error: {result.get('error', result)}"
            )
        return result


class KeywordDetector:
    """Custom keyword / regex detectors for categories Sightengine does not cover."""

    @staticmethod
    def detect_brand_mentions(text: str) -> dict:
        matches = BRAND_PATTERNS.findall(text)
        return {
            "found": len(matches) > 0,
            "brands": list(set(matches)),
            "count": len(matches),
        }

    @staticmethod
    def detect_disclosure(text: str) -> dict:
        has_disclosure = bool(DISCLOSURE_PATTERNS.search(text))
        has_sponsorship_signals = bool(SPONSORSHIP_SIGNALS.search(text))
        return {
            "has_disclosure": has_disclosure,
            "has_sponsorship_signals": has_sponsorship_signals,
            "compliant": has_disclosure or not has_sponsorship_signals,
        }

    @staticmethod
    def detect_political_content(text: str) -> dict:
        matches = POLITICAL_KEYWORDS.findall(text)
        word_count = max(len(text.split()), 1)
        density = len(matches) / word_count
        return {
            "found": len(matches) > 0,
            "terms": list(set(matches)),
            "count": len(matches),
            "density": density,
        }
