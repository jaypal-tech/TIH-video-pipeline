"""The episode's text as one transparent film, drawn by the Remotion project in tih/graphics.

ProRes 4444 keeps the alpha, renders fastest and ffmpeg's own decoder reads its
alpha, so the cut lays it over the graded picture with a plain overlay filter.
The packages come from `npm ci` in tih/graphics; without them, or without Node,
the cut draws its text with ffmpeg drawtext instead.
"""

import json
import shutil
import subprocess
from pathlib import Path

GRAPHICS_DIR = Path(__file__).parents[1] / "graphics"
REMOTION = GRAPHICS_DIR / "node_modules" / ".bin" / "remotion"
RENDER_TIMEOUT_S = 1800


class RemotionError(RuntimeError):
    """The overlay render failed."""


def available() -> bool:
    return shutil.which("node") is not None and REMOTION.exists()


def render_overlay(props: dict, props_file: Path, target: Path, fonts: Path) -> Path:
    """Write `props` to `props_file` and render them to `target`; `fonts` is the folder of the font files."""
    props_file.parent.mkdir(parents=True, exist_ok=True)
    props_file.write_text(json.dumps(props, indent=1, ensure_ascii=False), encoding="utf-8")
    args = [
        str(REMOTION), "render", "src/index.ts", "Overlay", str(target.resolve()),
        f"--props={props_file.resolve()}", f"--public-dir={fonts.resolve()}",
        "--codec=prores", "--prores-profile=4444", "--pixel-format=yuva444p10le", "--image-format=png",
        "--muted", "--log=error",
    ]
    try:
        result = subprocess.run(args, cwd=GRAPHICS_DIR, capture_output=True, text=True, timeout=RENDER_TIMEOUT_S)
    except subprocess.TimeoutExpired as error:
        raise RemotionError(f"the overlay render did not finish in {RENDER_TIMEOUT_S} s") from error
    if result.returncode != 0:
        tail = "\n".join((result.stderr or result.stdout).strip().splitlines()[-15:])
        raise RemotionError(f"the overlay render failed:\n{tail}")
    return target
