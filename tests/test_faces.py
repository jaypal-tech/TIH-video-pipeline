import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tih.bible import FaceFrame, Faces, NotLocked, face_file, file_sha256, load_faces, save_faces
from tih.cli import app
from tih.media import ffmpeg

ROOT = Path(__file__).parents[1]


@pytest.fixture
def series(tmp_path, monkeypatch):
    (tmp_path / "series" / "demo").mkdir(parents=True)
    shutil.copyfile(ROOT / "series" / "lincoln" / "bible.yaml", tmp_path / "series" / "demo" / "bible.yaml")
    monkeypatch.chdir(tmp_path)
    return "demo"


@pytest.fixture
def clip(tmp_path):
    path = tmp_path / "clip.mp4"
    ffmpeg.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=24", str(path)])
    return path


def lock(*args):
    return CliRunner().invoke(app, ["lock", "face-reference", *args, "--series", "demo"])


@pytest.fixture
def locked(tmp_path):
    image = tmp_path / "booth.png"
    image.write_bytes(b"face")
    return Faces(characters={"booth": FaceFrame(image=str(image), sha256=file_sha256(image))}), image


def test_load_faces_reads_faces_yaml(series, locked):
    save_faces(series, locked[0])
    assert load_faces(series) == locked[0]


def test_no_faces_file_means_no_faces(series):
    assert load_faces(series) == Faces()


def test_face_file_returns_the_locked_path(locked):
    faces, image = locked
    assert face_file(faces, "booth") == image
    assert face_file(faces, "powell") is None


def test_missing_face_file_raises_not_locked(locked):
    faces, image = locked
    image.unlink()
    with pytest.raises(NotLocked, match="booth"):
        face_file(faces, "booth")


def test_changed_face_file_raises_not_locked(locked):
    faces, image = locked
    image.write_bytes(b"another face")
    with pytest.raises(NotLocked, match="changed"):
        face_file(faces, "booth")


def test_frame_cuts_a_png_at_the_second(clip, tmp_path):
    out = ffmpeg.frame(clip, 1.0, tmp_path / "frame.png")
    stream = ffmpeg.probe(out)["streams"][0]
    assert (stream["width"], stream["height"]) == (320, 240)


def test_frame_crop_changes_the_size(clip, tmp_path):
    out = ffmpeg.frame(clip, 1.0, tmp_path / "frame.png", crop="160:120:0:0")
    stream = ffmpeg.probe(out)["streams"][0]
    assert (stream["width"], stream["height"]) == (160, 120)


def test_lock_face_reference_from_a_clip_records_hash_and_source(series, clip):
    result = lock("booth", "--from-clip", str(clip), "--at", "1", "--crop", "160:120:0:0")
    assert result.exit_code == 0, result.output
    face = load_faces(series).characters["booth"]
    assert Path(face.image) == Path("series/demo/assets/references/faces/booth.png")
    assert face.sha256 == file_sha256(Path(face.image))
    assert (face.source, face.at, face.crop) == (str(clip), 1.0, "160:120:0:0")


def test_lock_face_reference_from_an_image_keeps_its_suffix(series, tmp_path):
    image = tmp_path / "picked.jpg"
    image.write_bytes(b"face")
    assert lock("booth", "--image", str(image)).exit_code == 0
    assert load_faces(series).characters["booth"].image.endswith("booth.jpg")


def test_lock_needs_exactly_one_source(series, clip, tmp_path):
    image = tmp_path / "picked.png"
    image.write_bytes(b"face")
    assert lock("booth").exit_code != 0
    assert lock("booth", "--image", str(image), "--from-clip", str(clip), "--at", "1").exit_code != 0
    assert lock("booth", "--from-clip", str(clip)).exit_code != 0
    assert lock("booth", "--image", str(image), "--crop", "1:1:0:0").exit_code != 0


def test_lock_rejects_an_unknown_character(series, clip):
    assert lock("nobody", "--from-clip", str(clip), "--at", "1").exit_code != 0


def test_frame_past_the_end_of_the_clip_fails_and_keeps_nothing(clip, tmp_path):
    out = tmp_path / "frame.png"
    out.write_bytes(b"old")
    with pytest.raises(ffmpeg.FfmpegError):
        ffmpeg.frame(clip, 9.0, out)
    assert not out.exists()


def test_every_locked_face_in_the_repo_is_there_and_unchanged(monkeypatch):
    monkeypatch.chdir(ROOT)
    for faces_file in ROOT.glob("series/*/faces.yaml"):
        series = faces_file.parent.name
        faces = load_faces(series)
        assert faces.characters
        for character in faces.characters:
            assert face_file(faces, character) is not None
