"""The quest tracker over the game: your quests in progress (quests.py reads them from the game,
reading only), one line each, those with something to do in the room you're in first, marked
"here" and open. An open quest shows its current step from BABEL's quest guide (megaten.py): the
goals with your kill counts, who to talk to and where (with their face, as BABEL shows it), the
answers to pick. Items to farm or collect are gold, items to bring with you violet. Click a quest to open
or close it; "Hide this quest" moves it to Hidden at the top. It starts folded to its header
(+ opens it, – folds it again); its ⚙
has its width, text size and the switch to turn it off (Tools, Quest Tracker has the switch to
turn it on again).

The quest steps come from the public server's scripts, not NewMoon's live server: the game may
differ here and there.
"""
import logging
import time
import tkinter as tk

from . import megaten as MT, quests as Q
from .overlays.floating import COLORS
from .overlays.panel import INDENT, TAG, Panel

log = logging.getLogger("quests")

READ_EVERY = 3.0          # seconds between reads of your quests
MOST_ROWS = 12            # quests shown before "N more"
MOST_WAYS = 3             # ways of a step shown
FARM = "#e8b84a"          # items to farm or collect
BRING = "#c9a0ff"         # items to bring with you


class QuestPanel(Panel):
    title = "CLEAR-B Overlay: quests"
    position_key = "quest_position"
    anchor = (1.0, 0.0)          # top right
    default = (-20, 150)
    kind = "quests"
    width_key, text_key = "quest_width", "quest_text"

    def __init__(self, overlay):
        super().__init__(overlay)
        self.reader = None
        self.state = None          # quests.State, last read
        self.read_at = 0.0
        self.opened, self.closed = set(), set()     # quests opened / closed by a click
        self.faces = {}            # {(NPC, size): Tk image or None}
        self.show_all = self.show_hidden = False
        self.folded = True         # it starts folded to its header (+ opens it)

    # ------------------------------------------------------------ reading

    def enabled(self):
        return bool(self.settings().get("quest_tracker", True))

    def has_content(self):
        return self.state is not None and self.state.quests is not None

    def look(self):
        """Every READ_EVERY seconds: your quests from the game."""
        now = time.monotonic()
        if now - self.read_at < READ_EVERY or not self.enabled():
            return
        self.read_at = now
        client = self.overlay.client
        if self.reader is None:
            self.reader = Q.Reader(client.pid)
        state = self.reader.state()
        if state is not None and state.quests is not None:
            self.state = state

    def hidden(self):
        return set(self.settings().get("quests_hidden") or ())

    # ------------------------------------------------------------ what it shows

    def head_text(self):
        if not self.has_content():
            return "QUESTS"
        names = getattr(self.app, "zone_names", None)
        zone = names.of(self.overlay.client.pid, self.state.zone) if names is not None and self.state.zone else None
        n = len(self.state.quests)
        return "QUESTS" + (f"  ·  {zone}" if zone else "") + f"  ·  {n}"

    def entries(self):
        """[(quest, guide or None, here)] of the quests in progress, those here first."""
        guides, zone = MT.quests(), self.state.zone
        out = []
        for q in self.state.quests:
            guide = guides.get(q.id)
            out.append((q, guide, bool(guide) and MT.quest_here(guide, q.step, zone)))
        out.sort(key=lambda e: (not e[2], (e[1] or {}).get("title", "~").lower(), e[0].id))
        return out

    def is_open(self, qid, here):
        return qid in self.opened or (here and qid not in self.closed)

    def build(self):
        items = []
        hidden = self.hidden()
        entries = self.entries()
        shown = [e for e in entries if e[0].id not in hidden]
        held = [e for e in entries if e[0].id in hidden]
        if held:
            items.append(("row", "hidden", f"Hidden ({len(held)})", "", self.show_hidden, ""))
            if self.show_hidden:
                for q, guide, _ in held:
                    items.append(("link", f"unhide:{q.id}", f"     {title_of(q, guide)}  ·  show"))
        if not shown:
            items.append(("text", "No quests in progress." if not held else "All quests are hidden.",
                          COLORS["faint"], 0, ""))
        rows = shown if self.show_all else shown[:MOST_ROWS]
        for q, guide, here in rows:
            opened = self.is_open(q.id, here)
            items.append(("row", q.id, title_of(q, guide), step_note(q, guide), opened, "here" if here else ""))
            if opened:
                items += self.step_items(q, guide)
                items.append(("link", f"hide:{q.id}", "     Hide This Quest"))
                items.append(("gap", 3))
            else:
                nxt = next_text(q, guide)
                if nxt:
                    items.append(("text", nxt, COLORS["faint"], INDENT, "small"))
        if len(shown) > MOST_ROWS:
            items.append(("row", "more",
                          "Show fewer quests" if self.show_all else f"Show {len(shown) - MOST_ROWS} more quests",
                          "", self.show_all, ""))
        return items

    def step_items(self, q, guide):
        if guide is None:
            return [("text", "This quest is not in BABEL’s quest guide.", COLORS["faint"], INDENT, "small")]
        step = MT.step_of(guide, q.step)
        if step is None:
            return [("text", "The guide has no information about your current step.", COLORS["faint"], INDENT,
                     "small")]
        items, text = [], COLORS["text"]
        collected = set()
        for goal, have, need in MT.goals(step, q.counters):
            words = goal_words(goal, text)
            collected |= {w for w, c in words if c == FARM}
            items.append(("text", words + ([(f"  {have}/{need}", text)] if need else []), text, INDENT, ""))
            if need:
                items.append(("bar", have or 0, need, INDENT))
        zone = self.state.zone
        for i, way in enumerate((step.get("ways") or ())[:MOST_WAYS]):
            for before in way.get("before") or ():
                items.append(("pic", self.face(before.get("npc")),
                              "First: " + MT.way_text(before) + (" (here)" if MT.is_here(before, zone) else ""),
                              text, INDENT, ""))
            here = " (here)" if MT.is_here(way, zone) else ""
            items.append(("pic", self.face(way.get("npc")), ("Or: " if i else "") + MT.way_text(way) + here,
                          text, INDENT, ""))
            for item in MT.bring_items(way):
                items.append(("text", [("Bring: ", text), (item, BRING)], text, INDENT + 8, "small"))
            given = MT.handed_over(way)
            if given:
                words = [("Hands over ", COLORS["faint"])]
                for n, item in enumerate(given):
                    words += ([(", ", COLORS["faint"])] if n else []) + [
                        (item, FARM if any(item.endswith(c) or c.endswith(item) for c in collected) else BRING)]
                items.append(("text", words, text, INDENT + 8, "small"))
            if way.get("pick"):
                items.append(("text", "Answer: " + "  ›  ".join(way["pick"]), TAG, INDENT + 8, "small"))
            for fight in way.get("fights") or ():
                items.append(("text", f"You fight {fight}.", COLORS["faint"], INDENT + 8, "small"))
        if not step.get("ways") and step.get("objective"):
            items.append(("text", step["objective"], COLORS["text"], INDENT, "small"))
        return items

    def face(self, npc):
        """NPC `npc`'s face (BABEL's pictures), about a line high, or None."""
        if npc is None:
            return None
        line = self.font(self.text_size()).metrics("linespace")
        thin = 2 if line + 4 < 24 else 1           # (the pictures are 32 pixels: half, or whole)
        key = (npc, thin)
        if key not in self.faces:
            image, path = None, MT.face_file(npc)
            if path:
                try:
                    image = tk.PhotoImage(master=self.app.root, file=path)
                    if thin > 1:
                        small = tk.PhotoImage(master=self.app.root)
                        small.tk.call(small, "copy", image, "-subsample", thin, thin)
                        image = small
                except tk.TclError as e:
                    log.debug("NPC %s's face not read: %s", npc, e)
                    image = None
            self.faces[key] = image
        return self.faces[key]

    # ------------------------------------------------------------ clicks

    def toggled(self, key):
        if key == "hidden":
            self.show_hidden = not self.show_hidden
            return
        if key == "more":
            self.show_all = not self.show_all
            return
        try:
            qid = int(key)
        except ValueError:
            return
        here = any(q.id == qid and h for q, _, h in self.entries())
        if self.is_open(qid, here):
            self.opened -= {qid}
            self.closed.add(qid)
        else:
            self.closed -= {qid}
            self.opened.add(qid)

    def clicked(self, name):
        s = self.settings()
        kind, _, qid = name.partition(":")
        if kind in ("hide", "unhide") and qid.isdigit():
            hidden = [h for h in s.get("quests_hidden") or [] if h != int(qid)]
            if kind == "hide":
                hidden.append(int(qid))
            s["quests_hidden"] = hidden
            self.app.save_settings()
        self.redraw()

    def close(self):
        if self.reader is not None:
            self.reader.close()
        super().close()


def title_of(q, guide):
    return (guide or {}).get("title") or f"Quest {q.id}"


def step_note(q, guide):
    """"Step 2 of 4" as a faint note (the accepting step not counted)."""
    if not guide:
        return ""
    steps = [s for s in guide.get("steps") or () if isinstance(s.get("phase"), int) and s["phase"] >= 0]
    return f"{q.step + 1}/{len(steps)}" if steps else ""


def goal_words(goal, color):
    """A goal in coloured words: the item to farm or collect gold."""
    found = MT.goal_item(goal)
    return [(found[0], color), (found[1], FARM)] if found else [(goal, color)]


def next_text(q, guide):
    """What comes next, in one line, for a closed quest (words in colour: a list)."""
    step = MT.step_of(guide, q.step) if guide else None
    if not step:
        return ""
    goals = MT.goals(step, q.counters)
    if goals and goals[0][2]:
        text, have, need = goals[0]
        if (have or 0) < need:
            return goal_words(text, COLORS["faint"]) + [(f"  {have or 0}/{need}", COLORS["faint"])]
    ways = step.get("ways") or ()
    return "Next: " + MT.way_text(ways[0]) if ways else ""
