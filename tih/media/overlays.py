"""Every word the viewer reads, drawn over clean frames with ffmpeg drawtext.

Nothing readable is ever generated inside a picture. Captions come from the
locked script line of each shot; name cards, supers and the TRUE card come
from the shot plan, whose text the shotplan stage has already matched to the
script. All text sits inside the central 900x1400 safe area.
"""

import math
import textwrap
from dataclasses import dataclass
from pathlib import Path

from tih.bible import OverlayStyle
from tih.media.ffmpeg import HEIGHT, WIDTH, escape_path
from tih.scenes import Caption
from tih.shots import ResolvedPlan
from tih.story.models import Delivery, Evidence

SAFE_LEFT = (WIDTH - 900) // 2
SAFE_TOP = (HEIGHT - 1400) // 2
SAFE_BOTTOM = SAFE_TOP + 1400
NAME_CARD_SECONDS = 2.0
CLOSE_UP_SIZES = ("CU", "ECU")  # a face fills the frame down to y 1200-1320, where a card usually sits


@dataclass(frozen=True)
class Text:
    """One line of on-screen text, in one place, for one stretch of time."""

    text: str
    start: float
    end: float
    x: str
    y: int
    size: int
    font: str
    box: bool = False
    color: str = "white"


def track(text: str, spaces: int) -> str:
    """Uppercase, with hair spaces between letters: drawtext has no letter spacing."""
    upper = text.upper()
    if not spaces:
        return upper
    return " ".join(("\u200a" * spaces).join(word) for word in upper.split(" "))


def _wrap(text: str, width: int) -> list[str]:
    return textwrap.wrap(text, width=width, break_long_words=False) or [text]


def _lines_centered(
    text: str, start: float, end: float, y_last: int, size: int, font: str, width: int,
    box: bool = False, color: str = "white",
) -> list[Text]:
    lines = _wrap(text, width)
    step = int(size * 1.25)
    top = y_last - step * (len(lines) - 1)
    return [
        Text(line, start, end, "(w-text_w)/2", top + i * step, size, font, box, color)
        for i, line in enumerate(lines)
    ]


def layout(plan: ResolvedPlan, style: OverlayStyle, captions: list[Caption] | None = None) -> list[Text]:
    """Place every caption, tag, card and super for the episode. Given caption
    pages, they are drawn instead of each shot's whole line."""
    texts: list[Text] = []
    label_font = style.label_font or style.font_bold
    tracking = style.label_tracking

    def label(text: str) -> str:
        return track(text, tracking) if style.label_font else text

    for shot in plan.shots:
        start, end = shot.start_s, shot.start_s + shot.duration
        if shot.line:
            if captions is None:
                font = style.font_italic if shot.delivery == Delivery.inner else style.font
                texts += _lines_centered(shot.line, start, end, style.caption_y, style.caption_size, font, 30,
                                         color=style.text_color)
            if shot.evidence_label and style.show_tags:
                texts.append(
                    Text(label(shot.evidence_label), start, end, "(w-text_w)/2",
                         style.caption_y + int(style.caption_size * 1.2), style.tag_size, label_font,
                         color=style.accent_color)
                )
        for overlay in shot.overlays:
            at = start + overlay.at
            until = at + (overlay.duration or NAME_CARD_SECONDS)
            if overlay.kind == "corner_bug":
                texts.append(Text(label(overlay.text), at, until, str(SAFE_LEFT + 20), SAFE_TOP + 20,
                                  style.tag_size, label_font, color=style.accent_color))
            elif overlay.kind == "time_super":
                y = SAFE_TOP + 80
                if style.time_kicker:
                    texts.append(Text(label(style.time_kicker), at, until, "(w-text_w)/2", y,
                                      style.tag_size - 6, label_font, color=style.accent_color))
                    y += int(style.tag_size * 1.5)
                texts.append(Text(overlay.text, at, until, "(w-text_w)/2", y,
                                  style.tag_size, style.font, color=style.text_color))
            elif overlay.kind == "name_card":
                name, _, rest = overlay.text.partition(" · ")
                texts.append(Text(label(name), at, until, str(SAFE_LEFT + 20), 1140,
                                  style.name_card_size, label_font, color=style.accent_color))
                if rest:
                    texts.append(Text(rest, at, until, str(SAFE_LEFT + 20),
                                      1140 + int(style.name_card_size * 1.3),
                                      style.tag_size, style.font, color=style.text_color))
            elif overlay.kind == "super" and style.show_tags:
                texts += _lines_centered(overlay.text, at, until, 1120, style.name_card_size + 10,
                                         style.font_bold, 28, box=True, color=style.text_color)
            elif overlay.kind == "true_card":
                texts += _lines_centered(overlay.text, at, until, 960, style.card_size,
                                         style.font_bold, 22, color=style.text_color)
                if style.brand_name:
                    texts.append(Text(label(style.brand_name), at, until, "(w-text_w)/2", 1050,
                                      style.tag_size, label_font, color=style.accent_color))
                if style.brand_tagline:
                    texts.append(Text(style.brand_tagline, at, until, "(w-text_w)/2", 1100,
                                      style.tag_size, style.font_italic, color=style.text_color))
    for page in captions or []:
        texts += _lines_centered(page.text, page.start, page.end, style.caption_y, style.caption_size,
                                 style.font, 30, color=style.text_color)
    texts += _brand_corner(texts, plan, style, label_font)
    return texts


def opening_title(lines: list[str], seconds: float, style: OverlayStyle) -> list[Text]:
    """The title block of the opening shot: centred as one block around the middle of the frame."""
    label_font = style.label_font or style.font_bold
    tracked = style.label_font is not None
    looks = [(lines[0], label_font, style.tag_size, style.accent_color, 24, tracked)]
    for i, line in enumerate(lines[1:], start=1):
        if i == 2:
            looks.append((line, style.font_bold, style.card_size, style.text_color, 16, False))
        else:
            looks.append((line, style.font, style.name_card_size, style.text_color, 28, False))
    rows = [
        (track(part, style.label_tracking) if tracked_line else part, font, size, color)
        for line, font, size, color, width, tracked_line in looks
        for part in _wrap(line, width)
    ]
    y = (HEIGHT - sum(int(size * 1.6) for _, _, size, _ in rows)) // 2
    texts = []
    for text, font, size, color in rows:
        texts.append(Text(text, 0.3, seconds - 0.3, "(w-text_w)/2", y, size, font, color=color))
        y += int(size * 1.6)
    return texts


def _brand_corner(texts: list[Text], plan: ResolvedPlan, style: OverlayStyle, label_font: str) -> list[Text]:
    """The brand name, small in the top-right corner, after the series bug and until the closing card."""
    if not style.brand_name:
        return []
    bugs = [
        shot.start_s + o.at + (o.duration or NAME_CARD_SECONDS)
        for shot in plan.shots for o in shot.overlays if o.kind == "corner_bug"
    ]
    cards = true_card_spans(plan)
    start = max(bugs, default=0.0)
    end = min((a for a, _ in cards), default=plan.runtime_s)
    if end <= start:
        return []
    name = track(style.brand_name, style.label_tracking) if style.label_font else style.brand_name
    return [Text(name, start, end, f"w-text_w-{SAFE_LEFT + 20}", SAFE_TOP + 20,
                 style.tag_size - 2, label_font, color=style.accent_color)]


def _color(value: str) -> str:
    """ffmpeg colours: '#D3A445' becomes 0xD3A445; names like 'white' pass through."""
    return f"0x{value[1:]}" if value.startswith("#") else value


def true_card_spans(plan: ResolvedPlan) -> list[tuple[float, float]]:
    spans = []
    for shot in plan.shots:
        for overlay in shot.overlays:
            if overlay.kind == "true_card":
                at = shot.start_s + overlay.at
                spans.append((at, at + (overlay.duration or NAME_CARD_SECONDS)))
    return spans


def filters(plan: ResolvedPlan, style: OverlayStyle, workdir: Path,
            captions: list[Caption] | None = None) -> list[str]:
    """drawbox/drawtext filters for the whole episode. Text goes via files, so
    quotes, colons and the ellipsis never need escaping."""
    card = _color(style.card_color)
    chain = [
        f"drawbox=x=0:y=700:w=iw:h=480:color={card}@0.92:t=fill:enable='between(t,{a:.3f},{b:.3f})'"
        for a, b in true_card_spans(plan)
    ]
    return chain + drawtext_filters(layout(plan, style, captions), style, workdir)


def drawtext_filters(texts: list[Text], style: OverlayStyle, workdir: Path) -> list[str]:
    """One drawtext filter per text, its words in a file in `workdir`."""
    workdir.mkdir(parents=True, exist_ok=True)
    card = _color(style.card_color)
    chain = []
    for number, item in enumerate(texts):
        text_file = workdir / f"text_{number:03d}.txt"
        text_file.write_text(item.text, encoding="utf-8")
        box = f":box=1:boxcolor={card}@0.55:boxborderw=14" if item.box else ""
        border = 1 if item.font == style.label_font else 2  # small labels muddy under a thick outline
        chain.append(
            f"drawtext=fontfile='{escape_path(Path(item.font))}':textfile='{escape_path(text_file)}'"
            f":fontsize={item.size}:fontcolor={_color(item.color)}:borderw={border}:bordercolor=black@0.6"
            f":shadowx=0:shadowy=3:shadowcolor=black@0.55"
            f":x={item.x}:y={item.y}{box}"
            f":enable='between(t,{item.start:.3f},{item.end:.3f})'"
        )
    return chain


def face_safe_tops(size: str, style: OverlayStyle) -> tuple[int, int]:
    """The name card's and the caption's tops over a shot of this size: below the chin on a close-up."""
    if size in CLOSE_UP_SIZES:
        return style.card_top_close, style.caption_top_close
    return style.card_top, style.caption_top


def _card_lines(text: str, width: int = 22) -> list[str]:
    """The TRUE card's lines: whole sentences share a line when they fit, a long one wraps."""
    lines: list[str] = []
    sentences = [part for part in text.replace(". ", ".\n").replace("? ", "?\n").split("\n") if part]
    for sentence in sentences:
        if lines and len(lines[-1]) + 1 + len(sentence) <= width and lines[-1].endswith((".", "?")):
            lines[-1] += f" {sentence}"
        else:
            lines += _wrap(sentence, width)
    return lines


def overlay_props(
    plan: ResolvedPlan, style: OverlayStyle, captions: list[Caption], title: list[str], opening_seconds: float,
) -> dict:
    """What the Remotion overlay (tih/graphics) draws, and when: the same plan and pages `layout` draws.

    `plan` is the timeline the cards are drawn on, its lined shots timed to their words; a caption page
    sits where the shot it starts in puts it.
    """
    def size_at(at: float) -> str:
        on = [shot for shot in plan.shots if shot.start_s <= at + 1e-6]
        return on[-1].size if on else "WIDE"  # before the first shot: the opening, always wide

    props: dict = {
        "fps": plan.fps, "width": WIDTH, "height": HEIGHT,
        "durationInFrames": math.ceil(round(plan.runtime_s * plan.fps, 6)),
        "fonts": {"serif": Path(style.font_bold).name, "italic": Path(style.font_italic).name,
                  "label": Path(style.label_font or style.font_bold).name},
        "colors": {"text": style.text_color, "accent": style.accent_color, "panel": style.card_color},
        "captionSize": style.panel_caption_size, "cardLeft": style.card_left,
        "captions": [], "cards": [], "tags": [], "timeSupers": [], "title": None, "trueCard": None, "bug": None,
    }
    for page in captions:
        props["captions"].append({
            "text": page.text, "start": round(page.start, 3), "end": round(page.end, 3),
            "top": face_safe_tops(size_at(page.start), style)[1],
            "words": None if page.words is None else [[round(a, 3), round(b, 3)] for a, b in page.words],
        })
    for shot in plan.shots:
        start, end = shot.start_s, shot.start_s + shot.duration
        if shot.line and shot.evidence_label and style.show_tags:
            kind = "real" if shot.evidence == Evidence.real_words else "reported"
            props["tags"].append({"text": shot.evidence_label.upper(), "at": start, "to": end, "kind": kind})
        for overlay in shot.overlays:
            at = start + overlay.at
            until = at + (overlay.duration or NAME_CARD_SECONDS)
            if overlay.kind == "time_super":
                props["timeSupers"].append({"kicker": style.time_kicker.upper(), "text": overlay.text.upper(),
                                            "at": at, "to": until})
            elif overlay.kind == "name_card":
                name, _, role = overlay.text.partition(" · ")
                props["cards"].append({"name": name.upper(), "role": role, "at": at, "to": until,
                                       "top": face_safe_tops(shot.size, style)[0]})
            elif overlay.kind == "super" and style.show_tags:
                props["tags"].append({"text": overlay.text.upper(), "at": at, "to": until, "kind": "reported"})
            elif overlay.kind == "true_card" and props["trueCard"] is None:
                props["trueCard"] = {"lines": _card_lines(overlay.text), "brand": style.brand_name.upper(),
                                     "tagline": style.brand_tagline, "at": at, "to": until}
    if title:
        props["title"] = {"series": title[0].upper(), "episode": title[1] if len(title) > 1 else "",
                          "name": title[2] if len(title) > 2 else "", "place": title[3] if len(title) > 3 else "",
                          "at": 0.3, "to": opening_seconds - 0.3}
    corner = _brand_corner([], plan, style, style.label_font or style.font_bold)
    if corner:
        props["bug"] = {"text": style.brand_name.upper(), "at": corner[0].start, "to": corner[0].end}
    return props
