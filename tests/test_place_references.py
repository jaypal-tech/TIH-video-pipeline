import pytest

from tih.bible import Place, place_image


@pytest.fixture
def series(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "series" / "demo" / "assets").mkdir(parents=True)
    return "demo"


def test_a_place_has_no_picture_by_default():
    assert Place(name="Road", look="mud").reference_image is None


def test_a_place_picture_is_found_in_the_series_folder(series, tmp_path):
    (tmp_path / "series" / "demo" / "assets" / "L7.png").write_bytes(b"road")
    place = Place(name="Road", look="mud", reference_image="assets/L7.png")
    assert place_image(series, place) == tmp_path.joinpath("series", "demo", "assets", "L7.png").relative_to(tmp_path)


def test_a_place_without_a_picture_gives_none(series):
    assert place_image(series, Place(name="Road", look="mud")) is None


def test_a_picture_file_that_is_missing_is_ignored(series):
    assert place_image(series, Place(name="Road", look="mud", reference_image="assets/L7.png")) is None
