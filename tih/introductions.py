"""First appearances: a character with no locked face gets one from the take where they first appear."""

from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from tih.bible import Bible, Faces, NotLocked, face_file, file_sha256
from tih.briefs import SceneReference
from tih.scenes import SceneTake
from tih.stages.registry import RunContext


class FrozenRef(BaseModel):
    character: str
    image: str
    sha256: str


class IntroducedTake(BaseModel):
    refs: list[FrozenRef]  # the pictures the take was requested with, kept so a later run requests it the same way
    clip: str | None = None  # the chosen clip, where the new faces are cut from


class Introductions(BaseModel):
    characters: dict[str, str] = Field(default_factory=dict)  # new character id -> source take id
    takes: dict[str, IntroducedTake] = Field(default_factory=dict)


def introductions_path(ctx: RunContext) -> Path:
    return ctx.paths.scope_dir / "introductions" / "introductions.yaml"


def load_introductions(ctx: RunContext) -> Introductions | None:
    path = introductions_path(ctx)
    if not path.exists():
        return None
    return Introductions.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})


def save_introductions(ctx: RunContext, data: Introductions) -> Path:
    path = introductions_path(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data.model_dump(mode="json"), allow_unicode=True, sort_keys=False, width=10000), encoding="utf-8")
    return path


def frozen_references(data: Introductions) -> dict[str, list[SceneReference]]:
    """Each source take's references as it was requested; a picture that has changed since stops the run, as the take would be paid again."""
    for take_id, take in data.takes.items():
        for ref in take.refs:
            if not Path(ref.image).exists() or file_sha256(Path(ref.image)) != ref.sha256:
                raise NotLocked(f"{ref.character}'s picture changed after take {take_id} was requested with it: {ref.image}")
    return {take_id: [SceneReference(ref.character, ref.image) for ref in take.refs] for take_id, take in data.takes.items()}


def plan_introductions(takes: list[SceneTake], bible: Bible, faces: Faces) -> dict[str, list[str]]:
    """Each source take's id and the new characters it introduces, in plan order.

    A new character wants a face reference, has none locked yet, and is on screen in some shot;
    their source take is the first take they are in.
    """
    plan: dict[str, list[str]] = {}
    seen: set[str] = set()
    for take in takes:
        for cid in dict.fromkeys(cid for shot in take.shots for cid in shot.cast):
            if cid in seen or not bible.characters[cid].face_reference or face_file(faces, cid):
                continue
            seen.add(cid)
            plan.setdefault(take.id, []).append(cid)
    return plan
