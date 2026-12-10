import json

from app import notify
from app.config import Settings

URL = "https://discord.com/api/webhooks/123456789012345678/" + "a" * 68


def test_webhook_validation():
    assert notify.valid_webhook(URL)
    assert notify.valid_webhook(URL.replace("discord.com", "discordapp.com"))
    assert not notify.valid_webhook("http://discord.com/api/webhooks/123456789012345678/" + "a" * 68)
    assert not notify.valid_webhook("https://evil.example/api/webhooks/123456789012345678/" + "a" * 68)
    assert not notify.valid_webhook("https://discord.com.evil.example/api/webhooks/1234567/" + "a" * 68)
    assert not notify.valid_webhook("ntfy-topic")


def test_payload_and_mentions(monkeypatch):
    sent = []

    class Resp:
        def close(self):
            pass

    def fake(req, timeout):
        sent.append((req.full_url, dict(req.header_items()), json.loads(req.data)))
        return Resp()

    monkeypatch.setattr(notify.urllib.request, "urlopen", fake)
    s = Settings(discord_webhook=URL)
    assert notify.send(s, "LJ signed in", "From @everyone 1.2.3.4", wait=True)
    assert notify.send(s, "Locked", "x", priority=notify.HIGH, wait=True)
    (url, headers, normal), (_, _, high) = sent
    assert url == URL and headers["Content-type"] == "application/json"
    assert "Python-urllib" not in headers["User-agent"]
    assert normal["allowed_mentions"] == {"parse": []} and "content" not in normal
    assert normal["embeds"][0]["title"] == "LJ signed in"
    assert high["content"] == "@everyone" and high["allowed_mentions"] == {"parse": ["everyone"]}
    assert high["embeds"][0]["color"] != normal["embeds"][0]["color"]


def test_failure_is_swallowed(monkeypatch):
    def boom(req, timeout):
        raise OSError("down")
    monkeypatch.setattr(notify.urllib.request, "urlopen", boom)
    assert notify.send(Settings(discord_webhook=URL), "t", "m", wait=True) is False
