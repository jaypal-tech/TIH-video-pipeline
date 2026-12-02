"""Seedance 2.0 on Higgsfield, for steps whose endpoint starts with `higgsfield/`.

The gateway logs, prices and budget-checks these calls exactly like fal ones.
Higgsfield needs its own public image URLs, so each reference image is copied
over once per URL before the request is sent.
"""

import mimetypes
import os
import random
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import httpx
from dotenv import dotenv_values

from tih.providers.fal import (
    HIGGSFIELD_PREFIX,
    MAX_WAIT_SECONDS,
    ProviderError,
    ProviderRefused,
    is_refusal,
)

API = "https://api.higgsfield.ai"
KEY_VARIABLE = "Higgsfield_API_KEY"
TIMEOUT_S = 120
FIRST_DELAY_S, LAST_DELAY_S, DELAY_GROWTH = 2.0, 10.0, 1.5
JITTER_S = 0.5
ALLOWED = ("prompt", "duration", "resolution", "aspect_ratio", "generate_audio")
REFERENCE_MODEL = "reference-to-video"
MODERATION = "Higgsfield content moderation rejected the request"


def higgsfield_key() -> str:
    key = os.environ.get(KEY_VARIABLE) or dotenv_values(Path.cwd() / ".env").get(KEY_VARIABLE)
    if not key:
        raise RuntimeError(f"{KEY_VARIABLE} is not set")
    return key


def _message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:300]
    detail = body.get("detail") or body.get("message") or body.get("error") if isinstance(body, dict) else None
    return str(detail) if detail else response.text[:300]


class HiggsfieldTransport:
    """The key is read on the first real call, so a re-run whose takes are all
    reused from the ledger works without one."""

    def __init__(
        self,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.client = client or httpx.Client(timeout=TIMEOUT_S, follow_redirects=True)
        self.sleep = sleep
        self.status_urls: dict[str, str] = {}
        self.images: dict[str, str] = {}
        self.outputs: set[str] = set()

    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Key {higgsfield_key()}"}

    def _check(self, response: httpx.Response, at_submit: bool) -> None:
        if response.status_code < 400:
            return
        message = _message(response)
        if at_submit and response.status_code in {400, 422} and is_refusal(response.status_code, None, message):
            raise ProviderRefused(message, at_submit=True)
        raise ProviderError(f"Higgsfield HTTP {response.status_code}: {message}", status_code=response.status_code)

    def _copy_image(self, url: str) -> str:
        if url in self.images:
            return self.images[url]
        source = self.client.get(url)
        if source.status_code >= 400:
            raise ProviderError(f"Could not fetch reference image: HTTP {source.status_code}", status_code=source.status_code)
        content_type = source.headers.get("content-type", "").split(";")[0] or mimetypes.guess_type(url)[0] or "image/png"
        slot = self.client.post(f"{API}/files/generate-upload-url", json={"content_type": content_type}, headers=self._auth())
        self._check(slot, at_submit=False)
        target = slot.json()
        put = self.client.put(target["upload_url"], content=source.content, headers=target.get("upload_headers", {}))
        if put.status_code >= 400:
            raise ProviderError(f"Higgsfield image upload failed: HTTP {put.status_code}", status_code=put.status_code)
        self.images[url] = target["public_url"]
        return self.images[url]

    def submit(self, endpoint: str, arguments: dict[str, Any]) -> str:
        model = endpoint.removeprefix(HIGGSFIELD_PREFIX)
        body = {key: arguments[key] for key in ALLOWED if key in arguments}
        if "duration" in body:
            body["duration"] = int(float(str(body["duration"]).rstrip("s")))
        if model.endswith(REFERENCE_MODEL):
            body["image_urls"] = [self._copy_image(url) for url in arguments.get("image_urls", [])]
        response = self.client.post(
            f"{API}/{model}", json=body, headers={**self._auth(), "Idempotency-Key": uuid.uuid4().hex}
        )
        self._check(response, at_submit=True)
        data = response.json()
        request_id = data["request_id"]
        self.status_urls[request_id] = data.get("status_url") or f"{API}/requests/{request_id}/status"
        return request_id

    def wait(self, endpoint: str, request_id: str) -> dict[str, Any]:
        url = self.status_urls.get(request_id) or f"{API}/requests/{request_id}/status"
        deadline = time.monotonic() + MAX_WAIT_SECONDS
        delay = FIRST_DELAY_S
        while True:
            response = self.client.get(url, headers=self._auth())
            self._check(response, at_submit=False)
            data = response.json()
            status = data.get("status")
            if status == "completed":
                self.outputs.update(_urls(data))
                return data
            if status == "nsfw":
                raise ProviderRefused(MODERATION)
            if status in {"failed", "canceled"}:
                raise ProviderError(f"Higgsfield request {request_id} {status}")
            if time.monotonic() > deadline:
                raise TimeoutError(f"{endpoint} request {request_id} timed out")
            self.sleep(delay + random.uniform(0, JITTER_S))
            delay = min(delay * DELAY_GROWTH, LAST_DELAY_S)

    def download(self, url: str, destination: Path) -> None:
        with self.client.stream("GET", url) as response:
            response.raise_for_status()
            with destination.open("wb") as handle:
                for chunk in response.iter_bytes():
                    handle.write(chunk)

    def upload(self, path: Path) -> str:
        raise ProviderError("Higgsfield steps take no uploaded files")


def _urls(payload: dict[str, Any]) -> list[str]:
    video = payload.get("video")
    return [video["url"]] if isinstance(video, dict) and isinstance(video.get("url"), str) else []
