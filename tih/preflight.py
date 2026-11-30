"""Checks run before any model call: is every look complete enough that a text-only video model has nothing to invent."""

import re

from tih.bible import Bible, Character

_AGES = (
    r"\d+[- ]year[- ]old",
    r"\baged\b",
    r"\babout \d+",
    r"\bof \d{2}\b",
    r"\b(young|old|elderly|middle-aged|boy|girl|child|teenage|teenager)\b",
    r"\bin (his|her) (early |mid |late )?(teens|twenties|thirties|forties|fifties|sixties|seventies)\b",
)
TRAITS: dict[str, re.Pattern[str]] = {
    "age": re.compile("|".join(_AGES), re.IGNORECASE),
    "build": re.compile(
        r"\b(tall|short|slight|slender|stocky|broad|broad-shouldered|gaunt|stooped|heavy|thin|build|small|height|big|large|muscular)\b",
        re.IGNORECASE,
    ),
    "hair": re.compile(r"\b(hair|hairless|bald|balding|curls|curly|wig|tonsure|shaven head)\b", re.IGNORECASE),
    "face_hair": re.compile(
        r"\b(beard|bearded|moustache|mustache|clean[- ]shaven|shaven|sideburns|whiskers|stubble)\b", re.IGNORECASE
    ),
    "headwear": re.compile(
        r"\b(hats?|caps?|bonnets?|helmets?|bowlers?|kepis?|stovepipes?|hoods?|veils?|bare[- ]?headed|hatless)\b",
        re.IGNORECASE,
    ),
}
REQUIRED = ("age", "hair", "headwear")  # the traits whose absence made a character drift between shots


def look_gaps(character: Character) -> list[str]:
    """The traits the character's film look, else its look, does not state."""
    text = (character.scene_look or character.look).replace("\n", " ")
    return [trait for trait, pattern in TRAITS.items() if not pattern.search(text)]


def bible_gaps(bible: Bible, episode: int) -> dict[str, list[str]]:
    """Required traits missing from each look of a character in this episode who has no face reference; build and face hair are advice only."""
    gaps = {}
    for character_id, character in bible.characters.items():
        if episode not in character.episodes or character.face_reference:
            continue  # a face reference fixes age, hair and headwear from the image, so words are only needed without one
        missing = [trait for trait in look_gaps(character) if trait in REQUIRED]
        if missing:
            gaps[character_id] = missing
    return gaps
