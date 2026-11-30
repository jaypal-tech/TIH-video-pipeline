from pydantic import BaseModel, Field

from tih.story.critique import _normal
from tih.story.models import Beat, Episode


class ScriptFinding(BaseModel):
    beat: str = Field(description="The id of the beat the finding is about, such as e1c2b3.")
    quote: str = Field(
        description="Words copied exactly from that beat's picture, line or on-screen text that show the problem."
    )
    problem: str = Field(description="What is wrong, in one or two plain sentences.")
    fix: str = Field(description="The smallest change that fixes it.")


class ScriptCritique(BaseModel):
    findings: list[ScriptFinding]


def _beat_texts(beat: Beat) -> list[str]:
    texts = [beat.picture]
    if beat.line:
        texts.append(beat.line.text)
    texts += [overlay.text for overlay in beat.overlays]
    return [_normal(text) for text in texts]


def verified(findings: list[ScriptFinding], script: Episode) -> tuple[list[ScriptFinding], int]:
    """Keep findings whose beat exists and whose quote is in that beat's own words; count the rest dropped."""
    texts = {beat.id: _beat_texts(beat) for clip in script.clips for beat in clip.beats}
    kept = []
    for finding in findings:
        quote = _normal(finding.quote)
        if quote and any(quote in text for text in texts.get(finding.beat, [])):
            kept.append(finding)
    return kept, len(findings) - len(kept)


def render_findings(findings: list[ScriptFinding], applied: bool) -> str:
    out = ["# Script review", ""]
    if not findings:
        return "\n".join(out + ["Nothing to change.", ""])
    out.append(
        "The Writer revised the script for these findings, and the revision was applied."
        if applied
        else "The Writer's revision was not applied; the script stands as first written."
    )
    for finding in findings:
        out += ["", f"## {finding.beat}", f"- **Quote:** {finding.quote}", f"- **Problem:** {finding.problem}", f"- **Fix:** {finding.fix}"]
    return "\n".join(out + [""])
