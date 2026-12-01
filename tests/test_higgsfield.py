import json
from pathlib import Path

import httpx
import pytest
import yaml

from tih.assets import ShotRef
from tih.budget import BudgetGuard
from tih.ledger import Ledger
from tih.paths import RunPaths
from tih.production import gateway_for
from tih.providers.dry import DryRunTransport
from tih.providers.elevenlabs import ElevenLabsTransport, RoutedTransport
from tih.providers.higgsfield import HiggsfieldTransport
from tih.providers.fal import (
    GatewayContext,
    ProviderError,
    ProviderRefused,
    _output_urls,
    generate,
    provider_name,
)
from tih.providers.pricing import read_cost
from tih.stages.registry import RunContext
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

LINCOLN_MODELS = Path(__file__).parents[1] / "series" / "lincoln" / "models.yaml"
SHOT = ShotRef(episode=1, clip=2, shot=3)
FAL_VIDEO = "https://v3.fal.media/files/out/fal.mp4"


class FakeFal:
    def __init__(self):
        self.calls = []

    def submit(self, endpoint, arguments):
        self.calls.append("submit")
        return "fal-req"

    def wait(self, endpoint, request_id):
        self.calls.append("wait")
        return {"video": {"url": FAL_VIDEO}}

    def download(self, url, destination):
        self.calls.append("download")
        destination.write_bytes(b"fal-bytes")

    def upload(self, path):
        self.calls.append("upload")
        return FAL_IMAGE


def gateway(tmp_path, fake, fal):
    transport, _ = build(fake)
    ledger = Ledger(tmp_path / "lincoln" / "calls.jsonl")
    routed = RoutedTransport(fal, ElevenLabsTransport(client=httpx.Client()), transport)
    return GatewayContext(
        paths=RunPaths("lincoln", 1, root=tmp_path), ledger=ledger, budget=BudgetGuard(ledger),
        transport=routed, models_file=LINCOLN_MODELS,
    )


def run(ctx, endpoint=REFERENCE, **kwargs):
    arguments = {k: v for k, v in ARGUMENTS.items() if k in {"prompt", "duration", "resolution", "aspect_ratio", "generate_audio", "image_urls"}}
    return generate(ctx, "scene", endpoint, arguments, SHOT, estimate_usd=5.0, **kwargs)


def test_higgsfield_endpoint_never_touches_fal(tmp_path):
    fake, fal = FakeHiggsfield(), FakeFal()
    result = run(gateway(tmp_path, fake, fal))
    assert result.status == "ok"
    assert fal.calls == []
    assert result.output_paths[0].read_bytes() == b"video-bytes"


def test_fal_endpoint_never_touches_higgsfield(tmp_path):
    fake, fal = FakeHiggsfield(), FakeFal()
    result = run(gateway(tmp_path, fake, fal), endpoint="bytedance/seedance-2.0/reference-to-video")
    assert result.status == "ok"
    assert fake.requests == []
    assert fal.calls == ["submit", "wait", "download"]


def test_cost_and_provider_in_the_ledger_and_second_call_reuses(tmp_path):
    fake, fal = FakeHiggsfield(), FakeFal()
    ctx = gateway(tmp_path, fake, fal)
    run(ctx)
    run(ctx)
    record = ctx.ledger.current()[0]
    assert (record.provider, record.model, record.status, record.cost_source) == ("higgsfield", REFERENCE, "ok", "unit_price")
    assert record.cost_usd == pytest.approx(14 * 0.1735)
    assert len(fake.posts("/bytedance/seedance-2.0/reference-to-video")) == 1
    assert len(ctx.ledger.current()) == 1
    assert KEY not in json.dumps(record.model_dump(mode="json"))


def test_nsfw_is_blocked_once_and_replayed_without_a_new_request(tmp_path):
    fake = FakeHiggsfield(statuses=["nsfw"])
    ctx = gateway(tmp_path, fake, FakeFal())
    assert run(ctx).status == "blocked"
    assert run(ctx).status == "blocked"
    assert len(fake.posts("/bytedance/seedance-2.0/reference-to-video")) == 1
    record = ctx.ledger.current()[0]
    assert record.status == "blocked" and "moderation" in record.reject_reason.lower()


def test_failed_is_an_error_row(tmp_path):
    ctx = gateway(tmp_path, FakeHiggsfield(statuses=["failed"]), FakeFal())
    assert run(ctx).status == "error"
    assert KEY not in json.dumps(ctx.ledger.current()[0].model_dump(mode="json"))


def test_provider_name():
    assert provider_name(REFERENCE) == "higgsfield"
    assert provider_name("bytedance/seedance-2.0/reference-to-video") == "fal"


@pytest.mark.parametrize("endpoint", [REFERENCE, TEXT])
def test_prices_cover_every_resolution(endpoint):
    entry = yaml.safe_load(LINCOLN_MODELS.read_text())["endpoints"][endpoint]
    assert entry["rates"] == {"480p": 0.0804, "720p": 0.1735, "1080p": 0.4293, "4k": 0.8907}
    assert (entry["unit"], entry["tier_key"]) == ("seconds", "resolution")


def test_estimate_for_fourteen_seconds_at_720p():
    cost, source = read_cost(LINCOLN_MODELS, TEXT, {"duration": "14", "resolution": "720p"}, None, 9.0)
    assert (round(cost, 4), source) == (round(14 * 0.1735, 4), "unit_price")


def test_dry_run_accepts_higgsfield_endpoints(tmp_path):
    dry = DryRunTransport(tmp_path / "dry")
    request_id = dry.submit(REFERENCE, ARGUMENTS)
    url = dry.wait(REFERENCE, request_id)["video"]["url"]
    dry.download(url, tmp_path / "out.mp4")
    assert (tmp_path / "out.mp4").stat().st_size > 0


def test_real_runs_route_higgsfield_steps(tmp_path):
    gateway = gateway_for(RunContext(paths=RunPaths("lincoln", 1, root=tmp_path)))
    assert isinstance(gateway.transport.higgsfield, HiggsfieldTransport)
