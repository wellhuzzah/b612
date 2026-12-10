"""Alerts to the parents' phones through a Discord webhook.

A webhook is a private URL that posts messages into one Discord channel; the Discord app then
notifies the phones of the people in it. The URL is the only key (anyone who has it can post to
the channel, not read it), so it lives in .env (see app/config.py) and is entered at a hidden prompt
(`admin.cmd` > Alerts). Messages name the account, the device and the address a request came from;
never the baby's entries.

Ordinary alerts are a blue card. Urgent ones (an account locked, the daily cap reached) are red and
mention @everyone, so they get through even when the channel is set to notify on mentions only.

Sending happens on a background thread and never raises: a sign-in must not wait for, or fail
because of, an alert.
"""
import json
import logging
import re
import threading
import urllib.request
from datetime import datetime, timezone

log = logging.getLogger("babylog")

NORMAL, HIGH = "normal", "high"
COLORS = {NORMAL: 0x5B7FD6, HIGH: 0xD9534F}
# discord.com (or the older discordapp.com, and the ptb/canary test builds), then /api/webhooks/<id>/<token>
WEBHOOK = re.compile(r"^https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/webhooks/\d{5,25}/[A-Za-z0-9_-]{20,100}$")


def valid_webhook(url: str) -> bool:
    return bool(WEBHOOK.match(url.strip()))


def _payload(title: str, message: str, priority: str) -> dict:
    body = {
        "username": "B-612",
        "embeds": [{
            "title": title[:256],
            "description": message[:4000],
            "color": COLORS.get(priority, COLORS[NORMAL]),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }],
        "allowed_mentions": {"parse": []},  # nothing in a message can ping anyone...
    }
    if priority == HIGH:  # ...except an urgent alert, deliberately
        body["content"] = "@everyone"
        body["allowed_mentions"] = {"parse": ["everyone"]}
    return body


def _post(url: str, title: str, message: str, priority: str) -> bool:
    request = urllib.request.Request(
        url,
        data=json.dumps(_payload(title, message, priority)).encode("utf-8"),
        # Discord refuses Python's default user agent
        headers={"Content-Type": "application/json", "User-Agent": "B-612-alerts (self-hosted)"},
        method="POST",
    )
    try:
        urllib.request.urlopen(request, timeout=15).close()
        return True
    except Exception as e:  # noqa: BLE001 - an alert must never break anything
        log.warning("alert not sent (%s): %s", type(e).__name__, title)
        return False


def send(settings, title: str, message: str, priority: str = NORMAL, wait: bool = False) -> bool:
    """Send an alert; False when alerts are off (no webhook) or, with wait=True, when it failed."""
    url = settings.discord_webhook
    if not url:
        return False
    if wait:
        return _post(url, title, message, priority)
    threading.Thread(target=_post, args=(url, title, message, priority), daemon=True).start()
    return True
