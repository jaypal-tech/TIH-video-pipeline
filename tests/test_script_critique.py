from tih.story.models import NARRATOR, Beat, Clip, Delivery, Episode, Evidence, Line, Overlay
from tih.story.script_critique import ScriptFinding, render_findings, verified


def script() -> Episode:
    first = Beat(
        id="e1c1b1",
        start_s=0.0,
        picture="A wide shot of an empty hall at dusk.",
        line=Line(
            speaker=NARRATOR,
            text="The hall had been empty for a year.",
            delivery=Delivery.narration,
            evidence=Evidence.narration,
        ),
        overlays=[Overlay(kind="super", text="DUSK · THE HALL", start_s=0.0)],
    )
    second = Beat(
        id="e1c1b2",
        start_s=4.0,
        picture="A man opens the heavy door.",
        line=Line(speaker="MAN", text="Who is there?", delivery=Delivery.face, evidence=Evidence.dramatized),
    )
    clip = Clip(number=1, place="The hall", start_s=0.0, end_s=10.0, beats=[first, second])
    return Episode(number=1, title="Demo", runtime_s=60, clips=[clip], next_opens="A knock.")


def finding(beat="e1c1b1", quote="empty for a year") -> ScriptFinding:
    return ScriptFinding(beat=beat, quote=quote, problem="It restates the shot.", fix="Cut the line.")


def test_verified_keeps_a_finding_whose_quote_is_in_its_beat():
    kept, dropped = verified([finding()], script())
    assert kept == [finding()] and dropped == 0


def test_verified_drops_an_invented_quote():
    kept, dropped = verified([finding(quote="a hall full of ghosts")], script())
    assert kept == [] and dropped == 1


def test_verified_drops_an_unknown_beat():
    kept, dropped = verified([finding(beat="e9c9b9")], script())
    assert kept == [] and dropped == 1


def test_verified_drops_a_quote_that_belongs_to_another_beat():
    kept, dropped = verified([finding(beat="e1c1b2", quote="empty for a year")], script())
    assert kept == [] and dropped == 1


def test_verified_matches_ignoring_case_and_spacing():
    kept, _ = verified([finding(quote="EMPTY   for\na YEAR")], script())
    assert len(kept) == 1


def test_verified_finds_quotes_in_the_picture_and_the_overlay():
    kept, _ = verified([finding(quote="empty hall at dusk"), finding(quote="DUSK · THE HALL")], script())
    assert len(kept) == 2


def test_render_findings_says_whether_the_revision_was_applied():
    applied = render_findings([finding()], applied=True)
    skipped = render_findings([finding()], applied=False)
    assert "e1c1b1" in applied and "It restates the shot." in applied and "Cut the line." in applied
    assert "applied" in applied.lower() and "not applied" not in applied.lower()
    assert "not applied" in skipped.lower()
