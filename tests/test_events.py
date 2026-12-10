import uuid
from datetime import datetime, timedelta, timezone

from app import backup, db
from tests.conftest import add_user, sign_in


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def ago(**kw):
    return datetime.now(timezone.utc) - timedelta(**kw)


def put(client, body, event_id=None):
    return client.put(f"/events/{event_id or uuid.uuid4()}", json=body)


def listing(client, since):
    r = client.get("/events", params={"start": iso(since)})
    assert r.status_code == 200, r.text
    return r.json()["events"]


def test_log_and_list_all_three_kinds(signed_in):
    put(signed_in, {"kind": "feed", "start_at": iso(ago(hours=3)), "details": {"method": "bottle", "amount_ml": 88.7, "milk": "formula"}})
    put(signed_in, {"kind": "diaper", "start_at": iso(ago(hours=2)), "details": {"wet": True, "dirty": True}})
    put(signed_in, {"kind": "sleep", "start_at": iso(ago(hours=1)), "end_at": iso(ago(minutes=10))})

    events = listing(signed_in, ago(hours=4))
    assert [e["kind"] for e in events] == ["sleep", "diaper", "feed"]  # newest first
    feed = events[2]
    assert feed["details"] == {"method": "bottle", "amount_ml": 88.7, "milk": "formula"}
    assert feed["created_by"] == "Sam"
    assert feed["end_at"] == feed["start_at"]  # an instant
    assert events[0]["end_at"] != events[0]["start_at"]


def test_same_id_twice_updates_instead_of_duplicating(signed_in, settings):
    event_id = str(uuid.uuid4())
    body = {"kind": "diaper", "start_at": iso(ago(minutes=5)), "details": {"wet": True}}
    first = put(signed_in, body, event_id).json()
    assert put(signed_in, body, event_id).status_code == 200  # a retried save

    add_user(settings, "alex", "Alex")
    signed_in.post("/auth/logout")
    assert sign_in(signed_in, "alex").status_code == 200
    body["details"] = {"wet": True, "dirty": True}
    second = put(signed_in, body, event_id).json()

    events = listing(signed_in, ago(hours=1))
    assert len(events) == 1
    assert events[0]["details"] == {"wet": True, "dirty": True}
    assert second["created_by"] == "Sam" and second["updated_by"] == "Alex"
    assert second["created_at"] == first["created_at"]


def test_delete_is_idempotent(signed_in):
    event_id = str(uuid.uuid4())
    put(signed_in, {"kind": "diaper", "start_at": iso(ago(minutes=5)), "details": {"dirty": True}}, event_id)
    assert signed_in.delete(f"/events/{event_id}").status_code == 204
    assert signed_in.delete(f"/events/{event_id}").status_code == 204
    assert listing(signed_in, ago(hours=1)) == []


def test_running_timers(signed_in):
    sleep_id = str(uuid.uuid4())
    started = iso(ago(hours=30))  # a timer someone forgot, started before the window asked for
    put(signed_in, {"kind": "sleep", "start_at": started}, sleep_id)
    put(signed_in, {"kind": "feed", "start_at": iso(ago(minutes=8)), "details": {"method": "breast", "side": "left"}})

    events = listing(signed_in, ago(hours=1))
    assert {e["kind"] for e in events if e["end_at"] is None} == {"sleep", "feed"}

    r = put(signed_in, {"kind": "sleep", "start_at": started, "end_at": iso(ago(hours=20))}, sleep_id)
    assert r.json()["end_at"] is not None
    assert [e["kind"] for e in listing(signed_in, ago(hours=1))] == ["feed"]


def test_window_bounds(signed_in):
    put(signed_in, {"kind": "diaper", "start_at": iso(ago(days=3)), "details": {"wet": True}})
    put(signed_in, {"kind": "sleep", "start_at": iso(ago(hours=26)), "end_at": iso(ago(hours=23))})  # crosses into the window
    kinds = [e["kind"] for e in listing(signed_in, ago(hours=24))]
    assert kinds == ["sleep"]
    r = signed_in.get("/events", params={"start": iso(ago(days=4)), "end": iso(ago(days=2))})
    assert [e["kind"] for e in r.json()["events"]] == ["diaper"]


def test_bad_input_is_refused(signed_in):
    now = datetime.now(timezone.utc)
    bad = [
        {"kind": "diaper", "start_at": iso(now), "details": {}},  # neither wet nor dirty
        {"kind": "feed", "start_at": iso(now), "details": {"method": "bottle"}},  # no amount
        {"kind": "feed", "start_at": iso(now), "details": {"method": "bottle", "amount_ml": 0}},
        {"kind": "feed", "start_at": iso(now), "details": {"method": "breast"}},  # no side
        {"kind": "feed", "start_at": iso(now), "details": {"method": "breast", "side": "left", "amount_ml": 60}},
        {"kind": "feed", "start_at": iso(now), "details": {"method": "bottle", "amount_ml": 60, "extra": 1}},
        {"kind": "diaper", "start_at": iso(now + timedelta(hours=1)), "details": {"wet": True}},  # future
        {"kind": "sleep", "start_at": iso(ago(hours=1)), "end_at": iso(ago(hours=2))},  # ends before it starts
        {"kind": "sleep", "start_at": iso(ago(days=3)), "end_at": iso(ago(hours=1))},  # 71 hours
        {"kind": "diaper", "start_at": "2027-03-01T08:00:00", "details": {"wet": True}},  # no time zone
        {"kind": "bath", "start_at": iso(now)},
        {"kind": "diaper", "start_at": iso(now), "details": {"wet": True}, "note": "x" * 501},
    ]
    for body in bad:
        assert put(signed_in, body).status_code == 422, body
    assert signed_in.put("/events/not-a-uuid", json={"kind": "diaper", "start_at": iso(now), "details": {"wet": True}}).status_code == 422


def test_instant_events_ignore_an_end_time(signed_in):
    r = put(signed_in, {"kind": "diaper", "start_at": iso(ago(minutes=5)), "end_at": iso(ago(minutes=1)), "details": {"wet": True}})
    assert r.json()["end_at"] == r.json()["start_at"]


def test_times_are_stored_in_utc(signed_in):
    r = put(signed_in, {"kind": "diaper", "start_at": "2026-12-01T03:15:42.123-05:00", "details": {"wet": True}})
    assert r.json()["start_at"] == "2026-12-01T08:15:42Z"


def test_blank_note_is_dropped(signed_in):
    r = put(signed_in, {"kind": "diaper", "start_at": iso(ago(minutes=1)), "details": {"wet": True}, "note": "   "})
    assert r.json()["note"] is None


def test_backup_copies_and_prunes(signed_in, settings, tmp_path):
    put(signed_in, {"kind": "diaper", "start_at": iso(ago(minutes=1)), "details": {"wet": True}})
    dest = tmp_path / "backups"
    dest.mkdir()
    for day in range(1, 5):  # four older copies
        (dest / f"babylog_2026-01-0{day}_000000.db").write_bytes(b"old")
    (dest / "notes.txt").write_text("not a backup: left alone")

    path = backup.run_backup(settings.db_path, dest, keep=3)

    left = sorted(p.name for p in dest.iterdir())
    assert left == ["babylog_2026-01-03_000000.db", "babylog_2026-01-04_000000.db", path.name, "notes.txt"]
    assert backup.last_backup_age(dest) < timedelta(minutes=1)
    copy = db.connect(path)
    assert copy.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1
    copy.close()
