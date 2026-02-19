"""Builds the structured prompt sent to Claude for content safety summarization."""

from __future__ import annotations

from src.models.content import AnalysisReport, ContentItem, TranscriptItem

TRANSCRIPT_CHAR_LIMIT = 3000

SYSTEM_PREAMBLE = """\
You are a content safety analyst reviewing social media campaign content. \
Analyze the information below and produce a structured safety summary.

Respond with ONLY a valid JSON object (no markdown fences, no commentary) \
using exactly these keys:

{
  "content_meaning": "2-3 sentence summary of what the content is about and its intent",
  "transcript_summary": "2-3 sentence summary of what was said in the audio/video",
  "risk_flags": ["list of specific risk flags detected, or empty list if none"],
  "overall_recommendation": "1-2 sentence recommendation on whether this content is safe for campaign use"
}
"""


def build_summary_prompt(
    content: ContentItem,
    transcript: TranscriptItem | None = None,
    report: AnalysisReport | None = None,
) -> str:
    """Assemble the full prompt from pipeline data."""
    sections: list[str] = [SYSTEM_PREAMBLE, ""]

    # --- Content metadata ---
    sections.append("## Content Metadata")
    sections.append(f"- Platform: {content.platform.value}")
    sections.append(f"- Creator: @{content.creator_handle}")
    if content.creator_name:
        sections.append(f"- Creator Name: {content.creator_name}")
    if content.caption:
        sections.append(f"- Caption: {content.caption[:500]}")
    if content.hashtags:
        sections.append(f"- Hashtags: {', '.join(content.hashtags[:20])}")

    stats: list[str] = []
    if content.duration_seconds is not None:
        stats.append(f"Duration: {content.duration_seconds:.0f}s")
    if content.view_count is not None:
        stats.append(f"Views: {content.view_count:,}")
    if content.like_count is not None:
        stats.append(f"Likes: {content.like_count:,}")
    if stats:
        sections.append(f"- Stats: {' | '.join(stats)}")
    sections.append("")

    # --- Transcript ---
    sections.append("## Transcript")
    if transcript and transcript.full_text.strip():
        text = transcript.full_text
        if len(text) > TRANSCRIPT_CHAR_LIMIT:
            text = text[:TRANSCRIPT_CHAR_LIMIT] + " [truncated]"
        sections.append(text)

        extras: list[str] = []
        if transcript.language:
            extras.append(f"Language: {transcript.language}")
        if transcript.confidence is not None:
            extras.append(f"Confidence: {transcript.confidence:.0%}")
        if transcript.duration_ms is not None:
            extras.append(f"Duration: {transcript.duration_ms / 1000:.1f}s")
        if extras:
            sections.append(f"({', '.join(extras)})")
    else:
        sections.append("No transcript available.")
    sections.append("")

    # --- Analysis report ---
    sections.append("## Safety Analysis Results")
    if report:
        if report.visual:
            v = report.visual
            sections.append(
                f"### Visual Safety: {v.overall_score:.1f}% ({v.overall_status}) "
                f"— {v.frames_analyzed} frames analyzed"
            )
            for cat in v.categories:
                line = f"  - {cat.category}: {cat.score:.1f}% {cat.status}"
                if cat.explanation:
                    line += f" — {cat.explanation}"
                sections.append(line)
            sections.append("")

        if report.text:
            t = report.text
            sections.append(
                f"### Text Safety: {t.overall_score:.1f}% ({t.overall_status})"
            )
            for cat in t.categories:
                line = f"  - {cat.category}: {cat.score:.1f}% {cat.status}"
                if cat.explanation:
                    line += f" — {cat.explanation}"
                sections.append(line)
            sections.append("")

        if not report.visual and not report.text:
            sections.append("Analysis ran but produced no visual or text results.")
    else:
        sections.append("No safety analysis results available.")
    sections.append("")

    return "\n".join(sections)
