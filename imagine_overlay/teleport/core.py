"""Teleporting (no window): open the Ariadne's Thread's destination list, pick a place, Warp.

How the list is opened, by the player's choice:
  item   an Ariadne's Thread in the inventory is used (double-clicked); without one, or if it
         doesn't open the list (expired), it stops and says so.
  skill  the Ariadne skill (from Diaspora) is used with the skill-bar key the player named. If
         the player named the hotbar page it is on (1-10), the skill hotbar is turned to that
         page first with its ▲ ▼ (safety.HOTBAR_*), and back to the page it was on afterwards.

What the game keeps (reading only):
- The Choose Destination window (class safety.WARP_CLASS) holds its list at +0x394: a std::list
  head, then the number of entries. Each entry: [next][prev], the name (Shift-JIS, from +8),
  and at +0x148 a byte that is 1 for a group heading (Home III, Dungeons, Shibuya Field...) and
  0 for a place under it.
- It shows 23 rows (class safety.WARP_ROW_CLASS) at a time; the mouse wheel scrolls it 3 rows a
  turn, the scroll bar's arrows (and clicks on the bar) one row. A heading's text is indented less
  (11 pixels) than a place's (20). The text is drawn as glyphs and can't be read, so which entry
  a row shows comes from the scroll bar (its position at +0xF8) and is checked against the
  indents of every row shown: headings and places must fall exactly as the list says.
- Below, two buttons: Cancel and Warp (by width, safety.WARP_BUTTON_WIDTHS).
- Warp asks: "You are warping to [Shinjuku Babel] South-Side Terminal, using a(n) Ariadne's
  Thread. Is this okay?" (safety.WARP_CONFIRM_CLASS). Its Yes is pressed only when it names the
  place picked (TeleportInput.confirm_warp).

Every action goes through safety.py: TeleportGame (reading; using an Ariadne's Thread, never
another item) and TeleportInput (clicks inside the Choose Destination window, the skill key).
"""
import logging
import struct
import time

from .. import safety as S
from ..bundle import game as G, input_ as I
from . import places as P

log = logging.getLogger("teleport")

Stop = S.Stop
LIST_AT = 0x394                  # in the window: the list's head; +4 the number of entries
NAME_AT, NAME_SIZE, HEADING_AT = 8, 0x140, 0x148
SCROLL_POS_AT = 0xF8             # in the scroll bar: the top row's entry (+0xF0: the most it can be)
TEXT_CLASS = 0x1705014           # a row's text
HEADING_INDENT = 15              # a row's text closer than this to its left: a heading
TIMEOUT, OPEN_TIMEOUT, ASK_TIMEOUT, POLL = 5.0, 4.0, 1.2, 0.03
PAGE_TIMEOUT = 1.0                # for the hotbar's page to turn after a click on its arrow
BACK_TIMEOUT, BACK_RETRY = 5.0, 0.25     # after a warp: turning the page back is retried this long
RESCAN = 1.0                      # a remembered window hidden this long: every control searched again
MOST_SCROLLS = 130                # enough single rows for any list
ROWS_PER_NOTCH = 3               # what one turn of the mouse wheel scrolls the list
NUMBERS = {}                     # {pid: {"list": number, "question": number, "hotbar": number,
                                 #        "up_step": what the hotbar's ▲ does to its page, +1 or -1}}


class NoThread(Stop):
    """No Ariadne's Thread to use, or it didn't open the list."""


def _cls(obj_desc, cls):
    return f"class {cls:#x}" in obj_desc


def turns_to(top, index, shown, most, want):
    """Wheel turns (3 rows each, down if positive) that bring entry `index` on screen, as near
    the middle (`want` at the top) as they can; 0 if none can."""
    land = lambda n: max(0, min(most, top + ROWS_PER_NOTCH * n))
    lo, hi = max(0, index - shown + 1), min(most, index)
    reach = (most + ROWS_PER_NOTCH) // ROWS_PER_NOTCH + 1
    fits = [n for n in range(-reach, reach + 1) if n and lo <= land(n) <= hi]
    return min(fits, key=lambda n: (abs(land(n) - want), abs(n))) if fits else 0


NO_DOUBLE_CLICK = "no double click"


class Teleporter:
    opened_here = False              # the list was opened by the app itself, for this warp (open_list)

    def __init__(self, game, notify=None, pid=None):
        self.g = game
        self.gui = I.Gui(game.m)
        self.notify = notify
        self.inp = None
        self.numbers = NUMBERS.setdefault(pid, {}) if pid is not None else {}
        self.no_input = False            # the bundle said "Windows took no input" (notified)
        self.warped = False              # Yes pressed in the warp question
        given = notify

        def noted(*args, **kw):
            text = " ".join(map(str, args))
            if "took no input" in text:
                self.no_input = True
            if given:
                given(*args, **kw)
            else:
                logging.getLogger("teleport").info(text)
        self.notify = noted

    @property
    def _number(self):
        return self.numbers.get("list")

    @_number.setter
    def _number(self, n):
        self.numbers["list"] = n

    @property
    def _question_number(self):
        return self.numbers.get("question")

    @_question_number.setter
    def _question_number(self, n):
        self.numbers["question"] = n

    # -------------------------------------------------------------- reading
    def describe(self, obj):
        return str(self.gui.describe(obj))

    def rect(self, obj):
        (x, y, w, h), _ = self.gui.geometry(obj)
        return x, y, w, h

    def visible(self, obj):
        return bool(obj) and self.g.reads.shown(obj) is True and "(hidden)" not in self.describe(obj)

    def kids(self, obj, cls=None, depth=4):
        out, level = [], [obj]
        for _ in range(depth):
            level = [k for o in level for k in (self.g.reads.children(o) or ()) if self.visible(k)]
            out += level
        return [k for k in out if cls is None or _cls(self.describe(k), cls)]

    def _hidden_long(self, kind):
        """Whether the remembered `kind` window has now been hidden RESCAN seconds: then every
        control is searched again (in case the game made a new one). Starts the count.

        Searching all of the game's controls takes about 0.4 s; a closed window stays a hidden
        control under the same number, so until then "not shown" is answered from that one."""
        hidden, now = self.__dict__.setdefault("_hidden", {}), time.monotonic()
        since = hidden.setdefault(kind, now)
        if now - since >= RESCAN:
            hidden[kind] = now
            return True
        return False

    def _shown_again(self, kind):
        self.__dict__.setdefault("_hidden", {}).pop(kind, None)

    def window(self):
        """The Choose Destination window, if it is shown."""
        if self._number is not None:
            c = self.g.reads.find_control(self._number)
            if c and _cls(self.describe(c), S.WARP_CLASS):
                if self.visible(c):
                    self._shown_again("list")
                    return c
                if not self._hidden_long("list"):
                    return None                  # (closed: still there, hidden)
        for n, c in S.controls(self.g):
            if _cls(self.describe(c), S.WARP_CLASS) and self.visible(c):
                self._number = n
                return c
        return None

    def question(self):
        """The warp question ("You are warping to ... Is this okay?"), if it is shown."""
        def asks(c):
            return c and _cls(self.describe(c), S.WARP_CONFIRM_CLASS) and self.visible(c) and \
                self.input().warp_question(c) is not None
        if self._question_number is not None:
            c = self.g.reads.find_control(self._question_number)
            if asks(c):
                self._shown_again("question")
                return c
            if c and _cls(self.describe(c), S.WARP_CONFIRM_CLASS) and not self.visible(c) \
                    and not self._hidden_long("question"):
                return None                      # (closed: still there, hidden)
        for n, c in S.controls(self.g):
            if asks(c):
                self._question_number = n
                return c
        return None

    def entries(self, win):
        """[(name, is a heading)] of the window's list, in its order."""
        m = self.g.m
        head = m.u32(win + LIST_AT)
        count = m.u32(win + LIST_AT + 4)
        if not head or not 0 < count < 1000:
            raise Stop("could not read the destination list")
        out, node = [], m.u32(head)
        while node != head and len(out) <= count:
            data = m.read(node, HEADING_AT + 1)
            name = data[NAME_AT:NAME_AT + NAME_SIZE].split(b"\0")[0].decode("cp932", "replace")
            out.append((name, data[HEADING_AT] == 1))
            node = struct.unpack_from("<I", data)[0]
        if len(out) != count or not all(name for name, _ in out):
            raise Stop("the destination list read back wrong")
        return out

    def rows(self, win):
        """[(row control, is a heading)] of the rows shown, top to bottom."""
        rows = []
        for row in self.kids(win, S.WARP_ROW_CLASS, 2):
            texts = [t for t in self.g.reads.children(row) or () if _cls(self.describe(t), TEXT_CLASS)]
            if texts:
                rows.append((self.rect(row)[1], row, self.rect(texts[0])[0] - self.rect(row)[0] < HEADING_INDENT))
        return [(row, heading) for _, row, heading in sorted(rows, key=lambda r: r[0])]

    def scroll_bar(self, win):
        """(scroll bar, its up arrow, down arrow, thumb) or Stop."""
        bars = self.kids(win, S.WARP_SCROLL_CLASS, 2)
        if len(bars) != 1:
            raise Stop("could not find the scroll bar of the destination list")
        parts = sorted(self.g.reads.children(bars[0]) or (), key=lambda o: self.rect(o)[1])
        if len(parts) != 3:
            raise Stop("the scroll bar was not recognised")
        up, down = parts[0], parts[-1]
        thumb = max(parts, key=lambda o: self.rect(o)[3])
        return bars[0], up, down, thumb

    def top_entry(self, win, entries):
        """The list entry the top row shows, checked against every row's indent."""
        rows = self.rows(win)
        if not rows:
            raise Stop("the destination list shows no rows")
        bar = self.kids(win, S.WARP_SCROLL_CLASS, 2)
        guess = self.g.m.u32(bar[0] + SCROLL_POS_AT) if bar else 0
        pattern = [heading for _, heading in rows]
        for top in sorted(range(len(entries) - len(rows) + 1), key=lambda t: abs(t - guess))[:3]:
            if [h for _, h in entries[top:top + len(rows)]] == pattern:
                return top, rows
        raise Stop("the rows shown do not match the destination list, so nothing was selected")

    # -------------------------------------------------------------- acting
    def until(self, cond, what, timeout=TIMEOUT):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            r = cond()
            if r:
                return r
            time.sleep(POLL)
        raise Stop(f"the game did not respond in time (waiting for {what})")

    def input(self):
        if self.inp is None:
            self.inp = S.teleport_input(self.g, self.notify)
        return self.inp

    def thread_slot(self):
        """The inventory slot of an Ariadne's Thread, or None."""
        slots = self.g.inventory_slots()
        return next((s for s, (item, n) in sorted(slots.items()) if item in S.THREAD_ITEMS and n > 0), None)

    def open_list(self, skill_key=""):
        """The Choose Destination window, opened with the Ariadne skill's key (skill_key) or an
        Ariadne's Thread from the inventory."""
        win = self.window()
        self.opened_here = not win
        if win:
            return win
        if skill_key:
            log.info("pressing %s for the Ariadne skill", skill_key)
            self.input().press_skill(skill_key)
            why = (f"pressing {skill_key.upper()} did not open the destination list. Check that the Ariadne skill is on "
                   "this key")
        else:
            slot = self.thread_slot()
            if slot is None:
                raise NoThread("no Ariadne's Thread in the inventory")
            self.input()                          # the game in front
            if not self.visible(self.g.reads.inventory_control()):
                self.g.open_inventory()
                self.until(lambda: self.visible(self.g.reads.inventory_control()), "the inventory to open")
            log.info("using the Ariadne's Thread in slot %d", slot + 1)
            self.g._double_click_item(slot)
            why = "the Ariadne’s Thread did not open the destination list. It may have expired"
        self._shown_again("list")                 # (a search for a new one counts from now)
        try:
            return self.until(self.window, "the destination list", OPEN_TIMEOUT)
        except Stop:
            raise NoThread(why) from None

    def settled_top(self, win, entries, wait=1.5):
        """top_entry, given the window a moment to lay its rows out (right after it opens or
        scrolls, they can still be moving)."""
        end = time.monotonic() + wait
        while True:
            try:
                return self.top_entry(win, entries)
            except Stop:
                if time.monotonic() >= end:
                    rows = self.rows(win)
                    log.info("rows shown: %s; scroll position %s of %s", "".join("G" if h else "." for _, h in rows),
                             self.g.m.u32(self.kids(win, S.WARP_SCROLL_CLASS, 2)[0] + SCROLL_POS_AT)
                             if self.kids(win, S.WARP_SCROLL_CLASS, 2) else "?", len(entries))
                    raise
            time.sleep(0.1)

    def top_or_none(self, win, entries):
        try:
            return self.top_entry(win, entries)[0]
        except Stop:
            return None

    def scroll_to(self, win, index, entries, quick=True):
        """Scroll until entry `index` is shown; its row.

        Like a player: the mouse wheel over the list (3 rows a turn), as many turns as it takes
        to bring the place near the middle, then the arrows for the last row or two.

        A list that was open while another window was in front (our teleport window is, while the
        pointer is on it) ignores the wheel until it is clicked (recorded 2026-12-28). So a list the
        player opened gets one click on its arrow first, and so does one the wheel didn't move. If the
        wheel doesn't move it after that either, the arrows do it all: a few quick clicks at a time
        (`quick`), or one by one if those do nothing."""
        wheel, misses = True, 0
        wake = not self.opened_here              # its arrow is clicked once before the wheel
        for _ in range(MOST_SCROLLS):
            top, rows = self.settled_top(win, entries)
            if top <= index < top + len(rows):
                return rows[index - top][0]
            most = len(entries) - len(rows)
            want = max(0, min(most, index - len(rows) // 2))
            notches = turns_to(top, index, len(rows), most, want)
            if wheel and notches and not wake:
                notches = max(-S.MOST_NOTCHES, min(S.MOST_NOTCHES, notches))
                over = min(len(rows) // 2 + misses, len(rows) - 1)       # (a second try: over another row)
                self.input().wheel(rows[over][0], notches, window=win)
                how = f"wheel {notches:+d}"
            else:
                bar, up, down, thumb = self.scroll_bar(win)
                below = index - (top + len(rows) - 1)                    # (rows to go; negative: it is above)
                arrow, rows_off = (down, below) if below > 0 else (up, top - index)
                times = min(rows_off, S.MOST_ARROW_CLICKS) if quick and not wheel else 1
                if times > 1:
                    self.input().click_scroll_arrow(arrow, times, what="scroll", window=win)
                    how = f"arrow x{times}"
                else:
                    self.input().click_control(arrow, what="scroll", window=win)
                    how = "arrow"
                wake = False
            try:
                self.until(lambda: self.top_or_none(win, entries) not in (None, top), "the list to scroll", 1.0)
            except Stop:
                if how == "arrow":
                    raise
                if how.startswith("arrow"):
                    log.info("scroll: %s moved nothing: one click at a time", how)
                    quick = False
                    continue
                misses += 1
                log.info("scroll: %s moved nothing (try %d)", how, misses)
                wake = True
                if misses >= 2:
                    log.info("scroll: the wheel didn't move the list from %d: by the arrows", top)
                    wheel = False
                continue
            if how != "arrow":                   # until the list stops moving
                last, end = None, time.monotonic() + 1.0
                while time.monotonic() < end:
                    now = self.top_or_none(win, entries)
                    if now is not None and now == last:
                        break
                    last = now
                    time.sleep(0.08)
            log.info("scroll: %s, %d -> %s (wanted %d)", how, top, self.top_or_none(win, entries), want)
        raise Stop("could not scroll to the destination")

    # -------------------------------------------------------------- the skill hotbar's page
    def hotbar(self):
        """(bar, page, ▲, ▼) of the shown skill hotbar, or None."""
        n = self.numbers.get("hotbar")
        if n is not None:
            c = self.g.reads.find_control(n)
            parts = S.hotbar_parts(self.g, self.gui, c)
            if parts:
                return (c,) + parts
        for n, c in S.controls(self.g):
            parts = S.hotbar_parts(self.g, self.gui, c)
            if parts:
                self.numbers["hotbar"] = n
                return (c,) + parts
        return None

    def _page_of(self, bar):
        parts = S.hotbar_parts(self.g, self.gui, bar)
        return parts[0] if parts else None

    def _click_arrow(self, bar, arrow, name, page):
        """Click the hotbar's ▲ or ▼; the page it shows then (None: unreadable)."""
        self.input().click_hotbar_arrow(arrow, bar, what=f"the hotbar's {name}")
        end = time.monotonic() + PAGE_TIMEOUT
        while time.monotonic() < end:
            now = self._page_of(bar)
            if now is not None and now != page:
                return now
            time.sleep(POLL)
        return self._page_of(bar)

    def turn_page(self, want):
        """Turn the skill hotbar to page `want` with its arrows. Returns the page it was on."""
        found = self.hotbar()
        if found is None:
            raise Stop("could not read the skill hotbar page, so the Ariadne key was not pressed")
        bar, start, up, down = found
        page, tried_down = start, False
        for _ in range(S.HOTBAR_PAGES + 2):
            if page == want:
                if page != start:
                    log.info("turned the skill hotbar from page %d to %d", start, page)
                return start
            step = self.numbers.get("up_step")
            if step is None:                     # not known yet: ▲ first, and see
                arrow, name = (down, "▼") if tried_down else (up, "▲")
            else:                                # (straight there: works whether or not it wraps)
                arrow, name = (up, "▲") if (want > page) == (step > 0) else (down, "▼")
            now = self._click_arrow(bar, arrow, name, page)
            if now is None:
                raise Stop("lost the skill hotbar's page number while turning it")
            if now == page:
                if step is None and not tried_down:      # (at its end, if it doesn't wrap)
                    tried_down = True
                    continue
                raise Stop(f"the skill hotbar's {name} didn't turn its page")
            forward = now - page in (1, 1 - S.HOTBAR_PAGES)
            self.numbers["up_step"] = (1 if forward else -1) * (1 if arrow is up else -1)
            page = now
        raise Stop(f"could not switch the skill hotbar to page {want}")

    def turn_back(self, page, warped):
        """Turn the skill hotbar back to `page`, right away. After a warp (`warped`) the game may
        still be loading the new place: tried again for up to BACK_TIMEOUT seconds. Only says so
        in the log when it can't."""
        end = time.monotonic() + (BACK_TIMEOUT if warped else 0)
        while True:
            try:
                self.turn_page(page)
                return
            except Exception as e:
                if time.monotonic() >= end:
                    log.warning("couldn't turn the skill hotbar back to page %d: %s", page, e)
                    return
            time.sleep(BACK_RETRY)

    # -------------------------------------------------------------- warping
    def warp(self, place, skill_key="", double=True, page=0):
        """Teleport to `place` (group, name), with the skill hotbar on `page` (1-10, 0: as it is)
        for the skill's key. Returns the character's list [(name, is a heading)]."""
        if self.window() and self.question():          # (it only ever opens over the list)
            raise Stop("a warp confirmation is open in the game. Answer it first")
        back = None
        if skill_key and page and not self.window():
            back = self.turn_page(page)
        self.warped = False
        try:
            return self._warp(place, skill_key, double)
        finally:
            if back is not None and back != page:
                self.turn_back(back, self.warped)

    def _warp(self, place, skill_key, double):
        win = self.open_list(skill_key)
        entries = self.entries(win)
        index = P.index_of(entries, place)
        if index is None:
            raise Stop(f"{P.label(place)} is not in this character’s destination list")
        row = self.scroll_to(win, index, entries, quick=double)     # (no double clicks on this PC: no quick ones)
        log.info("picking %s (entry %d of %d)%s", P.label(place), index + 1, len(entries),
                 "" if double else ", then Warp")
        self._shown_again("question")             # (a search for a new one counts from now)
        if double:                       # a double click picks it and asks
            self.no_input = False
            try:
                self.input().double_click_place(row, what=place[1], window=win)
            except Exception as e:
                if self.no_input:        # this PC's Windows didn't take the double click
                    raise NoDoubleClick(str(e) or type(e).__name__) from None
                raise
        else:                            # or one click picks it, and Warp asks
            self.input().click_place(row, what=place[1], window=win)
        try:
            popup = self.until(self.question, "the warp question", ASK_TIMEOUT if double else 0.6)
        except Stop:                     # only picked: Warp asks
            top, rows = self.settled_top(win, entries)
            if not top <= index < top + len(rows) or rows[index - top][0] != row:
                raise Stop("the list moved after picking the place: not warping")
            buttons = sorted(self.kids(win, S.WARP_BUTTON_CLASS, 2), key=lambda o: self.rect(o)[0])
            if tuple(self.rect(b)[2] for b in buttons) != S.WARP_BUTTON_WIDTHS:
                raise Stop("the buttons were not Cancel and Warp, so the warp was cancelled")
            self.input().click_control(buttons[1], what="Warp", window=win)
            popup = self.until(self.question, "the warp question")
        self.input().confirm_warp(popup, place)             # only if it names this place
        self.warped = True
        self.until(lambda: not self.question() and not self.window(), "the warp to start")
        log.info("warped to %s", P.label(place))
        return entries


def attach(pid):
    """The Teleporter's Game for the client with this pid (attached; close it with .__exit__)."""
    g = S.TeleportGame(G.Game(pid))
    g.__enter__()
    return g


class NoDoubleClick(Stop):
    """Windows took no input for the double click on a place (seen on some PCs, while single clicks
    work): from then on the hotbar picks a place with one click and presses Warp."""


def run(g, place, skill_key="", notify=None, pid=None, double=True, page=0):
    """Warp `g`'s character to `place`. Returns (True, entries) or (False, why); why is
    NO_DOUBLE_CLICK when the double click wasn't taken (the caller switches to single clicks)."""
    try:
        return True, Teleporter(g, notify, pid).warp(place, skill_key, double, page)
    except NoDoubleClick as e:
        log.warning("teleport to %s: Windows took no input for the double click (%s): single clicks from now on",
                    P.label(place), e)
        return False, NO_DOUBLE_CLICK
    except Stop as e:
        log.warning("teleport to %s stopped: %s", P.label(place), e)
        return False, str(e)
    except Exception as e:           # the bundle's own: the pointer never got there, a window hid...
        log.warning("teleport to %s stopped (%s): %s", P.label(place), type(e).__name__, e)
        return False, str(e) or type(e).__name__
