"""Resolve approved local thumbnails by vehicle and source URL, independent of sales rank."""
import hashlib
import json
from pathlib import Path

PHOTO_DIR = Path(__file__).resolve().parent / "assets" / "verified-cars"

def photo_name(vehicle):
    fields = [vehicle.get(k) for k in ("brand", "model", "image_url")]
    if not all(isinstance(s, str) and s.strip() for s in fields):
        return None
    encoded = json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest() + ".png"

def verified_photo(vehicle):
    if vehicle.get("image_review_status") != "approved":
        return None
    name = photo_name(vehicle)
    if not name:
        return None
    path = PHOTO_DIR / name
    if path.is_file() and not path.is_symlink() and path.resolve().parent == PHOTO_DIR.resolve():
        return path
    return None
