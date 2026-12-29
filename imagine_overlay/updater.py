r"""Update check: is there a newer release on GitHub, and if the user agrees, install it.

Releases are published at https://github.com/<REPO>/releases with a tag like v1.2.3 and a zip
of the built program named "CLEAR-B-Overlay-<version>-windows.zip". The check reads GitHub's
public API (no account or key needed), and nothing is downloaded unless the user says so.

Safety:
  - only HTTPS, and only to GitHub's own hosts (redirects too);
  - the zip is installed only if its SHA-256 matches the checksum GitHub publishes for it
    (the asset's "digest"), or a "<zip name>.sha256" file in the same release; a release
    without a checksum is never installed;
  - nothing in the zip may unpack outside the update folder, or unpack to more than 1 GB;
  - the old program is replaced only after it has closed, by a small script that then starts
    the new one.

Running from source (not the built .exe), the app only offers to open the release page.
"""
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass

from . import APP_NAME, REPO, __version__

log = logging.getLogger("updater")

API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
ASSET_SUFFIX = "-windows.zip"
ALLOWED_HOSTS = ("api.github.com", "github.com", "objects.githubusercontent.com",
                 "release-assets.githubusercontent.com")
TIMEOUT = 15
MOST_BYTES = 300_000_000           # the download
MOST_UNPACKED = 1_000_000_000      # what it unpacks to


class UpdateError(Exception):
    """An update can't go ahead; the message says why."""


@dataclass
class Release:
    version: str
    notes: str
    page: str
    asset_name: str | None = None
    asset_url: str | None = None
    asset_size: int = 0
    sha256: str | None = None      # from GitHub's asset digest, if it gave one
    checksum_url: str | None = None


def version_key(text):
    """A sortable key for "1.2.3", "v1.2.3" or "1.2.3-beta.1" (a pre-release sorts before its
    release), or None if `text` isn't such a version."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?", text.strip())
    if not m:
        return None
    pre = m.group(4)
    pre_key = (1,) if pre is None else (0, *((0, int(p)) if p.isdigit() else (1, p) for p in pre.split(".")))
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), pre_key)


def frozen():
    """Whether this is the built program (.exe), which can replace itself."""
    return bool(getattr(sys, "frozen", False))


def _check_url(url):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise UpdateError(f"refusing to download from {parts.scheme}://{parts.hostname}")


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    """A download link redirects to GitHub's file servers: every step must pass the check too."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_CheckedRedirects)


def _open(url):
    _check_url(url)
    request = urllib.request.Request(url, headers={
        "User-Agent": f"{APP_NAME.replace(' ', '-')}/{__version__}",
        "Accept": "application/vnd.github+json"})
    return _opener.open(request, timeout=TIMEOUT)


def latest():
    """The latest published release, or None if there is none (or the repository doesn't
    exist yet). Raises UpdateError if GitHub can't be reached."""
    try:
        with _open(API_LATEST) as response:
            data = json.load(response)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise UpdateError(f"GitHub returned error {e.code}") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise UpdateError(f"could not reach GitHub: {e}") from None
    tag = str(data.get("tag_name", ""))
    if version_key(tag) is None:
        return None
    release = Release(version=tag.lstrip("v"), notes=str(data.get("body") or ""),
                      page=safe_page(data.get("html_url")))
    assets = {a.get("name"): a for a in data.get("assets", []) if isinstance(a, dict)}
    for name, asset in assets.items():
        if isinstance(name, str) and name.endswith(ASSET_SUFFIX):
            release.asset_name, release.asset_url = name, asset.get("browser_download_url")
            release.asset_size = int(asset.get("size") or 0)
            digest = str(asset.get("digest") or "")
            if digest.startswith("sha256:") and re.fullmatch(r"[0-9a-f]{64}", digest[7:]):
                release.sha256 = digest[7:]
            checksum = assets.get(name + ".sha256")
            if checksum:
                release.checksum_url = checksum.get("browser_download_url")
            break
    return release


def safe_page(url):
    """`url` if it is a page of this program's releases on GitHub, else the releases page: the
    app opens it in the browser, so it is never anything else."""
    url = str(url or "")
    parts = urllib.parse.urlsplit(url)
    if parts.scheme == "https" and parts.hostname == "github.com" and parts.path.startswith(f"/{REPO}/releases"):
        return url
    return RELEASES_PAGE


TEMP_PREFIX = "clear-b-overlay-update-"


def clean_old_downloads():
    """Remove the folders earlier updates downloaded into (about 30 MB each): once the new
    version runs, they are no longer needed."""
    import shutil
    root = tempfile.gettempdir()
    try:
        names = os.listdir(root)
    except OSError:
        return
    for name in names:
        path = os.path.join(root, name)
        if name.startswith(TEMP_PREFIX) and os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
            log.info("removed an old update download: %s", name)


# The release notes are written in GitHub's markdown. The update window shows them formatted:
# **bold**, *italic*, `code`, "- " bullets and # headings, without the marks.
_INLINE = re.compile(r"\*\*(?P<bold>.+?)\*\*|`(?P<code>[^`]+)`|(?<![\w*])\*(?P<italic>[^*\s](?:[^*]*?[^*\s])?)\*(?![\w*])")
_BULLET = re.compile(r"^\s*[-*+]\s+(.*)$")
_HEADING = re.compile(r"^\s*#{1,6}\s+(.*?)\s*#*\s*$")
_NUMBERED = re.compile(r"^\s*\d+[.)]\s")
WRAPPED = 60          # a line of the notes this long goes on in the next one: the changelog wraps its lines


def _inline(text, tags):
    runs, at = [], 0
    for m in _INLINE.finditer(text):
        if m.start() > at:
            runs.append((text[at:m.start()], tags))
        kind = m.lastgroup
        runs.append((m.group(kind), tags + (kind,)))
        at = m.end()
    if at < len(text):
        runs.append((text[at:], tags))
    return runs


def _whole_lines(paragraph):
    """The lines of a paragraph, with the ones the changelog wrapped in the middle of a sentence joined
    again: a line with an indent goes on with the line above it, and so does any line after a long one.
    Bullets, numbered points, headings and short lines of their own stay lines."""
    lines, before = [], ""
    for line in paragraph.split("\n"):
        own = _BULLET.match(line) or _HEADING.match(line) or _NUMBERED.match(line)
        if lines and not own and not _HEADING.match(before) and (line[:1].isspace() or len(before) >= WRAPPED):
            lines[-1] = f"{lines[-1].rstrip()} {line.strip()}"
        else:
            lines.append(line)
        before = line
    return lines


def note_runs(notes):
    """[(text, tags)] of release notes for the update window: tags from "bold", "italic", "code",
    "bullet", "heading". A paragraph starting with "Download" (how to install it by hand, meant
    for the release page) is left out: the window has its own Update now."""
    paragraphs = re.split(r"\n\s*\n", (notes or "").replace("\r\n", "\n").strip())
    kept = [p for p in paragraphs if p.strip() and not p.lstrip().startswith("Download")]
    runs = []
    for i, paragraph in enumerate(kept):
        if i:
            runs.append(("\n", ()))
        for line in _whole_lines(paragraph):
            heading, bullet = _HEADING.match(line), _BULLET.match(line)
            if heading:
                runs += _inline(heading.group(1), ("heading",))
            elif bullet:
                runs.append(("•  ", ("bullet",)))
                runs += _inline(bullet.group(1), ("bullet",))
            else:
                runs += _inline(line.strip(), ())
            runs.append(("\n", ()))
    return runs


def is_newer(release, current=__version__):
    return release is not None and version_key(release.version) > version_key(current)


def download(release, progress=None):
    """Download the release's zip to a temporary folder and check its SHA-256; return its path."""
    if not release.asset_url:
        raise UpdateError("this release has no Windows download")
    expected = release.sha256
    if not expected and release.checksum_url:
        with _open(release.checksum_url) as response:
            text = response.read(1000).decode("ascii", "replace")
        m = re.search(r"\b([0-9a-fA-F]{64})\b", text)
        expected = m.group(1).lower() if m else None
    if not expected:
        raise UpdateError("this release has no checksum, so the download could not be verified")
    folder = tempfile.mkdtemp(prefix=TEMP_PREFIX)
    path = os.path.join(folder, "update.zip")
    sha, done = hashlib.sha256(), 0
    with _open(release.asset_url) as response, open(path, "wb") as f:
        while chunk := response.read(256 * 1024):
            done += len(chunk)
            if done > MOST_BYTES:
                raise UpdateError("the download is far larger than expected")
            sha.update(chunk)
            f.write(chunk)
            if progress:
                progress(done, release.asset_size)
    if sha.hexdigest() != expected:
        raise UpdateError("the download is damaged and was not installed")
    return path


def _extract(zip_path, into):
    """Unpack `zip_path` into `into`, refusing any entry that would land outside it."""
    root = os.path.realpath(into)
    with zipfile.ZipFile(zip_path) as z:
        if sum(i.file_size for i in z.infolist()) > MOST_UNPACKED:
            raise UpdateError("the download would unpack to far more than expected")
        for name in z.namelist():
            target = os.path.realpath(os.path.join(root, name))
            try:
                inside = os.path.commonpath([root, target]) == root
            except ValueError:              # another drive
                inside = False
            if not inside:
                raise UpdateError(f"the download contains an unsafe path: {name}")
        z.extractall(root)
    entries = os.listdir(root)       # the zip may hold the program in one top folder
    if len(entries) == 1 and os.path.isdir(os.path.join(root, entries[0])):
        return os.path.join(root, entries[0])
    return root


def install(zip_path):
    """Unpack the update and start a script that, once this program has closed, copies it over
    this program's folder and starts it again. The caller must quit right after."""
    if not frozen():
        raise UpdateError("only the built program can update itself")
    app_dir = os.path.dirname(sys.executable)
    staged = _extract(zip_path, os.path.join(os.path.dirname(zip_path), "new"))
    exe = os.path.join(app_dir, os.path.basename(sys.executable))
    if not os.path.isfile(os.path.join(staged, os.path.basename(sys.executable))):
        raise UpdateError("the download does not contain the app")
    q = lambda p: '"' + p.replace("%", "%%") + '"'
    script = os.path.join(os.path.dirname(zip_path), "update.cmd")
    with open(script, "w", encoding="utf-8") as f:
        f.write("@echo off\r\nchcp 65001 >nul\r\n"      # the paths are UTF-8, like this file
                f":wait\r\ntasklist /FI \"PID eq {os.getpid()}\" | find \"{os.getpid()}\" >nul && "
                "(timeout /t 1 /nobreak >nul & goto wait)\r\n"
                f"robocopy {q(staged)} {q(app_dir)} /E /R:3 /W:1 /NFL /NDL /NJH /NJS /NP >nul\r\n"
                f"start \"\" {q(exe)}\r\n")
    subprocess.Popen(["cmd", "/c", script], creationflags=subprocess.CREATE_NO_WINDOW,
                     close_fds=True)
    log.info("update staged in %s; restarting", staged)
