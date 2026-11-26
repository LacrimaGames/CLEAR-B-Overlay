"""Where the app keeps its own files (%LOCALAPPDATA%\\CLEAR-B Overlay), the files it ships with
(assets/), and safe writing."""
import os
import sys

from . import APP_NAME

DATA_DIR = os.path.join(os.environ["LOCALAPPDATA"], APP_NAME)
OLD_DATA_DIR = os.path.join(os.environ["LOCALAPPDATA"], "IMAGINE Overlay")   # before the rename
# The built program unpacks its files to sys._MEIPASS; from source they are in the project.
ASSETS = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                      "assets")


def asset(name):
    return os.path.join(ASSETS, name)


def move_old_data():
    """The app was called IMAGINE Overlay: its settings, durations and history move along once,
    as long as the new folder has no settings of its own yet (it may already hold a file or two,
    e.g. the chimes)."""
    if not os.path.isdir(OLD_DATA_DIR) or os.path.exists(os.path.join(DATA_DIR, "settings.json")):
        return
    try:
        if not os.path.exists(DATA_DIR):
            os.rename(OLD_DATA_DIR, DATA_DIR)
            return
        for name in os.listdir(OLD_DATA_DIR):
            if not os.path.exists(os.path.join(DATA_DIR, name)):
                os.rename(os.path.join(OLD_DATA_DIR, name), os.path.join(DATA_DIR, name))
    except OSError:
        pass                # in use: whatever didn't move stays, and the app starts without it


def atomic_write(path, text):
    """Write `text` to `path` through a temporary file, so a crash or power cut mid-write never
    leaves `path` half written (the old file stays until the new one is complete)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)
