"""Load IMAGINATION's bot bundle and expose its modules.

The bundle (a Nuitka-compiled .pyd that IMAGINATION downloads) holds the reverse-engineered
memory map of ImagineClient.exe and the checked mouse/keyboard input. It is loaded the way
IMAGINATION's own worker loads it, and only after the same check IMAGINATION makes: the file
must be the one its catalog (resources/bots.json) names, by SHA-256. It needs Python 3.14, the
version it was built for.

Loading the bundle runs IMAGINATION's code in this process, so this program is exactly as
trustworthy as the IMAGINATION install it uses.

This is an undocumented internal API: a bundle update or a game client patch can change or
break it. memory.Memory refuses to attach to a client build it doesn't know.
"""
import hashlib
import importlib.util
import json
import os
import sys

APP_NAME = "IMAGINE Overlay"
PYTHON = (3, 14)
API_VERSION = 1

if sys.version_info[:2] != PYTHON:
    raise RuntimeError(f"needs Python {PYTHON[0]}.{PYTHON[1]} (the IMAGINATION bundle is built for it), "
                       f"not {sys.version_info[0]}.{sys.version_info[1]}")

# IMAGINATION's user directory: its own override, else %LOCALAPPDATA%\IMAGINATION.
IMAGINATION_DIR = os.environ.get("IMAGINATION_USER_DIRECTORY") or os.path.join(
    os.environ["LOCALAPPDATA"], "IMAGINATION")
RESOURCES = os.path.join(IMAGINATION_DIR, "resources")

# Where this program keeps its own settings and log.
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


def _bundle_path():
    """The bundle IMAGINATION's catalog names, checked against its SHA-256."""
    catalog = os.path.join(RESOURCES, "bots.json")
    try:
        with open(catalog, encoding="utf-8") as f:
            sha256 = json.load(f)["bundle"]
    except FileNotFoundError:
        raise RuntimeError("IMAGINATION's bot bundle is not installed; run IMAGINATION once") from None
    except (ValueError, KeyError, TypeError) as e:
        raise RuntimeError(f"can't read IMAGINATION's catalog {catalog}: {e}") from None
    if not (isinstance(sha256, str) and len(sha256) == 64 and all(c in "0123456789abcdef" for c in sha256)):
        raise RuntimeError(f"IMAGINATION's catalog {catalog} names no valid bundle")
    path = os.path.join(RESOURCES, "bundles", sha256 + ".pyd")
    try:
        with open(path, "rb") as f:
            actual = hashlib.sha256(f.read()).hexdigest()
    except FileNotFoundError:
        raise RuntimeError("the bot bundle IMAGINATION names is not installed; run IMAGINATION once") from None
    if actual != sha256:
        raise RuntimeError(f"{path} does not match IMAGINATION's catalog (sha256 {actual}); not loading it")
    return path


def _load():
    if "bundle" not in sys.modules:
        spec = importlib.util.spec_from_file_location("bundle", _bundle_path())
        module = importlib.util.module_from_spec(spec)
        sys.modules["bundle"] = module
        spec.loader.exec_module(module)
    return sys.modules["bundle"]


bundle = _load()
memory = sys.modules["memory"]      # Memory(pid), client_pids()
reads = sys.modules["reads"]        # Reads(memory): game state readers
input_ = sys.modules["input"]       # Gui(memory), Input(memory): checked clicks
game = sys.modules["game"]          # Game(pid): high-level actions
routines = sys.modules["routines"]  # macca_held, item_name, ...

if bundle.API_VERSION != API_VERSION:
    raise RuntimeError(f"IMAGINATION's bundle has API version {bundle.API_VERSION}; "
                       f"this program was written for {API_VERSION}")
