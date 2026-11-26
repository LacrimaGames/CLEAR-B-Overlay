"""Where the app keeps its own files (%LOCALAPPDATA%\\IMAGINE Overlay), and safe writing."""
import os

from . import APP_NAME

DATA_DIR = os.path.join(os.environ["LOCALAPPDATA"], APP_NAME)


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
