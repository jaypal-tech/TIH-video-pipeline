import pytest

from tih.media import remotion


@pytest.fixture(autouse=True)
def _drawtext_text(monkeypatch):
    """Cut stages in tests draw their text with ffmpeg: a Remotion render takes minutes. Its own tests patch it back."""
    monkeypatch.setattr(remotion, "available", lambda: False)
