"""The overlay's alert sounds: short chimes made here, so they don't depend on the Windows sound
scheme (whose default alert sounds can be very quiet, or turned off).

  low    two rising tones: a watched buff is about to run out
  ended  three falling tones: a watched buff has ended
  failed two low falling tones: a teleport couldn't happen
  alarm  five fast high tones: a dangerous cast has begun (callouts.py)
  spawn  three rising tones: an enemy you wait for has appeared (callouts.py)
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
    "alarm": [(1319, 0.09), (988, 0.09), (1319, 0.09), (988, 0.09), (1319, 0.2)],
    "spawn": [(659, 0.11), (880, 0.11), (1319, 0.24)],
    "wish": [(784, 0.09), (988, 0.09), (1175, 0.09), (1568, 0.26)],      # the wishlist: one is on sale
    "down": [(1568, 0.07), (1175, 0.07), (1568, 0.07), (1175, 0.22)],    # a party member died (party_down.py)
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
        return "the file does not exist"
    if os.path.getsize(file) > 10_000_000:
        return "The file exceeds 10 MB. Alert sounds should be short."
    try:
        with wave.open(file, "rb") as w:
            if w.getnframes() / w.getframerate() > 15:
                return "The sound is longer than 15 seconds. Alert sounds should be short."
    except (wave.Error, EOFError, OSError) as e:
        log.info("sound %s can't be used: %s", file, e)
        return "this is not a WAV file that Windows can play"
    return None


COUNTDOWN_FROM = 5      # a buff's own sound counts down its last seconds: 1 play at 5 left, 2 at 4 ...


def countdown(left):
    """(plays, milliseconds apart) for the second a buff is in, `left` seconds before it ends: 5 left
    plays once, 4 twice 500 ms apart, 3 three times 333 ms apart, 2 four times, 1 five times 200 ms
    apart; None outside the last 5 seconds."""
    import math
    second = math.ceil(left)
    if not 1 <= second <= COUNTDOWN_FROM:
        return None
    plays = COUNTDOWN_FROM + 1 - second
    return plays, 1000 // plays


# "Use Windows' sounds instead of the app's chimes" (Buffs tab, Sounds; for all characters): one of
# Windows' own sounds for each kind (picked from the list Windows' Sound settings have), played by
# its name ("SystemAsterisk", "Notification.Reminder"...).
WINDOWS = {"on": False, "low": "SystemAsterisk", "ended": "SystemExclamation"}
MUTED = {"on": False}      # "Mute all of the app's sounds" (Buffs tab, Sounds; the mute hotkey)
WINDOWS_SOUNDS = {"low": "SystemAsterisk", "ended": "SystemExclamation", "failed": "SystemHand",
                  "alarm": "SystemHand", "spawn": "SystemExclamation", "wish": "SystemAsterisk", "down": "SystemHand"}
_listed = []
_found = []            # [whether the system listed any sounds of its own] (Wine on Linux: none)


def system_sounds_available():
    """Whether the system has sounds of its own to pick from (Windows does; Wine, which runs the
    game and the app on Linux, has no list of them: the app's chimes play there instead)."""
    windows_sounds()
    return _found[0]


def windows_sounds():
    """[(name as Windows' Sound settings show it, its event name)] of the sounds set on this PC,
    by name: the events of the default scheme that have a sound file."""
    if _listed:
        return _listed[0]
    out = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"AppEvents\Schemes\Apps\.Default") as events:
            i = 0
            while True:
                try:
                    event = winreg.EnumKey(events, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(events, event + r"\.Current") as current:
                        if not winreg.QueryValue(current, None):
                            continue
                except OSError:
                    continue
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "AppEvents\\EventLabels\\" + event) as label:
                        name = winreg.QueryValue(label, None)
                except OSError:
                    name = ""
                if not name or name.startswith("@"):            # (a pointer into a DLL: its key instead)
                    name = event.replace("Notification.", "").replace("System", "")
                out.append((name, event))
    except Exception as e:
        log.warning("can't list Windows' sounds: %s", e)
    _found.append(bool(out))
    out.sort(key=lambda p: p[0].lower())
    for kind, event in (("low", "SystemAsterisk"), ("ended", "SystemExclamation")):
        if not any(e == event for _, e in out):
            out.append((event.replace("System", ""), event))
    _listed.append(out)
    return out


def play_windows(event):
    """One of Windows' sounds, by its event name."""
    if MUTED["on"]:
        return
    if not system_sounds_available():
        play("low")
        return
    try:      # (SND_NODEFAULT: a sound the system doesn't have fails, rather than playing nothing)
        winsound.PlaySound(event, winsound.SND_ALIAS | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except Exception as e:
        log.warning("can't play Windows' %s sound: %s", event, e)


def play(kind, custom="", even_muted=False):
    """Play `kind` ("low", "ended", "failed", "alarm", "spawn", "wish" or "down") without waiting for it to finish: the user's own `custom`
    .wav file if one is set and still there, else the built-in chime. `even_muted`: also while the
    app's sounds are muted (the callouts: they have a switch of their own)."""
    if MUTED["on"] and not even_muted:
        return
    if not (custom and not _remote(custom) and os.path.isfile(custom)) and WINDOWS["on"] and \
            system_sounds_available():
        try:      # (SND_NODEFAULT: one the system doesn't have fails, and the chime plays instead)
            winsound.PlaySound(WINDOWS.get(kind) or WINDOWS_SOUNDS.get(kind, "SystemAsterisk"),
                               winsound.SND_ALIAS | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            return
        except Exception as e:
            log.warning("can't play the system's %s sound: %s; the chime instead", kind, e)
    file = custom if custom and not _remote(custom) and os.path.isfile(custom) else path(kind)
    try:
        winsound.PlaySound(file, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except Exception as e:
        log.warning("can't play the %s sound (%s): %s", kind, file, e)
