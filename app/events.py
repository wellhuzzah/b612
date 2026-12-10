"""Feeds, sleeps and diapers.

Each event has an id chosen by the phone (a UUID), and saving is a PUT of the whole event. Saving
the same thing twice is harmless, so the app can retry a save that may or may not have reached the
server (a dropped connection, a phone that was offline) without creating duplicates. Deleting is
the same: deleting something already gone succeeds.

Sleeps and breast feeds have a start and an end, and no end while their timer runs. Everything
else is an instant, stored with end_at = start_at.
"""
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal, Union
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app import db
from app.deps import current_user, get_db

log = logging.getLogger("babylog")
router = APIRouter(tags=["events"])

# A phone's clock may run a little ahead of the server's
CLOCK_SKEW = timedelta(minutes=10)
# Anything longer is a mistyped date, not a nap
MAX_DURATION = timedelta(hours=48)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FeedDetails(_Strict):
    method: Literal["bottle", "breast"]
    amount_ml: float | None = Field(default=None, gt=0, le=500)
    milk: Literal["breast", "formula"] | None = None
    side: Literal["left", "right", "both"] | None = None

    @model_validator(mode="after")
    def _fits_method(self):
        if self.method == "bottle":
            if self.amount_ml is None:
                raise ValueError("a bottle feed needs an amount")
            if self.side is not None:
                raise ValueError("side is only for breast feeds")
        else:
            if self.side is None:
                raise ValueError("a breast feed needs a side")
            if self.amount_ml is not None or self.milk is not None:
                raise ValueError("amount and milk are only for bottle feeds")
        return self


class DiaperDetails(_Strict):
    wet: bool = False
    dirty: bool = False

    @model_validator(mode="after")
    def _not_empty(self):
        if not (self.wet or self.dirty):
            raise ValueError("a diaper is wet, dirty or both")
        return self


class SleepDetails(_Strict):
    pass


class _EventIn(_Strict):
    start_at: AwareDatetime
    end_at: AwareDatetime | None = None
    note: str | None = Field(default=None, max_length=500)


class FeedIn(_EventIn):
    kind: Literal["feed"]
    details: FeedDetails


class SleepIn(_EventIn):
    kind: Literal["sleep"]
    details: SleepDetails = Field(default_factory=SleepDetails)


class DiaperIn(_EventIn):
    kind: Literal["diaper"]
    details: DiaperDetails


EventIn = Annotated[Union[FeedIn, SleepIn, DiaperIn], Field(discriminator="kind")]


def has_duration(event) -> bool:
    return event.kind == "sleep" or (event.kind == "feed" and event.details.method == "breast")


def _times(event, now: datetime) -> tuple[datetime, datetime | None]:
    start = event.start_at.astimezone(timezone.utc)
    if start > now + CLOCK_SKEW:
        raise HTTPException(422, "That time is in the future.")
    if not has_duration(event):
        return start, start
    end = event.end_at.astimezone(timezone.utc) if event.end_at else None
    if end is not None:
        if end < start:
            raise HTTPException(422, "The end is before the start.")
        if end > now + CLOCK_SKEW:
            raise HTTPException(422, "The end time is in the future.")
        if end - start > MAX_DURATION:
            raise HTTPException(422, "That's longer than 48 hours. Check the dates.")
    return start, end


_SELECT = """
    SELECT e.id, e.kind, e.start_at, e.end_at, e.details, e.note, e.created_at, e.updated_at,
           cu.display_name AS created_by, uu.display_name AS updated_by
    FROM events e
    LEFT JOIN users cu ON cu.id = e.created_by
    LEFT JOIN users uu ON uu.id = e.updated_by
"""


def _out(row) -> dict:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "start_at": row["start_at"],
        "end_at": row["end_at"],
        "details": json.loads(row["details"]),
        "note": row["note"],
        "created_by": row["created_by"],
        "created_at": row["created_at"],
        "updated_by": row["updated_by"],
        "updated_at": row["updated_at"],
    }


@router.get("/events")
def list_events(
    start: AwareDatetime,
    end: AwareDatetime | None = None,
    user=Depends(current_user),
    conn=Depends(get_db),
):
    """Events that overlap [start, end), newest first, plus any timer still running.

    end defaults to a day from now, so it can't miss an event saved by a phone whose clock is ahead.
    """
    now = db.utc_now()
    low = db.to_text(start)
    high = db.to_text(end) if end else db.to_text(now + timedelta(days=1))
    rows = conn.execute(
        _SELECT + """
        WHERE e.start_at < ? AND (e.end_at IS NULL OR e.end_at >= ?)
        ORDER BY e.start_at DESC, e.created_at DESC""",
        (high, low),
    ).fetchall()
    return {"events": [_out(r) for r in rows], "server_time": db.to_text(now)}


@router.put("/events/{event_id}")
def put_event(event_id: UUID, event: EventIn, user=Depends(current_user), conn=Depends(get_db)):
    """Create the event, or replace it if this id exists."""
    now = db.utc_now()
    start, end = _times(event, now)
    params = {
        "id": str(event_id),
        "kind": event.kind,
        "start_at": db.to_text(start),
        "end_at": db.to_text(end) if end else None,
        "details": event.details.model_dump_json(exclude_none=True),
        "note": (event.note or "").strip() or None,
        "user": user["id"],
        "now": db.to_text(now),
    }
    with conn:
        conn.execute(
            """INSERT INTO events (id, kind, start_at, end_at, details, note,
                                   created_by, created_at, updated_by, updated_at)
               VALUES (:id, :kind, :start_at, :end_at, :details, :note, :user, :now, :user, :now)
               ON CONFLICT(id) DO UPDATE SET
                   kind = excluded.kind, start_at = excluded.start_at, end_at = excluded.end_at,
                   details = excluded.details, note = excluded.note,
                   updated_by = excluded.updated_by, updated_at = excluded.updated_at""",
            params,
        )
    return _out(conn.execute(_SELECT + " WHERE e.id = ?", (params["id"],)).fetchone())


@router.delete("/events/{event_id}", status_code=204)
def delete_event(event_id: UUID, user=Depends(current_user), conn=Depends(get_db)):
    with conn:
        deleted = conn.execute("DELETE FROM events WHERE id = ?", (str(event_id),)).rowcount
    if deleted:
        log.info("%s deleted event %s", user["username"], event_id)
