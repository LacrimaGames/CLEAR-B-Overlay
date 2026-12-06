"""The route pictures players made for some dungeons (assets/guides/routes.json, the pictures in
assets/guides/routes): the Dungeon Guide's Routes tab. Each picture has a caption and who made it
("by"), shown with it; a click on one opens it big (viewer.py).

  {"dungeons": [{"dungeon": "Nakano Underground Ruins (Gold)",
                 "pictures": [{"file": "nakano_gold_01.png", "caption": "...", "by": "..."}]}]}
"""
import json
import logging
import os

from ..storage import asset

log = logging.getLogger("guides")

ROUTES_PATH = asset(os.path.join("guides", "routes.json"))
FOLDER = asset(os.path.join("guides", "routes"))

_cache = {}


def load(path=None):
    """{dungeon name, lower case: [picture]} (read once)."""
    path = path or ROUTES_PATH
    if path not in _cache:
        out = {}
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for entry in data.get("dungeons") or ():
                pictures = [p for p in entry.get("pictures") or ()
                            if isinstance(p, dict) and isinstance(p.get("file"), str)
                            and os.path.basename(p["file"]) == p["file"] and p["file"].lower().endswith(".png")]
                if entry.get("dungeon") and pictures:
                    out[str(entry["dungeon"]).strip().lower()] = pictures
        except (OSError, ValueError, AttributeError) as e:
            log.warning("routes.json not read: %s", e)
        _cache[path] = out
    return _cache[path]


def pictures_for(dungeon, path=None, folder=None):
    """[{"file" (its full path), "caption", "by"}] of the dungeon named `dungeon`, those whose file
    is there."""
    folder = folder or FOLDER
    out = []
    for p in load(path).get(str(dungeon or "").strip().lower(), ()):
        full = os.path.join(folder, p["file"])
        if os.path.isfile(full):
            out.append({"file": full, "caption": str(p.get("caption") or ""), "by": str(p.get("by") or "")})
    return out
