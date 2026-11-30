import json
import subprocess
from types import SimpleNamespace

import pytest
import yaml
from test_narration import _staged
from test_production import _plan_with, episode_one  # noqa: F401  episode_one is a fixture

from tih.bible import OverlayStyle, load_bible
from tih.cli import FLOW_STAGES
from tih.media import ffmpeg, remotion
from tih.media.overlays import overlay_props
from tih.scenes import caption_pages, scene_takes
from tih.shots import resolve_plan
from tih.stages.registry import run_stage
from tih.stages.cut import overlay_chain, uses_remotion, with_word_times


def _style(**extra):
    return OverlayStyle(font="r.ttf", font_bold="b.ttf", font_italic="i.ttf", **extra)


def test_the_setting_ffmpeg_never_uses_remotion(monkeypatch):
    monkeypatch.setattr(remotion, "available", lambda: True)
    assert not uses_remotion(_style())
    assert not uses_remotion(_style(overlay_engine="ffmpeg"))


def test_remotion_is_used_when_asked_for_and_installed(monkeypatch):
    monkeypatch.setattr(remotion, "available", lambda: True)
    assert uses_remotion(_style(overlay_engine="remotion"))


def test_without_node_or_its_packages_the_text_falls_back_to_drawtext(monkeypatch, capsys):
    monkeypatch.setattr(remotion, "available", lambda: False)
    assert not uses_remotion(_style(overlay_engine="remotion"))
    assert "drawing the text with ffmpeg" in capsys.readouterr().err


def test_remotion_is_unavailable_without_node(monkeypatch):
    monkeypatch.undo()  # the real check, not the suite's stand-in
    monkeypatch.setattr(remotion.shutil, "which", lambda name: None)
    assert not remotion.available()


@pytest.fixture
def plan(episode_one):
    return resolve_plan(_plan_with(lambda p: None), episode_one, load_bible("lincoln"))


def test_overlay_goes_over_the_graded_picture_before_the_flash(plan):
    bible = load_bible("lincoln")
    chain = overlay_chain(bible, plan)
    graded, rest = chain.split(";")
    assert graded.startswith("[0:v]eq=") and graded.endswith("[graded]")
    assert rest.startswith("[graded][2:v]overlay=0:0:eof_action=pass,") and rest.endswith("format=yuv420p[v]")
    if any(shot.flash_at is not None for shot in plan.shots):
        assert rest.index("overlay") < rest.index("fade=t=out") < rest.index("format=")


def _timings(line):
    return [{"text": word, "start": 0.5 + i * 0.4, "end": 0.8 + i * 0.4, "type": "word"}
            for i, word in enumerate(line.split())]


def test_pages_get_their_words_times_from_the_chosen_clip(plan, tmp_path):
    take = next(t for t in scene_takes(plan, "seedance") if t.line)
    timed = caption_pages(take, _timings(take.line))
    stored = [page.model_copy(update={"words": None}) for page in timed]  # as timing.yaml gives them back
    clip = tmp_path / "clip.mp4"
    (tmp_path / "clip.words.json").write_text(json.dumps(_timings(take.line)), encoding="utf-8")
    pages = with_word_times(stored, [take], {take.id: SimpleNamespace(chosen=str(clip))})
    assert [page.words for page in pages] == [page.words for page in timed]
    assert all(page.words for page in pages)


def test_a_page_whose_clip_has_no_word_file_keeps_no_times(plan, tmp_path):
    take = next(t for t in scene_takes(plan, "seedance") if t.line)
    stored = [page.model_copy(update={"words": None}) for page in caption_pages(take, _timings(take.line))]
    pages = with_word_times(stored, [take], {take.id: SimpleNamespace(chosen=str(tmp_path / "gone.mp4"))})
    assert all(page.words is None for page in pages)


@pytest.mark.slow
def test_the_overlay_renders_with_alpha_and_lays_over_a_picture(plan, tmp_path, monkeypatch):
    monkeypatch.undo()  # the real check, not the suite's stand-in
    if not remotion.available():
        pytest.skip("Remotion is not installed (npm ci in tih/graphics)")
    style = load_bible("lincoln").overlays
    short = plan.model_copy(update={"runtime_s": 1.0, "shots": plan.shots[:1]})
    props = overlay_props(short, style, [], ["Lincoln: The Conspiracy", "EPISODE 1", "The Last Speech"], 1.0)
    overlay = remotion.render_overlay(props, tmp_path / "props.json", tmp_path / "overlay.mov",
                                      (remotion.GRAPHICS_DIR.parents[1] / style.font_bold).parent)
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=pix_fmt",
                            "-of", "csv=p=0", str(overlay)], capture_output=True, text=True, check=True)
    assert probe.stdout.strip().startswith("yuva")
    final = tmp_path / "final.mp4"
    (tmp_path / "chain.txt").write_text(overlay_chain(load_bible("lincoln"), short), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=1080x1920:r=24:d=1",
                    "-f", "lavfi", "-i", "anullsrc", "-i", str(overlay), "-/filter_complex", str(tmp_path / "chain.txt"),
                    "-map", "[v]", "-t", "1", str(final)], check=True)
    assert final.stat().st_size > 0


@pytest.mark.slow
def test_a_rehearsal_cut_with_remotion_lays_the_overlay_and_hashes_it(tmp_path, monkeypatch):
    monkeypatch.undo()
    if not remotion.available():
        pytest.skip("Remotion is not installed (npm ci in tih/graphics)")
    ctx = _staged(tmp_path, monkeypatch)
    for stage in FLOW_STAGES["seedance"][2:]:
        run_stage(ctx, stage, force=True)
    cut_dir = ctx.paths.scope_dir / "cut_seedance"
    assert ffmpeg.validate_master(cut_dir / "final.mp4") == []
    hashed = json.loads((cut_dir / "DONE.json").read_text(encoding="utf-8"))["outputs"]
    assert {"work/overlay_props.json", "work/overlay.mov"} <= set(hashed)
    assert not (cut_dir / "work" / "text").exists()  # no drawtext files: the overlay drew the text
    pages = yaml.safe_load((cut_dir / "captions.yaml").read_text(encoding="utf-8"))
    assert pages and all(set(page) == {"text", "start", "end"} for page in pages)
