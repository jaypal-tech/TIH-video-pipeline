import json

import pytest
from typer.testing import CliRunner

from tih.cli import app
from tih.bible import faces_path, locks_path
from tih.gates import ArtifactChanged, GateNotApproved, approve, gate_artifacts, require_approved
from tih.paths import RunPaths
from tih.shots import plan_path

STORY_FILES = ("season_plan.yaml", "season_ledger.yaml", "bible.yaml")


@pytest.fixture
def paths(tmp_path):
    paths = RunPaths("demo", None, root=tmp_path)
    for name in STORY_FILES:
        (paths.stage_dir("story_room") / name).write_text(f"{name}: v1\n")
    return paths


def test_unapproved_gate_blocks(paths):
    with pytest.raises(GateNotApproved, match="tih approve season story"):
        require_approved(paths, "story")


def test_approved_gate_passes(paths):
    approve(paths, "story")
    require_approved(paths, "story")


def test_approval_records_a_hash_for_every_story_file(paths):
    record = approve(paths, "story")
    saved = json.loads(record.read_text())
    assert sorted(saved["artifacts"]) == sorted(f"story_room/{name}" for name in STORY_FILES)
    assert all(len(digest) == 64 for digest in saved["artifacts"].values())


def test_editing_season_ledger_requires_new_story_lock(paths):
    approve(paths, "story")
    (paths.stage_dir("story_room") / "season_ledger.yaml").write_text("changed\n")
    with pytest.raises(ArtifactChanged, match="season_ledger.yaml"):
        require_approved(paths, "story")
    approve(paths, "story")
    require_approved(paths, "story")


def test_approval_needs_every_file_to_exist(paths):
    (paths.stage_dir("story_room") / "bible.yaml").unlink()
    with pytest.raises(FileNotFoundError, match="bible.yaml"):
        approve(paths, "story")


def test_unknown_gate_is_rejected(paths):
    with pytest.raises(KeyError, match="story"):
        approve(paths, "nonsense")


def test_cli_approves_the_story_gate(paths, tmp_path):
    result = CliRunner().invoke(
        app, ["approve", "season", "story", "--series", "demo", "--root", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    assert "story: approved" in result.output
    require_approved(paths, "story")


def test_look_gate_covers_faces_yaml_only_when_it_exists(paths, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "series" / "demo").mkdir(parents=True)
    assert faces_path("demo") not in gate_artifacts(paths, "look")
    faces_path("demo").write_text("characters: {}\n")
    assert faces_path("demo") in gate_artifacts(paths, "look")


def test_deleting_an_approved_faces_file_stops_the_look_gate(paths, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "series" / "demo").mkdir(parents=True)
    plan_path(paths).parent.mkdir(parents=True, exist_ok=True)
    for file in (tmp_path / "series" / "demo" / "bible.yaml", locks_path("demo"), plan_path(paths), faces_path("demo")):
        file.write_text("v1\n")
    approve(paths, "look")
    faces_path("demo").unlink()
    with pytest.raises(ArtifactChanged, match="faces.yaml"):
        require_approved(paths, "look")


def _look_files(paths, tmp_path, bible):
    series = tmp_path / "series" / "demo"
    (series / "assets").mkdir(parents=True)
    plan_path(paths).parent.mkdir(parents=True, exist_ok=True)
    (series / "bible.yaml").write_text(bible)
    for file in (locks_path("demo"), plan_path(paths)):
        file.write_text("v1\n")
    return series


PLACE_BIBLE = "places:\n  L7:\n    name: Road\n    look: mud\n    reference_image: assets/L7.png\n"


def test_look_gate_covers_a_places_picture_when_the_file_exists(paths, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    series = _look_files(paths, tmp_path, PLACE_BIBLE)
    picture = series.relative_to(tmp_path) / "assets" / "L7.png"
    assert picture not in gate_artifacts(paths, "look")
    (series / "assets" / "L7.png").write_bytes(b"v1")
    assert picture in gate_artifacts(paths, "look")


def test_changing_a_places_picture_stops_the_look_gate(paths, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    series = _look_files(paths, tmp_path, PLACE_BIBLE)
    (series / "assets" / "L7.png").write_bytes(b"v1")
    approve(paths, "look")
    require_approved(paths, "look")
    (series / "assets" / "L7.png").write_bytes(b"v2")
    with pytest.raises(ArtifactChanged, match="L7.png"):
        require_approved(paths, "look")


def test_adding_a_places_picture_after_approval_stops_the_look_gate(paths, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    series = _look_files(paths, tmp_path, PLACE_BIBLE)
    approve(paths, "look")
    (series / "assets" / "L7.png").write_bytes(b"v1")
    with pytest.raises(ArtifactChanged, match="L7.png"):
        require_approved(paths, "look")
