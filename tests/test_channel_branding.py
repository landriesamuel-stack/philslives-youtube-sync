"""Offline tests for programmatic banner/watermark in channel-tools/apply.py.

Mocked YouTube service — no credentials, no network, no writes.
Run: python3 -m pytest tests/test_channel_branding.py  (or plain python3)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "channel-tools"))

import apply as apply_mod  # noqa: E402


class FakeRequest:
    def __init__(self, result):
        self.result = result
    def execute(self):
        return self.result


class FakeYT:
    def __init__(self):
        self.calls = []
    def channelBanners(self):
        outer = self
        class R:
            def insert(self, **kw):
                outer.calls.append(("channelBanners.insert", kw))
                return FakeRequest({"url": "https://yt3.example/banner"})
        return R()
    def watermarks(self):
        outer = self
        class R:
            def set(self, **kw):
                outer.calls.append(("watermarks.set", kw))
                return FakeRequest({})
        return R()


def fake_media(path, mimetype=None):
    return {"path": path, "mimetype": mimetype}


def test_banner_upload_returns_url_and_validates():
    yt = FakeYT()
    url = apply_mod.upload_banner(yt, "UCtest", media_factory=fake_media)
    assert url == "https://yt3.example/banner"
    name, kw = yt.calls[0]
    assert name == "channelBanners.insert"
    assert kw["channelId"] == "UCtest"
    assert kw["media_body"]["mimetype"] == "image/jpeg"
    assert kw["media_body"]["path"].endswith("banner-mock.jpg")


def test_watermark_set_body_and_timing():
    yt = FakeYT()
    apply_mod.apply_watermark(yt, "UCtest", media_factory=fake_media)
    name, kw = yt.calls[0]
    assert name == "watermarks.set"
    assert kw["channelId"] == "UCtest"
    assert kw["body"]["targetChannelId"] == "UCtest"
    assert kw["body"]["timing"] == {"type": "offsetFromStart", "offsetMs": 0}
    assert kw["media_body"]["mimetype"] == "image/png"


def test_validate_rejects_wrong_banner_size(tmp_path=None):
    from PIL import Image
    import tempfile, os
    fd, name = tempfile.mkstemp(suffix=".jpg"); os.close(fd)
    Image.new("RGB", (100, 100)).save(name)
    try:
        apply_mod.validate_image(name, max_bytes=apply_mod.BANNER_MAX_BYTES,
                                 exact_size=(2560, 1440))
        raise AssertionError("expected ValueError")
    except ValueError:
        pass
    finally:
        os.unlink(name)


if __name__ == "__main__":
    test_banner_upload_returns_url_and_validates()
    test_watermark_set_body_and_timing()
    test_validate_rejects_wrong_banner_size()
    print("3 passed")
