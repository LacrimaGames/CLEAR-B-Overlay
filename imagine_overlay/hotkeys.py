"""Hotkeys for the app itself (Hotkeys tab: "Enable hotkeys for CLEAR-B", off at first).

They are Windows' global hotkeys (RegisterHotKey), registered only while one of the game's windows
is in front (app.py): other programs (a chat, a browser) keep every key. Windows gives a registered
combination to the app instead of the game, so they are Ctrl+ combinations at first (Shift+ ones,
before 1.13.0, took capital letters from the game's chat). Nothing is sent to the game for them; an action that clicks in the
game (a teleport, the repair kits) runs exactly as from its button, with the same checks.

The hotkeys live in a thread of their own with its own message loop (like the tray icon): the
presses go into `events`, which the app reads in its own loop. Changing them starts the thread
afresh with the new ones; a combination another program already holds can't be registered, and
is reported in `failed`.
"""
import ctypes
import ctypes.wintypes as W
import logging
import queue
import threading

log = logging.getLogger("hotkeys")

user32, kernel32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32")
user32.RegisterHotKey.argtypes = [W.HWND, ctypes.c_int, W.UINT, W.UINT]
user32.UnregisterHotKey.argtypes = [W.HWND, ctypes.c_int]
user32.GetMessageW.argtypes = [ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT]
user32.PostThreadMessageW.argtypes = [W.DWORD, W.UINT, W.WPARAM, W.LPARAM]
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000

# (action, what the tab calls it, its key at first: (modifiers, Windows key code, as shown))
ACTIONS = [("overlays", "Show or hide all overlays", (MOD_CONTROL, 0x48, "Ctrl+H")),
           ("mute", "Mute or unmute all app sounds", (MOD_CONTROL, 0x4D, "Ctrl+M")),
           ("unlock", "Unlock or lock the overlays", (MOD_CONTROL, 0x55, "Ctrl+U")),
           ("window", "Show or hide the app window", None),
           ("kits", "Restore durability with Repair Kits", (MOD_CONTROL, 0x4B, "Ctrl+K")),
           ("hp_focus", "Turn HP Focus on or off", (MOD_CONTROL, 0x46, "Ctrl+F")),
           ("focus", "Set or clear the Focus Target", (MOD_CONTROL, 0x54, "Ctrl+T")),
           ("run", "Start or stop a farming run (Run Log)", (MOD_CONTROL, 0x52, "Ctrl+R")),
           ("fusion", "Show or hide the Fusion Helper", (MOD_CONTROL, 0x4A, "Ctrl+J")),
           ("lookup", "Show or hide Item Lookup", (MOD_CONTROL, 0x49, "Ctrl+I")),
           ("lookup_open", ("Open the item you are hovering over in the app: a ticket shows every included piece, "
                            "an SI’d item shows all SI’d items, and an analysed player’s item shows all of their "
                            "equipped gear."), (MOD_CONTROL, 0x4F, "Ctrl+O"))] + \
          [(f"teleport{i}", f"Teleport to favourite {i}", (MOD_CONTROL, 0x6F + i, f"Ctrl+F{i}"))
           for i in range(1, 13)] + \
          [(f"gearset{i}", f"Equip gear set {i}", None) for i in range(1, 9)]
NAMES = {action: name for action, name, _ in ACTIONS}
# the keys given at first before 1.13.0 (Shift+): still saved as they were, they become the new ones
OLD_DEFAULTS = {action: [MOD_SHIFT, key[1], key[2].replace("Ctrl+", "Shift+")]
                for action, _, key in ACTIONS if key}


# The actions that had a key at first before 1.20.0. A newer one's key is given once to settings
# from before it (offer_new), unless that combination is taken by then.
OFFERED_BEFORE = ["overlays", "mute", "unlock", "kits", "hp_focus"] + [f"teleport{i}" for i in range(1, 13)]


def offer_new(keys, offered):
    """(keys, offered): `keys` with the first key of each action not in `offered` yet (unless its
    combination is used already), and `offered` with every action that has a first key."""
    keys, offered = dict(keys), list(offered)
    for action, _, key in ACTIONS:
        if not key or action in offered:
            continue
        offered.append(action)
        used = {(k[0], k[1]) for k in keys.values()}
        if action not in keys and (key[0], key[1]) not in used:
            keys[action] = list(key)
    return keys, offered


def defaults():
    """{action: [modifiers, key code, shown]} as at first (no key for some)."""
    return {action: list(key) for action, _, key in ACTIONS if key}


def clean(value):
    """Saved hotkeys, checked: {action: [modifiers, key code, shown]} for known actions only."""
    out = {}
    if not isinstance(value, dict):
        return defaults()
    new = defaults()
    for action, key in value.items():
        if action in NAMES and isinstance(key, list) and len(key) == 3 and all(
                isinstance(k, t) for k, t in zip(key, (int, int, str))) and 0 < key[1] < 0xFF:
            if key == OLD_DEFAULTS.get(action):
                key = new[action]                  # (the old Shift+ key given at first: the new one)
            out[action] = [key[0] & (MOD_ALT | MOD_CONTROL | MOD_SHIFT | MOD_WIN), key[1], key[2]]
    return out


def combination(state, keycode, label):
    """[modifiers, key code, shown] for a key Tk reports (its `state` bits and Windows key code),
    or None for one that can't be a hotkey: a letter, digit or the like without Ctrl, Alt or
    Shift (it would take that key from the game and its chat)."""
    mods = (MOD_SHIFT if state & 0x0001 else 0) | (MOD_CONTROL if state & 0x0004 else 0) | \
        (MOD_ALT if state & 0x20000 else 0)
    function_key = 0x70 <= keycode <= 0x87
    if not mods and not function_key:
        return None
    shown = "+".join([n for bit, n in ((MOD_CONTROL, "Ctrl"), (MOD_ALT, "Alt"), (MOD_SHIFT, "Shift")) if mods & bit]
                     + [label])
    return [mods, keycode, shown]


class Hotkeys:
    def __init__(self):
        self.events = queue.Queue()          # action names, as their hotkeys are pressed
        self.failed = []                     # actions whose combination Windows refused
        self.told = set()                    # those the log has already
        self.thread = None
        self.thread_id = None

    def apply(self, keys):
        """Register `keys` ({action: [modifiers, key code, shown]}) instead of the ones before; {}
        for none. Returns the actions Windows refused (another program has their combination)."""
        self.stop()
        if not keys:
            return []
        ready = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(dict(keys), ready), name="hotkeys", daemon=True)
        self.thread.start()
        ready.wait(3)
        return list(self.failed)

    def stop(self):
        if self.thread is not None and self.thread_id:
            user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)
            self.thread.join(2)
        self.thread = self.thread_id = None

    def _run(self, keys, ready):
        self.thread_id = kernel32.GetCurrentThreadId()
        self.failed, ids = [], {}
        for i, (action, (mods, vk, shown)) in enumerate(sorted(keys.items()), start=1):
            if user32.RegisterHotKey(None, i, mods | MOD_NOREPEAT, vk):
                ids[i] = action
            else:
                self.failed.append(action)
                if (action, shown) not in self.told:         # (asked again with every switch to the game)
                    self.told.add((action, shown))
                    log.warning("hotkey %s for %s: Windows refused it (another program has it?)", shown, action)
        ready.set()
        msg = W.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam in ids:
                    self.events.put(ids[msg.wParam])
        finally:
            for i in ids:
                user32.UnregisterHotKey(None, i)
