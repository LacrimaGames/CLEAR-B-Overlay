"""Build the Windows program with PyInstaller, and the zip to attach to a GitHub release.

    py -3.14 -m pip install pyinstaller      (once)
    py -3.14 tools/build_exe.py

Makes:
    dist/CLEAR-B Overlay/CLEAR-B Overlay.exe          the program (one folder; start the .exe)
    dist/CLEAR-B-Overlay-<version>-windows.zip        that folder, zipped, for the release
    dist/CLEAR-B-Overlay-<version>-windows.zip.sha256 its SHA-256, for checking the download

Attach both the zip and the .sha256 to the release (tag v<version>); the update check finds the
zip by its name, and won't install it without a checksum.

A test build (CLEARB_DIST: another folder than dist) can show the "This is new:" tour once more, to who has
seen it in an earlier test build: CLEARB_TOUR=<any name>, a new one each time.

IMAGINATION's bundle is loaded at run time from IMAGINATION's install, so PyInstaller can't see
which standard-library modules it imports: they are listed here (BUNDLE_NEEDS).
"""
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from imagine_overlay import APP_NAME, __version__      # noqa: E402
from imagine_overlay.storage import asset            # noqa: E402
from imagine_overlay.whatsnew import AGAIN_FILE      # noqa: E402

BUILD = os.path.join(ROOT, "build")
DIST = os.environ.get("CLEARB_DIST") or os.path.join(ROOT, "dist")     # another folder, if dist is in use
# What IMAGINATION's bundle imports (measured by loading it and using it), plus standard
# modules it may load later in code paths that weren't exercised.
BUNDLE_NEEDS = [
    "__future__", "annotationlib", "ast", "atexit", "base64", "binascii", "codeop", "collections",
    "contextlib", "copy", "copyreg", "ctypes", "ctypes.wintypes", "dataclasses", "difflib", "dis",
    "enum", "functools", "hashlib", "heapq", "importlib", "importlib.util", "inspect", "io",
    "itertools", "json", "keyword", "logging", "math", "opcode", "operator", "re", "reprlib",
    "string", "struct", "sysconfig", "textwrap", "threading", "token", "tokenize", "traceback",
    "types", "typing", "warnings", "weakref", "zlib", "encodings.cp932", "encodings.shift_jis",
    # possibly used later by the bundle
    "bisect", "calendar", "datetime", "decimal", "fractions", "glob", "fnmatch", "numbers",
    "pathlib", "pickle", "pprint", "queue", "random", "shutil", "statistics", "subprocess",
    "tempfile", "time", "unicodedata", "urllib.request", "uuid", "zipfile",
]

VERSION_INFO = """VSVersionInfo(
  ffi=FixedFileInfo(filevers={v}, prodvers={v}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1,
                    subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
      StringStruct('ProductName', '{name}'), StringStruct('FileDescription', '{name}'),
      StringStruct('FileVersion', '{version}'), StringStruct('ProductVersion', '{version}'),
      StringStruct('OriginalFilename', '{name}.exe'), StringStruct('InternalName', '{name}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
"""


def show_tour(folder, name, dist=None):
    """Make the test build in `folder` play the newest tour once (whatsnew.again): `name` tells it from others.
    Never a release's."""
    if os.path.normcase(os.path.abspath(dist or DIST)) == os.path.normcase(os.path.join(ROOT, "dist")):
        raise SystemExit("CLEARB_TOUR is for test builds only: set CLEARB_DIST to another folder than dist")
    path = os.path.join(folder, "_internal", "assets", AGAIN_FILE)
    with open(path, "w", encoding="utf-8") as f:
        f.write(name)
    return path


def main():
    if sys.version_info[:2] != (3, 14):
        raise SystemExit("build with Python 3.14 (IMAGINATION's bundle needs it): py -3.14 tools/build_exe.py")
    os.makedirs(BUILD, exist_ok=True)
    icon = asset("clear-b.ico")
    numbers = tuple(int(p) for p in __version__.split("-")[0].split(".")) + (0,)
    version_file = os.path.join(BUILD, "version_info.txt")
    with open(version_file, "w", encoding="utf-8") as f:
        f.write(VERSION_INFO.format(v=numbers, name=APP_NAME, version=__version__))

    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onedir",
                    "--name", APP_NAME, "--icon", icon, "--version-file", version_file,
                    "--add-data", f"{icon};assets",
                    "--add-data", f"{asset('item-button.png')};assets",     # the game's ITEM button (a hint)
                    "--collect-data", "certifi",      # its certificate list (tls.py: HTTPS on outdated Windows)
                    "--hidden-import=certifi",
                    "--add-data", f"{asset('places')};assets/places",        # the teleporter's pictures
                    "--add-data", f"{asset('maps')};assets/maps",            # the zones' maps (stall map)
                    "--add-data", f"{asset('guides')};assets/guides",        # the Dungeon Guide's guides
                    "--add-data", f"{asset('megaten')};assets/megaten",      # BABEL's dungeon, quest and Digitalize data (MIT)
                    "--add-data", f"{asset('items')};assets/items",          # the Item Lookup's data (DataTickets sheet)
                    "--add-data", f"{asset('marker')};assets/marker",        # the Target Marker's preview: two painted scenes
                    "--add-data", f"{asset('lang')};assets/lang",            # the translations (i18n.py)
                    "--distpath", DIST, "--workpath", os.path.join(BUILD, "work"), "--specpath", BUILD,
                    *(f"--hidden-import={m}" for m in BUNDLE_NEEDS),
                    os.path.join(ROOT, "run.pyw")], check=True)

    folder = os.path.join(DIST, APP_NAME)
    shutil.copy(os.path.join(ROOT, "LICENSE"), os.path.join(folder, "LICENSE.txt"))   # MIT: ship the notice
    if os.environ.get("CLEARB_TOUR"):
        show_tour(folder, os.environ["CLEARB_TOUR"])
    zip_path =os.path.join(DIST, f"{APP_NAME.replace(' ', '-')}-{__version__}-windows.zip")
    if os.path.exists(zip_path):
        os.remove(zip_path)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for base, _, files in os.walk(folder):
            for name in files:
                full = os.path.join(base, name)
                z.write(full, os.path.relpath(full, DIST))      # keeps the "CLEAR-B Overlay/" folder
    digest = hashlib.sha256(open(zip_path, "rb").read()).hexdigest()
    with open(zip_path + ".sha256", "w", encoding="ascii") as f:
        f.write(f"{digest}  {os.path.basename(zip_path)}\n")
    size = os.path.getsize(zip_path) / 1e6
    print(f"\nBuilt {folder}\\{APP_NAME}.exe\nZip:  {zip_path} ({size:.1f} MB)\nSHA-256: {digest}")
    shutil.rmtree(os.path.join(BUILD, "work"), ignore_errors=True)


if __name__ == "__main__":
    main()
