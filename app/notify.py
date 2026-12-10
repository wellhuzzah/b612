"""Alerts to the parents' phones through ntfy (https://ntfy.sh).

ntfy delivers a message posted to a "topic" to every phone subscribed to it in the ntfy app. The
topic name is the only key, so it is long and random and kept in .env (see app/config.py). Messages
name the account, the device and the address a request came from; never the baby's entries.

Sending happens on a background thread and never raises: a sign-in must not wait for, or fail
because of, an alert.
"""
import logging
import threading
import urllib.request

log = logging.getLogger("babylog")

# Priorities as ntfy names them: 3 is ordinary, 4 is "high" (sound and banner even when quiet)
NORMAL, HIGH = 3, 4


def _post(server: str, topic: str, title: str, message: str, priority: int, tags: str) -> None:
    request = urllib.request.Request(
        f"{server}/{topic}",
        data=message.encode("utf-8"),
        headers={"Title": title.encode("utf-8").decode("latin-1"), "Priority": str(priority), "Tags": tags},
        method="POST",
    )
    try:
        urllib.request.urlopen(request, timeout=15).close()
    except Exception as e:  # noqa: BLE001 - an alert must never break anything
        log.warning("alert not sent (%s): %s", type(e).__name__, title)


def send(settings, title: str, message: str, priority: int = NORMAL, tags: str = "", wait: bool = False) -> bool:
    """Queue an alert; returns False when alerts are off (no topic). wait=True sends before returning."""
    if not settings.ntfy_topic:
        return False
    args = (settings.ntfy_server, settings.ntfy_topic, title, message, priority, tags)
    if wait:
        _post(*args)
    else:
        threading.Thread(target=_post, args=args, daemon=True).start()
    return True
