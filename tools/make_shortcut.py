"""Create a shortcut that starts CLEAR-B Overlay from source, without a console window.
(The built .exe doesn't need one.)

    py -3.14 tools/make_shortcut.py             (shortcut in the project folder)
    py -3.14 tools/make_shortcut.py --desktop   (shortcut on the desktop)

Double-clicking run.pyw only works if .pyw files are linked to Python, which a Python
install doesn't always do; the shortcut points at this Python's pythonw.exe directly.
"""
import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # the project folder

# The paths go to PowerShell as environment variables, never pasted into the command, so a
# folder name with quotes or other special characters can't change what it runs.
SCRIPT = r"""
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK_PATH)
$s.TargetPath = $env:LNK_TARGET
$s.Arguments = '"' + $env:LNK_SCRIPT + '"'
$s.WorkingDirectory = $env:LNK_DIR
$s.IconLocation = $env:LNK_ICON
$s.Description = 'CLEAR-B Overlay'
$s.Save()
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--desktop", action="store_true", help="put the shortcut on the desktop")
    args = ap.parse_args()

    if sys.version_info[:2] != (3, 14):
        raise SystemExit("run this with Python 3.14: py -3.14 tools/make_shortcut.py")
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.isfile(pythonw):
        raise SystemExit(f"no pythonw.exe next to {sys.executable}")
    folder = os.path.join(os.environ["USERPROFILE"], "Desktop") if args.desktop else ROOT
    link = os.path.join(folder, "CLEAR-B Overlay.lnk")
    env = dict(os.environ, LNK_PATH=link, LNK_TARGET=pythonw,
               LNK_SCRIPT=os.path.join(ROOT, "run.pyw"), LNK_DIR=ROOT,
               LNK_ICON=os.path.join(ROOT, "assets", "clear-b.ico"))
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", SCRIPT], env=env, check=True)
    print(f"Created {link}")


if __name__ == "__main__":
    main()
