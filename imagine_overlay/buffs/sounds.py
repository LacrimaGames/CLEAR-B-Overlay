"""The overlay's alert sounds: short chimes made here, so they don't depend on the Windows sound
scheme (whose default alert sounds can be very quiet, or turned off).

  low    two rising tones: a watched buff is about to run out
  ended  three falling tones: a watched buff has ended
  failed two low falling tones: a teleport couldn't happen
"""
import logging
import math
import os
import struct
import wave
import winsound

from ..storage import DATA_DIR

RATE = 44100
VOLUME = 0.45        # of full scale
NOTES = {            # (frequency in Hz, length in seconds) per note
    "low": [(880, 0.11), (1175, 0.16)],
    "ended": [(988, 0.12), (784, 0.12), (587, 0.22)],
    "failed": [(330, 0.14), (220, 0.30)],
}
FOLDER = os.path.join(DATA_DIR, "sounds")

log = logging.getLogger("sounds")


def _write(path, notes):
    frames = bytearray()
    for freq, length in notes:
        n = int(RATE * length)
        fade = int(RATE * 0.012)              # short fades, so the notes don't click
        for i in range(n):
            env = min(1.0, i / fade, (n - i) / fade)
            # a soft bell: the tone plus a little of its octave, dying away
            v = math.sin(2 * math.pi * freq * i / RATE) + 0.25 * math.sin(4 * math.pi * freq * i / RATE)
            v *= env * math.exp(-2.5 * i / n) * VOLUME / 1.25
            frames += struct.pack("<h", int(v * 32767))
        frames += b"\0\0" * int(RATE * 0.03)  # a breath between notes
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(frames))


def path(kind):
    """The WAV file for `kind`, made the first time it's needed."""
    p = os.path.join(FOLDER, f"{kind}.wav")
    if not os.path.isfile(p):
        os.makedirs(FOLDER, exist_ok=True)
        _write(p, NOTES[kind])
    return p


def _remote(file):
    """Whether `file` is on another computer (\\\\server\\share\\...). Opening one makes Windows
    contact that server, which can hand it the user's login hash: only local files are used."""
    return os.path.normpath(file).startswith(("\\\\", "//"))


def check(file):
    """Why `file` can't be used as an alert sound, or None if it can."""
    if _remote(file):
        return "it is on a network share; copy it to this PC first"
    if not os.path.isfile(file):
        return "the file doesn't exist"
    if os.path.getsize(file) > 10_000_000:
        return "the file is over 10 MB; alerts should be short"
    try:
        with wave.open(file, "rb") as w:
            if w.getnframes() / w.getframerate() > 15:
                return "the sound is over 15 seconds long; alerts should be short"
    except (wave.Error, EOFError, OSError) as e:
        return f"it isn't a WAV sound Windows can play ({e})"
    return None


def play(kind, custom=""):
    """Play `kind` ("low", "ended" or "failed") without waiting for it to finish: the user's own `custom`
    .wav file if one is set and still there, else the built-in chime."""
    file = custom if custom and not _remote(custom) and os.path.isfile(custom) else path(kind)
    try:
        winsound.PlaySound(file, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except Exception as e:
        log.warning("can't play the %s sound (%s): %s", kind, file, e)
