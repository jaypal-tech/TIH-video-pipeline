from pathlib import Path

import pytest
from test_production import _plan_with, episode_one  # noqa: F401  episode_one is a fixture

from tih.bible import Grade, OverlayStyle, load_bible
from tih.media.ffmpeg import HEIGHT
from tih.media.overlays import (
    SAFE_BOTTOM, _card_lines, drawtext_filters, face_safe_tops, filters, layout, opening_title, overlay_props, track,
    true_card_spans,
)
from tih.scenes import Caption, Narration, narration_pages
from tih.shots import resolve_plan
from tih.stages.cut import grade_filters

ROOT = Path(__file__).parents[1]
GOLD, WARM, INK = "#D3A445", "#EBE6DF", "#060605"


def _style(**extra):
    base = dict(font="r.ttf", font_bold="b.ttf", font_italic="i.ttf")
    return OverlayStyle(**{**base, **extra})


def _brand():
    return _style(label_font="label.ttf", text_color=WARM, accent_color=GOLD, card_color=INK,
                  brand_name="Today In History", brand_tagline="Every date has a story.",
                  time_kicker="On this day", label_tracking=1)


@pytest.fixture
def plan(episode_one):
    return resolve_plan(_plan_with(lambda p: None), episode_one, load_bible("lincoln"))


def _texts(plan, style, shot_id):
    shot = next(s for s in plan.shots if s.id == shot_id)
    return [t for t in layout(plan, style) if shot.start_s <= t.start < shot.start_s + shot.duration]


def test_track_spaces_capital_letters():
    assert track("Booth", 0) == "BOOTH"
    assert track("Ab C", 1) == "A\u200aB C"  # letters spaced, words keep one space


def test_default_style_stays_plain_white(plan):
    assert {t.color for t in layout(plan, _style())} == {"white"}


def test_name_card_name_is_gold_label_and_role_is_warm_text(plan):
    texts = _texts(plan, _brand(), "1.3")
    name = next(t for t in texts if "P O W" in t.text)
    role = next(t for t in texts if "Confederate veteran" in t.text)
    assert (name.color, name.font) == (GOLD, "label.ttf")
    assert (role.color, role.font) == (WARM, "r.ttf")


def test_captions_use_warm_text_color(plan):
    shot = next(s for s in plan.shots if s.id == "1.1")
    caption = next(t for t in _texts(plan, _brand(), "1.1") if t.text in shot.line or shot.line.startswith(t.text))
    assert caption.color == WARM


def test_time_super_gets_a_gold_kicker_above_it(plan):
    texts = _texts(plan, _brand(), "1.1")
    kicker = next(t for t in texts if t.text == track("On this day", 1))
    date = next(t for t in texts if "APRIL 11, 1865" in t.text)
    assert kicker.color == GOLD and kicker.y < date.y


def test_true_card_closes_on_brand_name_and_tagline(plan):
    end = plan.shots[-1]
    texts = [t for t in layout(plan, _brand()) if t.start >= end.start_s]
    name = next(t for t in texts if t.text == track("Today In History", 1))
    tagline = next(t for t in texts if t.text == "Every date has a story.")
    card = next(t for t in texts if "THREE DAYS LATER" in t.text)
    assert name.color == GOLD and card.y < name.y < tagline.y


def test_brand_name_in_corner_after_series_bug_until_true_card(plan):
    texts = layout(plan, _brand())
    corner = [t for t in texts if t.text == track("Today In History", 1) and t.y < 400]
    assert len(corner) == 1
    bug = next(t for t in texts if track("CONSPIRACY", 1) in t.text)
    card = next(t for t in texts if "THREE DAYS LATER" in t.text)
    assert corner[0].start == bug.end and corner[0].end == card.start


def test_grade_balance_pushes_toward_gold():
    assert grade_filters(Grade(eq="contrast=1.05", balance="rh=0.03:bh=-0.03")) == [
        "eq=contrast=1.05", "colorbalance=rh=0.03:bh=-0.03"]


def test_true_card_is_nearly_solid(plan, tmp_path):
    boxes = [f for f in filters(plan, _brand(), tmp_path) if f.startswith("drawbox")]
    assert boxes and all(f"color=0x{INK[1:]}@0.92" in b for b in boxes)


def test_small_labels_get_a_thinner_outline(plan, tmp_path):
    texts = [f for f in filters(plan, _brand(), tmp_path) if f.startswith("drawtext")]
    assert texts and all(("borderw=1" if "label.ttf" in f else "borderw=2") in f for f in texts)


def test_corner_brand_name_is_readable(plan):
    style = _brand()
    corner = next(t for t in layout(plan, style) if t.text == track("Today In History", 1) and t.y < 400)
    assert corner.size == style.tag_size - 2


@pytest.fixture
def style():
    return _brand()


def test_without_captions_layout_is_unchanged(plan, style):
    assert layout(plan, style, captions=None) == layout(plan, style)


def test_pages_replace_whole_line_captions(plan, style):
    pages = [Caption(text="Go on.", start=33.0, end=34.9), Caption(text="I'm listening.", start=34.9, end=36.0)]
    texts = layout(plan, style, captions=pages)
    drawn = [t for t in texts if t.y == style.caption_y]
    assert [(t.text, t.start, t.end) for t in drawn] == [("Go on.", 33.0, 34.9), ("I'm listening.", 34.9, 36.0)]
    assert not any(t.text == shot.line for shot in plan.shots if shot.line for t in texts)


def test_pages_use_the_caption_font_colour_and_size_never_italic(plan, style):
    texts = layout(plan, style, captions=[Caption(text="Go on.", start=1.0, end=2.0)])
    page = next(t for t in texts if t.text == "Go on.")
    assert (page.font, page.size, page.color) == (style.font, style.caption_size, style.text_color)


def test_filters_draw_pages_when_given(plan, style, tmp_path):
    chain = filters(plan, style, tmp_path, captions=[Caption(text="Go on.", start=1.0, end=2.0)])
    assert any(f.read_text(encoding="utf-8") == "Go on." for f in tmp_path.glob("text_*.txt"))
    assert any("between(t,1.000,2.000)" in f for f in chain)


def test_opening_title_is_four_centred_lines_inside_the_opening(style):
    texts = opening_title(["Lincoln: The Conspiracy", "EPISODE 1", "The Last Speech", "WASHINGTON · APRIL 11, 1865"], 5.0, style)
    assert len(texts) == 4
    assert all(t.x == "(w-text_w)/2" and t.start == 0.3 and t.end == 4.7 for t in texts)
    assert [t.y for t in texts] == sorted(t.y for t in texts)
    assert texts[2].size == style.card_size
    assert (texts[0].font, texts[0].size, texts[0].color) == ("label.ttf", style.tag_size, style.accent_color)
    assert texts[0].text == track("Lincoln: The Conspiracy", 1)
    assert (texts[2].font, texts[1].size, texts[1].color) == ("b.ttf", style.name_card_size, style.text_color)


def test_opening_title_wraps_a_long_title_inside_the_frame(style):
    long = "The Assassination of Abraham Lincoln at Fords Theatre"
    texts = opening_title(["Lincoln: The Conspiracy", "EPISODE 1", long, "WASHINGTON · APRIL 11, 1865"], 5.0, style)
    title = [t for t in texts if t.size == style.card_size]
    assert len(title) > 1
    assert " ".join(t.text for t in title) == long
    assert [t.y for t in texts] == sorted(t.y for t in texts)
    assert texts[-1].y < HEIGHT


def test_opening_title_wraps_a_long_tracked_first_line(style):
    texts = opening_title(["A Very Long Series Name That Overflows", "EPISODE 1", "Title"], 5.0, style)
    first = [t for t in texts if t.size == style.tag_size]
    assert len(first) > 1 and all(t.font == "label.ttf" for t in first)


def test_opening_title_without_a_place_line_is_three_texts(style):
    texts = opening_title(["Lincoln: The Conspiracy", "EPISODE 1", "The Last Speech"], 5.0, style)
    assert [(t.font, t.size, t.color) for t in texts] == [
        ("label.ttf", style.tag_size, style.accent_color),
        ("r.ttf", style.name_card_size, style.text_color),
        ("b.ttf", style.card_size, style.text_color),
    ]


def test_filters_draw_their_text_with_the_public_drawtext_function(plan, style, tmp_path):
    chain = filters(plan, style, tmp_path / "a")
    drawn = drawtext_filters(layout(plan, style), style, tmp_path / "b")
    assert [f.replace("/a/", "/b/") for f in chain if f.startswith("drawtext")] == drawn


def test_title_texts_go_through_the_same_drawtext(style, tmp_path):
    texts = opening_title(["Lincoln: The Conspiracy", "EPISODE 1", "The Last Speech"], 5.0, style)
    drawn = drawtext_filters(texts, style, tmp_path)
    assert len(drawn) == 3 and all("between(t,0.300,4.700)" in f for f in drawn)
    assert (tmp_path / "text_002.txt").read_text(encoding="utf-8") == "The Last Speech"


TITLE = ["Lincoln: The Conspiracy", "EPISODE 1", "The Last Speech", "WASHINGTON · APRIL 11, 1865"]


def _tagged(plan):
    """The plan's tag texts: each lined shot's evidence label and each super."""
    labels = [s.evidence_label for s in plan.shots if s.line and s.evidence_label]
    return labels + [o.text for s in plan.shots for o in s.overlays if o.kind == "super"]


def test_overlay_props_put_pages_cards_title_and_true_card_where_layout_does(plan, style):
    pages = [Caption(text="Go on.", start=33.0, end=34.9), Caption(text="I'm listening.", start=34.9, end=36.0)]
    props = overlay_props(plan, style, pages, TITLE, 5.0)
    texts = layout(plan, style, captions=pages)
    assert [(c["text"], c["start"], c["end"]) for c in props["captions"]] == [
        ("Go on.", 33.0, 34.9), ("I'm listening.", 34.9, 36.0)]
    names = [o.text.partition(" · ")[0] for s in plan.shots for o in s.overlays if o.kind == "name_card"]
    assert names and [c["name"] for c in props["cards"]] == [n.upper() for n in names]
    for card in props["cards"]:
        drawn = next(t for t in texts if t.text == track(card["name"], style.label_tracking))
        assert (card["at"], card["to"]) == (drawn.start, drawn.end)
    assert (props["trueCard"]["at"], props["trueCard"]["to"]) == true_card_spans(plan)[0]
    assert props["trueCard"]["brand"] == "TODAY IN HISTORY"
    assert props["title"] == {"series": "LINCOLN: THE CONSPIRACY", "episode": "EPISODE 1", "name": "The Last Speech",
                              "place": "WASHINGTON · APRIL 11, 1865", "at": 0.3, "to": 4.7}
    corner = next(t for t in texts if t.text == track("Today In History", 1) and t.y < 400)
    assert (props["bug"]["at"], props["bug"]["to"]) == (corner.start, corner.end)
    assert props["durationInFrames"] == round(plan.runtime_s * plan.fps)


def test_true_card_lines_keep_short_sentences_together():
    assert _card_lines("BY APRIL 14, HIS PLAN HAD THREE TARGETS. ONE NIGHT. ONE HOUR.") == [
        "BY APRIL 14, HIS PLAN", "HAD THREE TARGETS.", "ONE NIGHT. ONE HOUR."]


def _tag_texts(texts, plan):
    """The drawn texts that are (a wrapped line of) a tag."""
    tags = [tag.upper() for tag in _tagged(plan)]
    return [t for t in texts if any(t.text.replace("\u200a", "").upper() in tag for tag in tags)]


def test_tags_are_drawn_by_default_in_both_engines(plan, style):
    assert _tagged(plan)
    assert len(_tag_texts(layout(plan, style), plan)) >= len(_tagged(plan))
    assert len(overlay_props(plan, style, [], TITLE, 5.0)["tags"]) == len(_tagged(plan))


def test_no_tag_is_drawn_in_either_engine_when_show_tags_is_false(plan, tmp_path):
    style = _brand().model_copy(update={"show_tags": False})
    assert _tag_texts(layout(plan, style), plan) == []
    filters(plan, style, tmp_path)
    written = [f.read_text(encoding="utf-8").replace("\u200a", "").upper() for f in tmp_path.glob("text_*.txt")]
    assert written and not any(text in tag.upper() for text in written for tag in _tagged(plan))
    assert overlay_props(plan, style, [], TITLE, 5.0)["tags"] == []


def test_lincoln_draws_with_remotion_and_shows_no_tags():
    overlays = load_bible("lincoln").overlays
    assert (overlays.overlay_engine, overlays.show_tags) == ("remotion", False)


def test_a_series_that_sets_no_engine_keeps_drawtext_and_its_tags():
    style = _style()
    assert (style.overlay_engine, style.show_tags) == ("ffmpeg", True)


def test_remotion_only_settings_do_not_change_the_drawtext_filters(plan, style, tmp_path):
    moved = style.model_copy(update={"panel_caption_size": 90, "card_left": 10, "card_top": 900,
                                     "caption_top": 950, "card_top_close": 1000, "caption_top_close": 1100})
    assert filters(plan, moved, tmp_path / "a") == [f.replace("/b/", "/a/") for f in filters(plan, style, tmp_path / "b")]


def test_caption_word_times_reach_the_props_and_a_page_without_them_has_none(plan, style):
    timed = Caption(text="Go on.", start=1.0, end=2.0, words=[(0.0, 0.3), (0.35, 0.8)])
    plain = Caption(text="I'm listening.", start=2.0, end=3.0)
    captions = overlay_props(plan, style, [timed, plain], TITLE, 5.0)["captions"]
    assert captions[0]["words"] == [[0.0, 0.3], [0.35, 0.8]]
    assert captions[1]["words"] is None  # the overlay spreads its words by their letters


def test_word_times_are_never_written_out():
    page = Caption(text="Go on.", start=1.0, end=2.0, words=[(0.0, 0.3), (0.35, 0.8)])
    assert page.model_dump(mode="json") == {"text": "Go on.", "start": 1.0, "end": 2.0}


def test_pages_know_each_words_time_from_the_page_start():
    timings = [{"text": w, "start": s, "end": e, "type": "word"} for w, s, e in
               [("Then", 0.5, 0.7), ("you", 0.8, 0.9), ("won't", 1.0, 1.2), ("do", 1.3, 1.4), ("it?", 1.5, 1.8)]]
    line = Narration(beat="b", text="Then you won't do it?", shots=["1.1"], audio="a.mp3", duration=2.0, words=timings)
    first, second = narration_pages(line, 10.0)
    assert (first.text, first.start) == ("Then you won't do", 10.5)
    assert [pytest.approx(w) for w in first.words] == [(0.0, 0.2), (0.3, 0.4), (0.5, 0.7), (0.8, 0.9)]
    assert [pytest.approx(w) for w in second.words] == [(0.0, 0.3)]


@pytest.mark.parametrize("size", ["CU", "ECU"])
def test_close_ups_put_the_card_and_caption_below_the_chin(style, size):
    card, caption = face_safe_tops(size, style)
    assert card > 1320 and caption > card + 150  # under the chin, and the card's panel clears the caption
    assert caption + 110 <= SAFE_BOTTOM


@pytest.mark.parametrize("size", ["MCU", "MEDIUM", "TWO", "WIDE", "INSERT", "POV"])
def test_wider_shots_keep_the_prototype_places(style, size):
    assert face_safe_tops(size, style) == (1236, 1415)


def test_a_name_card_and_caption_on_a_close_up_sit_lower(plan, style):
    shot = next(s for s in plan.shots if any(o.kind == "name_card" for o in s.overlays))
    close = plan.model_copy(update={"shots": [s.model_copy(update={"size": "CU"}) if s is shot else s
                                              for s in plan.shots]})
    page = Caption(text="Go on.", start=shot.start_s + 0.1, end=shot.start_s + 1.0)
    wide = overlay_props(plan.model_copy(update={"shots": [s.model_copy(update={"size": "WIDE"}) if s is shot else s
                                                           for s in plan.shots]}), style, [page], TITLE, 5.0)
    tight = overlay_props(close, style, [page], TITLE, 5.0)
    assert (wide["cards"][0]["top"], wide["captions"][0]["top"]) == (style.card_top, style.caption_top)
    assert (tight["cards"][0]["top"], tight["captions"][0]["top"]) == (style.card_top_close, style.caption_top_close)
