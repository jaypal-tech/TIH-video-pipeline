from pathlib import Path

import pytest
import yaml

from tih.paths import RunPaths
from tih.series import CraftTargets, SeriesConfig, load_series
from tih.stages.record import run_record
from tih.stages.registry import RunContext
from tih.story.models import NARRATOR, Beat, Canon, Clip, Delivery, Episode, Evidence, Line
from tih.story.script import (
    EpisodeStory,
    ScriptChange,
    Turn,
    check_script,
    pace_report,
    render_script,
    render_script_changes,
)

ROOT = Path(__file__).parents[1]
LAST_SPEECH = "That is the last speech he will ever make."
CONFIG = SeriesConfig(title="Demo", episodes=30)


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    ctx = RunContext(paths=RunPaths("lincoln", None, root=tmp_path))
    run_record(ctx)
    stage = ctx.paths.stage_dir("record")
    episodes = yaml.safe_load((stage / "script.yaml").read_text("utf-8"))
    canon = Canon(**yaml.safe_load((stage / "canon.yaml").read_text("utf-8")))
    return Episode(**episodes[0]), canon


def beats(script: Episode) -> list[Beat]:
    return [beat for clip in script.clips for beat in clip.beats]


def rules(violations) -> list[str]:
    return [v.rule for v in violations]


def with_line(script: Episode, text: str) -> Beat:
    return next(b for b in beats(script) if b.line and b.line.text == text)


def test_draft_episode_one_passes(record):
    draft, canon = record
    assert check_script(draft, 1, canon, CONFIG, draft) == []


def test_wrong_episode_number_is_a_violation(record):
    draft, canon = record
    assert rules(check_script(draft, 2, canon, CONFIG, draft)) == ["number"]


@pytest.mark.parametrize("runtime", [59, 95])
def test_runtime_outside_range_is_a_violation(record, runtime):
    draft, canon = record
    script = draft.model_copy(deep=True)
    script.runtime_s = runtime
    assert "runtime" in rules(check_script(script, 1, canon, CONFIG, draft))


def test_beats_out_of_order_is_a_violation(record):
    draft, canon = record
    script = draft.model_copy(deep=True)
    beats(script)[2].start_s = 0.0
    beats(script)[1].start_s = 5.0
    assert rules(check_script(script, 1, canon, CONFIG, draft)) == ["timing"]


def test_changed_real_words_is_caught(record):
    draft, canon = record
    script = draft.model_copy(deep=True)
    beat = next(b for b in beats(script) if b.line and b.line.evidence == "real_words")
    beat.line.text = beat.line.text.replace("e", "a", 1)
    found = check_script(script, 1, canon, CONFIG, None)
    assert rules(found) == ["real_words"]
    assert beat.line.text in found[0].detail


def test_curly_apostrophe_is_not_the_same_text(record):
    draft, canon = record
    script = draft.model_copy(deep=True)
    beat = next(b for b in beats(script) if b.line and b.line.evidence == "reported")
    beat.line.text = beat.line.text.replace(".", "’.", 1) if "'" not in beat.line.text else beat.line.text.replace("'", "’")
    assert rules(check_script(script, 1, canon, CONFIG, None)) == ["reported"]


def test_dropping_a_protected_line_is_caught(record):
    draft, canon = record
    script = draft.model_copy(deep=True)
    for clip in script.clips:
        clip.beats = [b for b in clip.beats if not (b.line and b.line.text == LAST_SPEECH)]
    found = check_script(script, 1, canon, CONFIG, draft)
    assert rules(found) == ["protected_dropped"]
    assert LAST_SPEECH in found[0].detail


def test_dropping_a_repeated_protected_line_is_caught(record):
    draft, canon = record
    doubled = draft.model_copy(deep=True)
    source = with_line(doubled, LAST_SPEECH)
    copy = source.model_copy(deep=True)
    copy.id = "extra"
    copy.start_s = source.start_s
    clip = next(c for c in doubled.clips if source in c.beats)
    clip.beats.insert(clip.beats.index(source) + 1, copy)
    assert rules(check_script(draft, 1, canon, CONFIG, doubled)) == ["protected_dropped"]


def test_editing_a_dramatized_line_is_allowed(record):
    draft, canon = record
    script = draft.model_copy(deep=True)
    with_line(script, "You could hit him from here.").line.text = "One shot. From here."
    assert check_script(script, 1, canon, CONFIG, draft) == []


def test_a_dramatized_final_line_is_allowed(record):
    draft, canon = record
    script = draft.model_copy(deep=True)
    beats(script)[-1].line = Line(speaker="BOOTH", text="Done.", delivery="face", evidence="dramatized")
    assert check_script(script, 1, canon, CONFIG, draft) == []


def test_no_draft_skips_the_dropped_check(record):
    draft, canon = record
    script = draft.model_copy(deep=True)
    for clip in script.clips:
        clip.beats = [b for b in clip.beats if not (b.line and b.line.text == LAST_SPEECH)]
    assert check_script(script, 1, canon, CONFIG, None) == []


def test_render_script_shows_time_speaker_and_label(record):
    draft, _ = record
    page = render_script(draft)
    assert "0.0" in page
    assert "BOOTH: You could hit him from here." in page
    assert "REPORTED" in page


def test_render_changes_lists_before_after_reason():
    change = ScriptChange(beat="e1c1b1", before="Old line.", after="New line.", reason="Sharper hook.")
    page = render_script_changes("The Last Speech", [change], had_draft=True)
    assert all(text in page for text in ("e1c1b1", "Old line.", "New line.", "Sharper hook."))


def test_render_changes_without_draft_says_written_from_plan():
    page = render_script_changes("Episode 6", [], had_draft=False)
    assert "Written from the season plan; there was no draft." in page


SPEAKERS = {LAST_SPEECH: "BOOTH"}


def test_changed_label_on_protected_line_is_caught(record):
    draft, canon = record
    script = draft.model_copy(deep=True)
    with_line(script, LAST_SPEECH).line.evidence_label = "REPORTED · 1867"
    assert rules(check_script(script, 1, canon, CONFIG, draft)) == ["protected_dropped"]


def test_canon_line_marked_dramatized_is_caught_without_draft(record):
    draft, canon = record
    script = draft.model_copy(deep=True)
    with_line(script, LAST_SPEECH).line.evidence = Evidence.dramatized
    assert rules(check_script(script, 1, canon, CONFIG, None)) == ["mislabelled"]


def test_canon_line_given_to_wrong_speaker_is_caught_without_draft(record):
    draft, canon = record
    script = draft.model_copy(deep=True)
    with_line(script, LAST_SPEECH).line.speaker = "ATZERODT"
    found = check_script(script, 1, canon, CONFIG, None, SPEAKERS)
    assert rules(found) == ["wrong_speaker"]
    assert "BOOTH" in found[0].detail


def test_empty_script_is_a_violation(record):
    draft, canon = record
    script = draft.model_copy(deep=True)
    script.clips = []
    assert "empty" in rules(check_script(script, 1, canon, CONFIG, None))


def test_clip_without_beats_is_a_violation(record):
    draft, canon = record
    script = draft.model_copy(deep=True)
    script.clips[1].beats = []
    assert rules(check_script(script, 1, canon, CONFIG, None)) == ["empty"]


def story_of(turns=3, question="Who are the other two targets?"):
    kinds = ["reveal", "escalation", "refusal", "decision", "twist"]
    return EpisodeStory(
        who="BOOTH",
        wants="Powell to shoot the President tonight.",
        blocked_by="Powell, and the crowd.",
        turns=[Turn(at_s=10.0 * i, beat="e1c1b1", kind=kinds[i], what=f"Turn {i}.") for i in range(turns)],
        question=question,
    )


TARGETS = CraftTargets(turns=(4, 5), talk_share=0.55, words_per_line=5, max_places=2)


def test_pace_report_counts_episode_one(record):
    draft, _ = record
    report = pace_report(draft, story_of(3))
    assert report.turns == 3
    assert report.places == 4
    assert report.longest_silence_s >= 9
    assert 0 < report.talk_share < 1


def test_pace_report_without_targets(record):
    draft, _ = record
    story = story_of()
    page = render_script(draft, story, pace_report(draft, story), None)
    assert "| Turns | — |" in page


def test_pace_report_with_no_lines(record):
    draft, _ = record
    script = draft.model_copy(deep=True)
    for beat in beats(script):
        beat.line = None
    report = pace_report(script, story_of())
    assert report.talk_share == 0 and report.words_per_line == 0


def test_places_ignore_time_suffix(record):
    draft, _ = record
    script = draft.model_copy(deep=True)
    script.clips[0].place = "The lawn · night"
    script.clips[1].place = "The lawn"
    for clip in script.clips[2:]:
        clip.place = "The lawn, at dawn"
    assert pace_report(script, story_of()).places == 2


def test_render_script_opens_with_story_and_pace(record):
    draft, _ = record
    story = story_of(4)
    page = render_script(draft, story, pace_report(draft, story), TARGETS)
    assert page.index("## The story") < page.index("## Pace") < page.index("### Clip 1")
    assert "Who are the other two targets?" in page
    assert "4–5" in page and "55%" in page


def test_story_turn_with_unknown_beat_is_marked(record):
    draft, _ = record
    story = story_of(1)
    story.turns[0].beat = "nope"
    assert "(beat not found)" in render_script(draft, story, pace_report(draft, story), TARGETS)


def test_lincoln_series_has_craft_targets():
    craft = load_series("lincoln").craft
    assert craft.turns == (3, 4)
    assert craft.narration_share == 0.15
    assert craft.talk_share == 0.55


def test_lincoln_ending_is_a_cliff_not_a_narrated_card():
    ending = load_series("lincoln").ending_convention.lower()
    assert "cliff" in ending and "optional" in ending
    assert "narrator says" not in ending


def test_pace_report_measures_narration_share(record):
    draft, _ = record
    script = draft.model_copy(deep=True)
    script.runtime_s = 50
    for beat in beats(script):
        beat.line = None
    narrated = beats(script)[:2]
    for beat, words in zip(narrated, (10, 15)):
        beat.line = Line(
            speaker=NARRATOR,
            text=" ".join(["word"] * words),
            delivery=Delivery.narration,
            evidence=Evidence.narration,
        )
    assert pace_report(script, story_of()).narration_share == 0.2


def test_render_pace_lists_narration_share_target(record):
    draft, _ = record
    story = story_of()
    with_share = TARGETS.model_copy(update={"narration_share": 0.33})
    page = render_script(draft, story, pace_report(draft, story), with_share)
    assert "| Narration share | about 33% |" in page
    page = render_script(draft, story, pace_report(draft, story), TARGETS)
    assert "| Narration share | — |" in page


def test_story_without_flip_and_cliff_still_loads(record):
    draft, _ = record
    story = story_of()
    assert story.flip is None and story.cliff is None
    page = render_script(draft, story, pace_report(draft, story), None)
    assert "Flip" not in page and "Cliff" not in page


def test_render_shows_flip_and_cliff_between_turns_and_question(record):
    draft, _ = record
    story = story_of().model_copy(update={"flip": "Powell refuses a second time.", "cliff": "Booth turns his back on the window."})
    page = render_script(draft, story, pace_report(draft, story), None)
    assert "- **Flip:** Powell refuses a second time." in page
    assert "- **Cliff:** Booth turns his back on the window." in page
    assert page.index("- **Turns:**") < page.index("**Flip:**") < page.index("**Cliff:**") < page.index("**Ending question:**")
