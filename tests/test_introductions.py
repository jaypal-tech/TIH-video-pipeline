from pathlib import Path

import pytest
import yaml

from tih.bible import FaceFrame, Faces, NotLocked, file_sha256, load_bible
from tih.briefs import SceneReference, scene_references
from tih.introductions import (
    FrozenRef, IntroducedTake, Introductions, frozen_references, introductions_path, load_introductions, plan_introductions,
    save_introductions,
)
from tih.paths import RunPaths
from tih.scenes import scene_takes
from tih.shots import load_plan, resolve_plan
from tih.stages import record  # noqa: F401  registers the record stage
from tih.stages.registry import RunContext, run_stage
from tih.story.models import Episode

ROOT = Path(__file__).parents[1]
FILM_PLAN = ROOT / "tests" / "fixtures" / "film_plan.yaml"
# the film plan's casts: 1.1 booth, powell; 2.1 lincoln, tad; 3.1 booth, powell; 4.1 lincoln; 5.1 booth


@pytest.fixture(autouse=True)
def in_repo(monkeypatch):
    monkeypatch.chdir(ROOT)


def bible_without_lincoln_intro():  # Lincoln has a locked face in the real bible; these tests are about Booth and Powell
    bible = load_bible("lincoln")
    bible.characters["lincoln"].face_reference = False
    return bible


@pytest.fixture
def takes(tmp_path):
    ctx = RunContext(paths=RunPaths("lincoln", 1, root=tmp_path))
    run_stage(ctx, "record")
    episode = Episode.model_validate(yaml.safe_load((ctx.paths.scope_dir / "record" / "script.yaml").read_text(encoding="utf-8")))
    return scene_takes(resolve_plan(load_plan(FILM_PLAN), episode, bible_without_lincoln_intro()), "seedance")


@pytest.fixture
def bible():
    return bible_without_lincoln_intro()


def faces_for(tmp_path, *character_ids):
    faces = {}
    for cid in character_ids:
        image = tmp_path / f"{cid}.png"
        image.write_bytes(cid.encode())
        faces[cid] = FaceFrame(image=str(image), sha256=file_sha256(image))
    return Faces(characters=faces)


def test_a_new_character_is_introduced_in_the_first_take_they_appear(takes, bible, tmp_path):
    assert plan_introductions(takes, bible, faces_for(tmp_path, "powell")) == {"1.1": ["booth"]}


def test_two_new_characters_in_one_take_share_it(takes, bible):
    assert plan_introductions(takes, bible, Faces()) == {"1.1": ["booth", "powell"]}


def test_a_character_in_later_takes_is_still_introduced_only_once(takes, bible):
    plan = plan_introductions(takes, bible, Faces())
    assert [cid for chars in plan.values() for cid in chars].count("booth") == 1
    assert "3.1" not in plan and "5.1" not in plan


def test_a_locked_character_is_not_introduced(takes, bible, tmp_path):
    assert plan_introductions(takes, bible, faces_for(tmp_path, "booth", "powell")) == {}


def test_a_character_who_opted_out_is_not_introduced(takes, bible, tmp_path):
    bible.characters["powell"].face_reference = False
    assert plan_introductions(takes, bible, faces_for(tmp_path, "booth")) == {}
    assert plan_introductions(takes, bible, Faces()) == {"1.1": ["booth"]}


def test_a_character_who_never_shows_a_face_is_not_introduced(takes, bible, tmp_path):
    assert bible.characters["grant"].face_reference
    assert plan_introductions(takes, bible, faces_for(tmp_path, "booth", "powell")) == {}


def test_nothing_to_introduce_gives_an_empty_plan(takes, bible, tmp_path):
    assert plan_introductions([], bible, Faces()) == {}
    assert plan_introductions(takes, bible, faces_for(tmp_path, "booth", "powell", "grant")) == {}


def frozen_for(tmp_path, take_id, *character_ids):
    faces = faces_for(tmp_path, *character_ids)
    refs = [FrozenRef(character=cid, image=faces.characters[cid].image, sha256=faces.characters[cid].sha256) for cid in character_ids]
    return Introductions(characters={"powell": take_id}, takes={take_id: IntroducedTake(refs=refs, clip="clip.mp4")})


def test_frozen_references_are_returned_for_the_source_take(takes, tmp_path):
    source = next(t for t in takes if t.id == "1.1")
    frozen = frozen_references(frozen_for(tmp_path, "1.1", "booth"))
    later = faces_for(tmp_path, "booth", "powell")  # powell is locked after the take was taken
    assert [ref.key for ref in scene_references(source, later, frozen)] == ["booth"]
    assert scene_references(source, later, frozen) == [SceneReference("booth", str(tmp_path / "booth.png"))]


def test_a_source_take_frozen_with_no_references_stays_words_only(takes, tmp_path):
    source = next(t for t in takes if t.id == "1.1")
    frozen = frozen_references(frozen_for(tmp_path, "1.1"))
    assert scene_references(source, faces_for(tmp_path, "booth", "powell"), frozen) == []


def test_other_takes_use_the_locked_faces_as_before(takes, tmp_path):
    other = next(t for t in takes if t.id == "3.1")
    faces = faces_for(tmp_path, "booth", "powell")
    frozen = frozen_references(frozen_for(tmp_path, "1.1"))
    assert scene_references(other, faces, frozen) == scene_references(other, faces)
    assert [ref.key for ref in scene_references(other, faces, frozen)] == ["booth", "powell"]


def test_without_frozen_the_behaviour_is_unchanged(takes, tmp_path):
    faces = faces_for(tmp_path, "booth")
    for take in takes:
        assert scene_references(take, faces, None) == scene_references(take, faces, {}) == scene_references(take, faces)


def test_a_frozen_picture_that_changed_stops_the_run(tmp_path):
    data = frozen_for(tmp_path, "1.1", "booth")
    (tmp_path / "booth.png").write_bytes(b"another frame")
    with pytest.raises(NotLocked, match="booth"):
        frozen_references(data)


def test_introductions_round_trip_through_yaml(tmp_path):
    ctx = RunContext(paths=RunPaths("lincoln", 1, root=tmp_path))
    data = frozen_for(tmp_path, "1.1", "booth")
    path = save_introductions(ctx, data)
    assert path == introductions_path(ctx) and path.exists()
    assert load_introductions(ctx) == data


def test_loading_a_missing_file_gives_none_and_creates_nothing(tmp_path):
    ctx = RunContext(paths=RunPaths("lincoln", 1, root=tmp_path))
    assert load_introductions(ctx) is None
    assert list(tmp_path.iterdir()) == []
