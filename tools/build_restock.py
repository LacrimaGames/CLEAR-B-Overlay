"""Build CLEAR-B Restock (a separate program) with PyInstaller.

    py -3.14 tools/build_restock.py

Makes dist/CLEAR-B Restock/CLEAR-B Restock.exe (one folder; start the .exe), and its zip beside it.
CLEARB_DIST puts it in another folder (as for the overlay's build)."""
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from build_exe import BUILD, BUNDLE_NEEDS, DIST, VERSION_INFO           # noqa: E402
from imagine_overlay.restock import APP_NAME, __version__             # noqa: E402
from imagine_overlay.storage import asset                             # noqa: E402


def main():
    if sys.version_info[:2] != (3, 14):
        raise SystemExit("build with Python 3.14 (IMAGINATION's bundle needs it): py -3.14 tools/build_restock.py")
    os.makedirs(BUILD, exist_ok=True)
    icon = asset("clear-b.ico")
    numbers = tuple(int(p) for p in __version__.split("-")[0].split(".")) + (0,)
    version_file = os.path.join(BUILD, "restock_version_info.txt")
    with open(version_file, "w", encoding="utf-8") as f:
        f.write(VERSION_INFO.format(v=numbers, name=APP_NAME, version=__version__))
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onedir",
                    "--name", APP_NAME, "--icon", icon, "--version-file", version_file,
                    "--add-data", f"{icon};assets",
                    "--distpath", DIST, "--workpath", os.path.join(BUILD, "work-restock"), "--specpath", BUILD,
                    *(f"--hidden-import={m}" for m in BUNDLE_NEEDS),
                    os.path.join(ROOT, "restock.pyw")], check=True)
    folder = os.path.join(DIST, APP_NAME)
    shutil.copy(os.path.join(ROOT, "LICENSE"), os.path.join(folder, "LICENSE.txt"))
    zip_path = os.path.join(DIST, f"{APP_NAME.replace(' ', '-')}-{__version__}-windows.zip")
    if os.path.exists(zip_path):
        os.remove(zip_path)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for base, _, files in os.walk(folder):
            for name in files:
                full = os.path.join(base, name)
                z.write(full, os.path.relpath(full, DIST))
    print(f"\nBuilt {os.path.join(folder, APP_NAME + '.exe')}\nZip:  {zip_path}")
    shutil.rmtree(os.path.join(BUILD, "work-restock"), ignore_errors=True)


if __name__ == "__main__":
    main()
