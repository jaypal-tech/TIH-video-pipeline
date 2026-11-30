from pathlib import Path

from tih.bible import Character, load_bible
from tih.preflight import bible_gaps, look_gaps

ROOT = Path(__file__).parents[1]
HARRY = "young man about 20, clean-shaven, quick face, shirtsleeves, waistcoat, sleeve garters"


def character(look: str, episodes=(1,), scene_look: str | None = None, face_reference: bool = True) -> Character:
    return Character(name="X", name_card="X", episodes=list(episodes), look=look, scene_look=scene_look, face_reference=face_reference)


def test_a_look_without_hair_is_flagged():
    assert look_gaps(character(HARRY)) == ["build", "hair", "headwear"]


def test_clean_shaven_counts_as_stating_face_hair():
    assert "face_hair" not in look_gaps(character(HARRY))


def test_bareheaded_counts_as_stating_headwear():
    assert "headwear" not in look_gaps(character("a man of 40, tall, short grey hair, bareheaded"))


def test_a_complete_look_has_no_gaps():
    assert look_gaps(character("a man of 40, tall, short grey hair, a full beard, a black hat")) == []


def test_the_scene_look_is_judged_when_there_is_one():
    assert look_gaps(character("a man", scene_look="a man of 40, tall, grey hair, a beard, bareheaded")) == []


def test_bible_gaps_lists_only_characters_in_the_episode_and_only_required_traits(monkeypatch):
    monkeypatch.chdir(ROOT)
    people = {
        "a": character(HARRY, (2,), face_reference=False),
        "b": character(HARRY, (3,), face_reference=False),
        "c": character("a man of 40, tall, short grey hair, bareheaded", (2,), face_reference=False),
    }
    bible = load_bible("lincoln").model_copy(update={"characters": people})
    assert bible_gaps(bible, 2) == {"a": ["hair", "headwear"]}


def test_a_face_reference_character_is_not_required_to_describe_age_hair_and_headwear(monkeypatch):
    monkeypatch.chdir(ROOT)
    people = {"a": character("a stout woman in a black dress", (3,)), "b": character("a stout woman in a black dress", (3,), face_reference=False)}
    bible = load_bible("lincoln").model_copy(update={"characters": people})
    assert bible_gaps(bible, 3) == {"b": ["age", "hair", "headwear"]}


def test_chair_does_not_state_hair_and_cape_does_not_state_a_cap():
    gaps = look_gaps(character("a man of 40, tall, seated in a chair, in a black cape"))
    assert "hair" in gaps and "headwear" in gaps


def test_a_curled_lip_is_not_curly_hair():
    assert "hair" in look_gaps(character("a man of 40, tall, with a curled lip, bareheaded"))


def test_a_year_or_a_height_is_not_an_age():
    assert "age" in look_gaps(character("a man in an 1865 frock coat, 5'8\", grey hair, bareheaded"))


def test_period_hats_count_as_headwear():
    for hat in ("a bowler", "a stovepipe hat", "a kepi", "a hood", "a veil"):
        assert "headwear" not in look_gaps(character(f"a man of 40, grey hair, {hat}")), hat


def test_an_age_in_words_counts_as_an_age():
    for age in ("a young man", "an elderly woman", "a woman in her fifties", "a boy"):
        assert "age" not in look_gaps(character(f"{age}, grey hair, bareheaded")), age


def test_clean_shaven_without_the_hyphen_counts_as_face_hair():
    assert "face_hair" not in look_gaps(character("a man of 40, tall, grey hair, clean shaven, bareheaded"))
