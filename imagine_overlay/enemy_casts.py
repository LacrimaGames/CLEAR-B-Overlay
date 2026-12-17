"""What the target is casting: its skill, a bar that fills until the skill lands, the skill's
damage modifier and element (when known), and about how much it did to you before.

Read only, from the client's memory and the game's own data file:

- An entity's record (world.entity) holds its current action: at +0x2E0 the action's phase in
  the low byte (1 when it starts, 2 while it's cast, 5 when it lands, 0 when it's idle), at
  +0x2E4 the skill's number, at +0x2F8 the game clock (milliseconds) of the last phase change,
  and at +0x364 the entity it's aimed at.
- BinaryData/Client/CSkillData.bin (layout in CSkillDataFormat.txt next to it) lists every skill:
  number, name, description, and fixed-size cast, shot, bullet, target and hit parts, then 20
  equipment categories and 400 strings. Enemy skills are named in Japanese with the demon in
  brackets ("アイスブレス（人修羅）"), and their description gives the damage modifier
  ("Modifier: 405 | Stiffness: 1500"). The well-known spell families get an English name and
  their element; for the others the element isn't known, and isn't guessed.

How long a skill takes to land, and what it does to you, isn't in the data: both are learned.
The first time a skill is seen, the bar shows it without a countdown; after that it fills over
the time it took. When a cast aimed at you lands, the HP you lose in the next moment is noted,
per character and skill, and the hint shows the average ("~3,210").
"""
import json
import logging
import os
import re
import struct
import threading
import time
from dataclasses import dataclass

from .storage import DATA_DIR, atomic_write

log = logging.getLogger("casts")

SKILL_FILE = os.path.join("BinaryData", "Client", "CSkillData.bin")
CACHE_PATH = os.path.join(DATA_DIR, "skill_names.json")
LEARNED_PATH = os.path.join(DATA_DIR, "enemy_casts.json")
ACTION_AT, SKILL_AT, CLOCK_AT, AIM_AT = 0x2E0, 0x2E4, 0x2F8, 0x364
CASTING, LANDING = (1, 2, 3, 4), 5
DAMAGE_WINDOW = 1.2              # seconds after a cast lands in which the HP you lose counts
MOST_CAST_MS = 15000
MODIFIER = re.compile(r"Modifier:\s*(\d+)")
SUFFIX = re.compile(r"\s*[（(][^）)]*[）)]\s*$")

# The spell families every SMT player knows: Japanese name -> (English name, element).
SPELLS = {}
for jp, en, element in (
        ("アギ", "Agi", "Fire"), ("アギラオ", "Agilao", "Fire"), ("アギダイン", "Agidyne", "Fire"),
        ("マハラギ", "Maragi", "Fire"), ("マハラギオン", "Maragion", "Fire"), ("マハラギダイン", "Maragidyne", "Fire"),
        ("ブフ", "Bufu", "Ice"), ("ブフーラ", "Bufula", "Ice"), ("ブフダイン", "Bufudyne", "Ice"),
        ("マハブフ", "Mabufu", "Ice"), ("マハブフーラ", "Mabufula", "Ice"), ("マハブフダイン", "Mabufudyne", "Ice"),
        ("ジオ", "Zio", "Electric"), ("ジオンガ", "Zionga", "Electric"), ("ジオダイン", "Ziodyne", "Electric"),
        ("マハジオ", "Mazio", "Electric"), ("マハジオンガ", "Mazionga", "Electric"),
        ("マハジオダイン", "Maziodyne", "Electric"),
        ("ザン", "Zan", "Force"), ("ザンマ", "Zanma", "Force"), ("ザンダイン", "Zandyne", "Force"),
        ("マハザン", "Mazan", "Force"), ("マハザンマ", "Mazanma", "Force"), ("マハザンダイン", "Mazandyne", "Force"),
        ("ハマ", "Hama", "Expel"), ("ハマオン", "Hamaon", "Expel"), ("マハンマ", "Mahama", "Expel"),
        ("マハンマオン", "Mahamaon", "Expel"),
        ("ムド", "Mudo", "Death"), ("ムドオン", "Mudoon", "Death"), ("マハムド", "Mamudo", "Death"),
        ("マハムドオン", "Mamudoon", "Death"),
        ("メギド", "Megido", "Almighty"), ("メギドラ", "Megidola", "Almighty"),
        ("メギドラオン", "Megidolaon", "Almighty"),
        ("ファイアブレス", "Fire Breath", "Fire"), ("アイスブレス", "Ice Breath", "Ice"),
        ("ショックブレス", "Shock Breath", "Electric"), ("ウインドブレス", "Wind Breath", "Force"),
        ("絶対零度", "Absolute Zero", "Ice"), ("放電", "Discharge", "Electric"),
        ("ソニックブーム", "Sonic Boom", "Force"), ("ジャベリンレイン", "Javelin Rain", None),
        ("ゼロス・ビート", "Xeros Beat", None), ("冥界破", "Hades Blast", None)):
    SPELLS[jp] = (en, element)


@dataclass(frozen=True)
class Skill:
    number: int
    name: str            # as shown: the English name if known, else the game's
    element: str | None
    modifier: int | None


def _plain(name):
    """A skill's name without the demon in brackets and the "(no knock-back)" kind of notes."""
    return SUFFIX.sub("", SUFFIX.sub("", name)).strip()


ELEMENT_WORDS = re.compile(r"(fire|ice|electric|force|expel|death|almighty|physical|mind|nerve)-based", re.I)
EN_ELEMENT = {en: element for en, element in SPELLS.values() if element}


def describe(number, name, about):
    base = _plain(name)
    english, element = SPELLS.get(base, (None, None))
    if element is None:
        element = EN_ELEMENT.get(base)
    if element is None:
        said = ELEMENT_WORDS.search(about or "")       # player skills: "inflicts fire-based damage"
        element = said.group(1).capitalize() if said else None
    found = MODIFIER.search(about or "")
    return Skill(number, english or base or f"Skill {number}", element, int(found.group(1)) if found else None)


def read_skill_file(path):
    """{number: (name, description)} of every skill in the game's CSkillData.bin."""
    with open(path, "rb") as f:
        data = f.read()
    at = [4]

    def u(fmt):
        value = struct.unpack_from("<" + fmt, data, at[0])[0]
        at[0] += struct.calcsize(fmt)
        return value

    def string():
        n = u("I")
        if n > 1_000_000:
            raise ValueError("not a string")
        text = data[at[0]:at[0] + n].split(b"\0", 1)[0].decode("cp932", "replace")
        at[0] += n
        return text

    count, out = struct.unpack_from("<I", data, 0)[0], {}
    for _ in range(count):
        if at[0] >= len(data):
            break
        number, name, about = u("I"), string(), string()
        at[0] += 2 + 1 + 1                                          # MiCSkillBase's rest
        at[0] += 2 * 4 + 1 + 1 + 2 + 4 + 4 * 2                      # MiCSkillCast
        [string() for _ in range(20)]
        at[0] += 4 + 4 + 4
        string()
        [string() for _ in range(20)]                               # MiCSkillShoot
        at[0] += 4 + 4 + 4 + 4
        string()
        at[0] += 3 + 1
        string()                                                    # MiCSkillBullet
        at[0] += 4 + 4 + 1 + 1 + 2
        [string() for _ in range(20)]                               # MiCSkillTarget
        at[0] += 4 + 1 + 1 + 2 + 4 * 3                              # MiCSkillHit
        at[0] += 880                                                # 20 equipment categories
        [string() for _ in range(400)]
        out[number] = (name, about)
    return out


class SkillBook:
    """The game's skills by number, read once in the background (and kept in skill_names.json,
    so later starts don't read the 30 MB file again)."""

    def __init__(self, cache=CACHE_PATH):
        self.cache, self.skills, self.loading, self.game_dir = cache, {}, False, None

    def load(self, game_dir):
        if not game_dir or self.loading or self.game_dir == game_dir:
            return
        self.loading, self.game_dir = True, game_dir
        threading.Thread(target=self._load, args=(game_dir,), daemon=True, name="skill names").start()

    def _load(self, game_dir):
        path = os.path.join(game_dir, SKILL_FILE)
        try:
            stamp = [os.path.getsize(path), int(os.path.getmtime(path))]
            try:
                with open(self.cache, encoding="utf-8") as f:
                    saved = json.load(f)
                if saved.get("stamp") == stamp:
                    self.skills = {int(k): describe(int(k), *v) for k, v in saved["skills"].items()}
                    return
            except (OSError, ValueError, KeyError, TypeError):
                pass
            started = time.monotonic()
            raw = read_skill_file(path)
            self.skills = {k: describe(k, *v) for k, v in raw.items()}
            try:
                atomic_write(self.cache, json.dumps({"stamp": stamp, "skills": {str(k): [n, a[:200]] for k, (n, a)
                                                                                in raw.items()}}, ensure_ascii=False))
            except OSError as e:
                log.debug("skill names not kept: %s", e)
            log.info("skills: %d read in %.1f s", len(self.skills), time.monotonic() - started)
        except Exception as e:
            log.info("can't read the game's skills (%s): casts show their numbers", e)
        finally:
            self.loading = False

    def get(self, number):
        return self.skills.get(number) or Skill(number, f"Skill {number}", None, None)


class Learned:
    """What has been seen: each skill's time to land, and what it did to each character."""

    def __init__(self, path=LEARNED_PATH):
        self.path, self.dirty_at = path, None
        try:
            with open(path, encoding="utf-8") as f:
                saved = json.load(f)
            self.cast_ms = {int(k): float(v) for k, v in saved.get("cast_ms", {}).items()}
            self.damage = {str(c): {int(k): [float(a), int(n)] for k, (a, n) in d.items()}
                           for c, d in saved.get("damage", {}).items()}
        except (OSError, ValueError, AttributeError, TypeError):
            self.cast_ms, self.damage = {}, {}

    @staticmethod
    def _average(old, value, n):
        return value if old is None else old + (value - old) / min(n, 10)     # the latest ten count most

    def saw_cast(self, skill, ms):
        if 100 <= ms <= MOST_CAST_MS:
            self.cast_ms[skill] = self._average(self.cast_ms.get(skill), ms, 3)
            self._changed()

    def saw_damage(self, character, skill, amount):
        if amount <= 0:
            return
        mine = self.damage.setdefault(character, {})
        old, n = mine.get(skill, (None, 0))
        mine[skill] = [self._average(old, amount, n + 1), n + 1]
        self._changed()

    def forget(self, character):
        """Forget what enemy skills did to `character` (it was deleted)."""
        if self.damage.pop(character, None) is not None:
            self._changed()
            self.save(force=True)

    def damage_of(self, character, skill):
        found = self.damage.get(character, {}).get(skill)
        return round(found[0]) if found else None

    def _changed(self):
        self.dirty_at = self.dirty_at or time.monotonic()

    def save(self, force=False):
        """Written at most every few seconds (or now, with `force`)."""
        if self.dirty_at is None or (not force and time.monotonic() - self.dirty_at < 5):
            return
        self.dirty_at = None
        try:
            atomic_write(self.path, json.dumps({
                "cast_ms": {str(k): round(v) for k, v in self.cast_ms.items()},
                "damage": {c: {str(k): [round(a), n] for k, (a, n) in d.items()} for c, d in self.damage.items()}}))
        except OSError as e:
            log.debug("enemy_casts.json not saved: %s", e)


@dataclass
class Cast:
    skill: Skill
    started: float               # time.monotonic() when it was first seen
    expected: float | None       # seconds it takes to land, if learned
    landing: bool
    at_me: bool
    damage: int | None           # about what it did to you before

    def progress(self, now):
        if self.landing:
            return 1.0
        if not self.expected:
            return None
        return max(0.0, min(1.0, (now - self.started) / self.expected))


def read_action(m, record):
    """(phase, skill number, clock, aimed at) of the entity at `record`, or None."""
    try:
        raw = m.read(record + ACTION_AT, AIM_AT - ACTION_AT + 4)
    except Exception:
        return None
    phase = struct.unpack_from("<I", raw, 0)[0] & 0xFF
    skill, clock = struct.unpack_from("<II", raw, SKILL_AT - ACTION_AT)[0], \
        struct.unpack_from("<I", raw, CLOCK_AT - ACTION_AT)[0]
    aim = struct.unpack_from("<i", raw, AIM_AT - ACTION_AT)[0]
    return phase, skill, clock, aim


class Watch:
    """One client's view of its target's casts (TargetFrame.update_cast), several times a second."""

    def __init__(self, book, learned):
        self.book, self.learned = book, learned
        self.cast = None
        self.start_clock = None   # the game clock when the cast shown began (None: not seen begin)
        self.hp_before = None     # your HP while a cast aimed at you was coming
        self.damage_until = None  # (character, skill, ends, HP before, lowest HP seen) after it landed

    def update(self, now, action, me, my_hp, character):
        """`action`: read_action() of the target (None: no target); `me`: your entity number;
        `my_hp`: your HP now (or None). Returns the Cast to show, or None."""
        self._count_damage(now, my_hp)
        if action is None:
            self.cast = None
            return None
        phase, number, clock, aim = action
        if not number or (phase not in CASTING and phase != LANDING):
            self.cast = None
            return None
        new = self.cast is None or self.cast.skill.number != number or \
            (phase in CASTING and clock != self.start_clock)
        if new:
            ms = self.learned.cast_ms.get(number)
            self.cast = Cast(self.book.get(number), now, ms / 1000 if ms else None, phase == LANDING, aim == me,
                             self.learned.damage_of(character, number))
            self.start_clock = clock if phase in CASTING else None
            self.hp_before = None
        cast = self.cast
        cast.at_me = aim == me
        if phase in CASTING and cast.at_me and my_hp is not None:
            self.hp_before = my_hp
        if phase == LANDING and not cast.landing:
            cast.landing = True
            if self.start_clock is not None:         # the game's own clock: exact
                self.learned.saw_cast(number, (clock - self.start_clock) & 0xFFFFFFFF)
            if cast.at_me and self.hp_before is not None:
                self.damage_until = (character, number, now + DAMAGE_WINDOW, self.hp_before, self.hp_before)
        return cast

    def _count_damage(self, now, my_hp):
        if self.damage_until is None:
            return
        character, number, ends, before, lowest = self.damage_until
        if my_hp is not None:
            lowest = min(lowest, my_hp)
        if now < ends:
            self.damage_until = (character, number, ends, before, lowest)
            return
        self.damage_until = None
        self.learned.saw_damage(character, number, before - lowest)
