import json

import httpx
import pytest

from tih.providers.fal import ProviderError, ProviderRefused, _output_urls
from tih.providers.higgsfield import HiggsfieldTransport

KEY = "key-id-1:s3cr3t-value"
REFERENCE = "higgsfield/bytedance/seedance-2.0/reference-to-video"
TEXT = "higgsfield/bytedance/seedance-2.0/text-to-video"
VIDEO = "https://cdn.higgsfield.test/out/video.mp4"
FAL_IMAGE = "https://v3.fal.media/files/a.png"


class FakeHiggsfield:
    def __init__(self, statuses=("queued", "in_progress", "completed"), submit_response=None):
        self.requests = []
        self.statuses = list(statuses)
        self.submit_response = submit_response
        self.uploaded = []

    def __call__(self, request):
        self.requests.append(request)
        path = request.url.path
        if request.method == "POST" and path.startswith("/bytedance/"):
            if self.submit_response:
                return self.submit_response
            return httpx.Response(200, json={
                "status": "queued", "request_id": "req-1",
                "status_url": "https://api.higgsfield.ai/requests/req-1/status",
                "cancel_url": "https://api.higgsfield.ai/requests/req-1/cancel",
            })
        if request.method == "POST" and path == "/files/generate-upload-url":
            n = len(self.uploaded) + 1
            self.uploaded.append(n)
            return httpx.Response(200, json={
                "public_url": f"https://hf.test/public/{n}.png",
                "upload_url": f"https://upload.test/put/{n}",
                "upload_headers": {"Content-Type": "image/png", "x-amz": "1"},
            })
        if request.method == "PUT":
            return httpx.Response(200)
        if request.url.host == "v3.fal.media":
            return httpx.Response(200, content=b"png-bytes", headers={"content-type": "image/png"})
        if path == "/requests/req-1/status":
            status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
            body = {"status": status, "request_id": "req-1"}
            if status == "completed":
                body["video"] = {"url": VIDEO}
            return httpx.Response(200, json=body)
        if request.url.host == "cdn.higgsfield.test":
            return httpx.Response(200, content=b"video-bytes")
        return httpx.Response(404, json={"detail": "unexpected"})

    def posts(self, path):
        return [r for r in self.requests if r.method == "POST" and r.url.path == path]


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("Higgsfield_API_KEY", KEY)


def build(fake):
    sleeps = []
    transport = HiggsfieldTransport(
        client=httpx.Client(transport=httpx.MockTransport(fake)), sleep=sleeps.append
    )
    return transport, sleeps


ARGUMENTS = {
    "prompt": "A rain-soaked street",
    "duration": "14",
    "resolution": "720p",
    "aspect_ratio": "9:16",
    "generate_audio": True,
    "image_urls": [FAL_IMAGE],
    "take": 2,
    "seed": 5,
    "bitrate_mode": "high",
    "end_user_id": "x",
    "return_last_frame": True,
    "codec": "h264",
}


def test_reference_submit_sends_only_allowed_fields_with_uploaded_urls():
    fake = FakeHiggsfield()
    transport, _ = build(fake)
    assert transport.submit(REFERENCE, ARGUMENTS) == "req-1"
    submit = fake.posts("/bytedance/seedance-2.0/reference-to-video")[0]
    assert json.loads(submit.content) == {
        "prompt": "A rain-soaked street",
        "duration": 14,
        "resolution": "720p",
        "aspect_ratio": "9:16",
        "generate_audio": True,
        "image_urls": ["https://hf.test/public/1.png"],
    }
    assert submit.headers["authorization"] == f"Key {KEY}"
    assert submit.headers["idempotency-key"]


def test_text_to_video_has_no_image_urls():
    fake = FakeHiggsfield()
    transport, _ = build(fake)
    transport.submit(TEXT, ARGUMENTS)
    body = json.loads(fake.posts("/bytedance/seedance-2.0/text-to-video")[0].content)
    assert "image_urls" not in body
    assert body["duration"] == 14
    assert fake.posts("/files/generate-upload-url") == []


def test_image_upload_uses_presigned_url_without_credentials_once_per_url():
    fake = FakeHiggsfield()
    transport, _ = build(fake)
    transport.submit(REFERENCE, ARGUMENTS)
    transport.submit(REFERENCE, ARGUMENTS)
    assert len(fake.posts("/files/generate-upload-url")) == 1
    assert json.loads(fake.posts("/files/generate-upload-url")[0].content) == {"content_type": "image/png"}
    put = [r for r in fake.requests if r.method == "PUT"]
    assert len(put) == 1
    assert put[0].content == b"png-bytes"
    assert "authorization" not in put[0].headers
    assert put[0].headers["x-amz"] == "1"
    fal_get = [r for r in fake.requests if r.url.host == "v3.fal.media"]
    assert len(fal_get) == 1 and "authorization" not in fal_get[0].headers


def test_wait_polls_until_completed_and_returns_readable_payload():
    fake = FakeHiggsfield()
    transport, sleeps = build(fake)
    request_id = transport.submit(TEXT, ARGUMENTS)
    payload = transport.wait(TEXT, request_id)
    assert _output_urls(payload) == [VIDEO]
    assert len(sleeps) == 2
    assert 2 <= sleeps[0] <= 3 and all(delay <= 10.5 for delay in sleeps)
    polls = [r for r in fake.requests if r.method == "GET" and r.url.path == "/requests/req-1/status"]
    assert len(polls) == 3
    assert all(p.headers["authorization"] == f"Key {KEY}" for p in polls)


def test_nsfw_is_a_refusal_about_moderation():
    transport, _ = build(FakeHiggsfield(statuses=["nsfw"]))
    request_id = transport.submit(TEXT, ARGUMENTS)
    with pytest.raises(ProviderRefused) as caught:
        transport.wait(TEXT, request_id)
    assert "moderation" in caught.value.reason.lower()
    assert not caught.value.at_submit


def test_failed_is_an_error():
    transport, _ = build(FakeHiggsfield(statuses=["failed"]))
    request_id = transport.submit(TEXT, ARGUMENTS)
    with pytest.raises(ProviderError):
        transport.wait(TEXT, request_id)


@pytest.mark.parametrize("status", [400, 422])
def test_moderation_rejection_at_submit_is_a_refusal(status):
    response = httpx.Response(status, json={"detail": "Rejected by content moderation"})
    transport, _ = build(FakeHiggsfield(submit_response=response))
    with pytest.raises(ProviderRefused) as caught:
        transport.submit(TEXT, ARGUMENTS)
    assert caught.value.at_submit


@pytest.mark.parametrize("status", [400, 429, 500])
def test_other_http_errors_carry_the_status_code(status):
    response = httpx.Response(status, json={"detail": "bad things"})
    transport, _ = build(FakeHiggsfield(submit_response=response))
    with pytest.raises(ProviderError) as caught:
        transport.submit(TEXT, ARGUMENTS)
    assert caught.value.status_code == status
    assert not isinstance(caught.value, ProviderRefused)


def test_key_never_appears_in_errors(monkeypatch):
    response = httpx.Response(500, json={"detail": "boom"})
    transport, _ = build(FakeHiggsfield(submit_response=response))
    with pytest.raises(ProviderError) as caught:
        transport.submit(TEXT, ARGUMENTS)
    assert KEY not in str(caught.value) and "s3cr3t" not in repr(caught.value)


def test_missing_key_is_a_clear_error_without_values(monkeypatch, tmp_path):
    monkeypatch.delenv("Higgsfield_API_KEY")
    monkeypatch.chdir(tmp_path)
    transport, _ = build(FakeHiggsfield())
    with pytest.raises(RuntimeError, match="Higgsfield_API_KEY is not set"):
        transport.submit(TEXT, ARGUMENTS)


def test_download_saves_the_video(tmp_path):
    transport, _ = build(FakeHiggsfield())
    transport.download(VIDEO, tmp_path / "v.mp4")
    assert (tmp_path / "v.mp4").read_bytes() == b"video-bytes"
