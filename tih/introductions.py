"""First appearances: a character with no locked face gets one from the take where they first appear."""

from tih.bible import Bible, Faces, face_file
from tih.scenes import SceneTake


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
