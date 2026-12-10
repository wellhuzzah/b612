"""Illustrations for the app, from the art folder (BABYLOG_ART_DIR, default <project>\\art).

They are served only to signed-in phones, never as public files, and the folder is not in git.
Name a file after its slot: hero.jpg (top of the home screen), feed.png, sleep.png, diaper.png
(the header of each sheet), summary.jpg (top of the Summary tab), settings.jpg (the Settings
sheet), empty.png (beside "nothing logged"). PNG, JPEG or WebP. A slot with no file shows the app's own drawing.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from typing import Literal

from app.deps import current_user

router = APIRouter(tags=["art"])

SLOTS = ("hero", "feed", "sleep", "diaper", "summary", "settings", "empty")
TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


def _find(art_dir, slot):
    for ext in TYPES:
        path = art_dir / f"{slot}{ext}"
        if path.is_file():
            return path
    return None


@router.get("/art")
def list_art(request: Request, user=Depends(current_user)):
    """The slots that have an image, with a version in the URL so a replaced file shows at once."""
    art_dir = request.app.state.settings.art_dir
    out = {}
    for slot in SLOTS:
        path = _find(art_dir, slot)
        if path:
            out[slot] = f"/api/art/{slot}?v={int(path.stat().st_mtime)}"
    return out


@router.get("/art/{slot}")
def get_art(slot: Literal["hero", "feed", "sleep", "diaper", "summary", "settings", "empty"], request: Request, user=Depends(current_user)):
    path = _find(request.app.state.settings.art_dir, slot)
    if path is None:
        raise HTTPException(404, "No image for that slot")
    return FileResponse(
        path,
        media_type=TYPES[path.suffix.lower()],
        # the phone may keep it a week, but only in its own cache, never a shared one
        headers={"Cache-Control": "private, max-age=604800"},
    )
