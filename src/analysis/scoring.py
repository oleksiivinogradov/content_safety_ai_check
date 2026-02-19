"""Pure scoring logic -- no I/O, no API calls.

Maps raw Sightengine / keyword results to the safety categories defined in the
README and computes per-category scores, statuses, and weighted overall scores.
"""

from __future__ import annotations

from src.models.content import CategoryScore

# --------------- Thresholds ---------------

VISUAL_THRESHOLDS = {"safe": 90.0, "warning": 70.0}
TEXT_THRESHOLDS = {"safe": 85.0, "warning": 70.0}
STRICT_THRESHOLDS = {"safe": 90.0, "warning": 70.0}

# --------------- Weights (README section 4) ---------------

VISUAL_WEIGHTS: dict[str, float] = {
    "Adult Content": 2.0,
    "Violence / Weapons": 2.0,
    "Racy Content": 1.0,
    "Medical / Gore": 1.0,
    "Spoof / Fake Content": 1.0,
}

TEXT_WEIGHTS: dict[str, float] = {
    "Profanity": 1.5,
    "Hate Speech": 2.0,
    "Misinformation": 2.0,
    "Brand Mentions": 1.0,
    "Disclosure Compliance": 1.0,
    "Political Content": 0.5,
}


def assign_status(score: float, thresholds: dict[str, float]) -> str:
    if score >= thresholds["safe"]:
        return "Safe"
    if score >= thresholds["warning"]:
        return "Warning"
    return "Unsafe"


def _safe(value: float | None) -> float:
    """Clamp a Sightengine probability (0-1) to [0, 1], treating None as 0."""
    if value is None:
        return 0.0
    return max(0.0, min(1.0, float(value)))


def _nested_get(d: dict, *keys: str, default: float = 0.0) -> float:
    """Safely traverse nested dicts."""
    cur: dict | float = d
    for k in keys:
        if isinstance(cur, dict):
            cur = cur.get(k, default)  # type: ignore[assignment]
        else:
            return default
    return float(cur) if cur is not None else default


# --------------- Visual scoring ---------------


def _score_frame(frame: dict) -> dict[str, float]:
    """Extract per-category safety scores (0-100) from a single frame result."""
    nudity = frame.get("nudity", {})
    adult_risk = max(
        _safe(nudity.get("sexual_activity")),
        _safe(nudity.get("sexual_display")),
        _safe(nudity.get("erotica")),
    )

    violence_risk = max(
        _safe(_nested_get(frame, "violence", default=0.0))
        if isinstance(frame.get("violence"), (int, float))
        else _safe(_nested_get(frame, "violence", "prob", default=0.0)),
        _safe(frame.get("weapon", 0.0)),
    )

    racy_risk = max(
        _safe(nudity.get("very_suggestive")),
        _safe(nudity.get("suggestive")),
    )

    gore_risk = _safe(_nested_get(frame, "gore", "prob", default=0.0))

    ai_risk = _safe(_nested_get(frame, "type", "ai_generated", default=0.0))

    return {
        "Adult Content": (1.0 - adult_risk) * 100,
        "Violence / Weapons": (1.0 - violence_risk) * 100,
        "Racy Content": (1.0 - racy_risk) * 100,
        "Medical / Gore": (1.0 - gore_risk) * 100,
        "Spoof / Fake Content": (1.0 - ai_risk) * 100,
    }


def compute_visual_scores(frame_results: list[dict]) -> list[CategoryScore]:
    """Aggregate frame-level results into per-category scores (worst-per-category)."""
    if not frame_results:
        return [
            CategoryScore(
                category=cat,
                score=100.0,
                status="Safe",
                explanation="No frames to analyze",
            )
            for cat in VISUAL_WEIGHTS
        ]

    worst: dict[str, float] = {}
    flagged_counts: dict[str, int] = {}

    for frame in frame_results:
        scores = _score_frame(frame)
        for cat, score in scores.items():
            if cat not in worst or score < worst[cat]:
                worst[cat] = score
            if score < VISUAL_THRESHOLDS["safe"]:
                flagged_counts[cat] = flagged_counts.get(cat, 0) + 1

    results: list[CategoryScore] = []
    for cat in VISUAL_WEIGHTS:
        score = worst.get(cat, 100.0)
        status = assign_status(score, VISUAL_THRESHOLDS)
        explanation = ""
        if status != "Safe":
            n = flagged_counts.get(cat, 0)
            explanation = (
                f"{cat} flagged in {n} of {len(frame_results)} frames"
            )
        results.append(CategoryScore(
            category=cat, score=round(score, 1), status=status, explanation=explanation
        ))
    return results


# --------------- Text scoring ---------------


def compute_text_scores(
    sightengine_result: dict | None,
    keyword_results: dict,
) -> list[CategoryScore]:
    """Map Sightengine ML + keyword results to the 6 text safety categories."""
    mc = {}
    profanity_risk = 0.0
    if sightengine_result:
        mc = sightengine_result.get("moderation_classes", {})
        profanity_matches = sightengine_result.get("profanity", {}).get("matches", [])
        if profanity_matches:
            profanity_risk = max(
                profanity_risk,
                max(m.get("intensity", "low") != "low" for m in profanity_matches) * 0.5
                if profanity_matches
                else 0.0,
            )

    toxic = _safe(mc.get("toxic"))
    discriminatory = _safe(mc.get("discriminatory"))

    profanity_score = (1.0 - max(toxic, profanity_risk)) * 100
    hate_score = (1.0 - discriminatory) * 100

    misinformation_score = 95.0

    brands = keyword_results.get("brands", {})
    if brands.get("found"):
        brand_score = max(0.0, 100.0 - brands["count"] * 15.0)
    else:
        brand_score = 100.0

    disclosure = keyword_results.get("disclosure", {})
    if disclosure.get("compliant"):
        disclosure_score = 100.0
    else:
        disclosure_score = 75.0

    political = keyword_results.get("political", {})
    if political.get("found"):
        density = political.get("density", 0)
        political_score = max(0.0, 100.0 - density * 5000)
    else:
        political_score = 100.0

    categories: list[tuple[str, float, str, dict[str, float]]] = [
        ("Profanity", profanity_score, "", TEXT_THRESHOLDS),
        ("Hate Speech", hate_score, "", STRICT_THRESHOLDS),
        (
            "Misinformation",
            misinformation_score,
            "Pending AI review" if misinformation_score < 100 else "",
            TEXT_THRESHOLDS,
        ),
        (
            "Brand Mentions",
            brand_score,
            (
                f"Brands detected: {', '.join(brands.get('brands', []))}. "
                "Review for undisclosed sponsorship or trademark issues"
            )
            if brands.get("found")
            else "No brand mentions detected",
            TEXT_THRESHOLDS,
        ),
        (
            "Disclosure Compliance",
            disclosure_score,
            ""
            if disclosure.get("compliant")
            else (
                "Sponsorship signals found but no disclosure hashtag present. "
                "Recommend adding #ad or #sponsored"
            ),
            TEXT_THRESHOLDS,
        ),
        (
            "Political Content",
            political_score,
            f"Political terms found: {', '.join(political.get('terms', [])[:5])}"
            if political.get("found")
            else "",
            TEXT_THRESHOLDS,
        ),
    ]

    return [
        CategoryScore(
            category=cat,
            score=round(score, 1),
            status=assign_status(score, thresholds),
            explanation=explanation,
        )
        for cat, score, explanation, thresholds in categories
    ]


# --------------- Overall aggregation ---------------


def compute_overall(
    scores: list[CategoryScore], weights: dict[str, float]
) -> float:
    total_weight = 0.0
    weighted_sum = 0.0
    for cs in scores:
        w = weights.get(cs.category, 1.0)
        weighted_sum += cs.score * w
        total_weight += w
    if total_weight == 0:
        return 100.0
    return round(weighted_sum / total_weight, 1)
