"""Class presets and buff bundles.

A bundle is one watchable entry made of several real status effects: the four -kajas (all of
them must be on), or a buff the game has in several versions (Momentum per element, three
Ironclads), where any one counts. Bundles get IDs above every real status ID and are added to
the status table, so the picker, icons and overlay treat them like any other buff.

Besides the bundles written here, every name the game's status table has more than once (Panic,
Poison, Charm, ...: the same effect from different sources) becomes one bundle when the table is
read (status.merge_same_names): one row in the picker that counts any version. MERGED maps each
of those statuses to its bundle, and canonical() and merge_settings() move IDs onto it.

A class preset lists the buffs a class wants to watch: on the character, on its partner, on
party members, or on the target. ROTATION lists the buffs that belong on the rotation bar.
"""
from dataclasses import dataclass

BUNDLE_BASE = 1_000_000      # bundle IDs start here; real status IDs stay far below
MERGE_BASE = 2_000_000       # same-name bundles: MERGE_BASE + their lowest member's ID
MERGED = {}                  # {status ID: its same-name bundle}, filled when the table is read


@dataclass(frozen=True)
class Bundle:
    name: str
    slots: tuple          # ((alternative IDs), ...): every slot must be on; any ID fills a slot
    description: str

    @property
    def members(self):
        return {sid for slot in self.slots for sid in slot}


def _any(name, ids, what):
    return Bundle(name, (tuple(ids),), what)


BUNDLES = {
    BUNDLE_BASE + 1: Bundle("Kajas (all 4)", ((71, 81), (72, 82), (73, 83), (74, 84)),
                            "Tracks Tarukaja, Sukukaja, Makakaja, and Rakukaja (including their -kajaon "
                            "versions). The group is marked missing if any one of the four is inactive; the "
                            "timer shows the shortest remaining duration."),
    BUNDLE_BASE + 2: _any("Momentum (any element)", (7012, 7013, 7014, 7015, 7016, 7045),
                          "Momentum of any element."),
    BUNDLE_BASE + 3: _any("Full Momentum (any element)", (7125, 7126, 7127, 7128, 7129, 7130),
                          "Full Momentum of any element."),
    BUNDLE_BASE + 4: _any("Arcane Overdrive (any element)", (7065, 7066, 7067, 7068, 7069, 7070),
                          "Arcane Overdrive of any element."),
    BUNDLE_BASE + 5: _any("Ethereal (any element)", (7071, 7072, 7073, 7074, 7075, 7076),
                          "Ethereal of any element."),
    BUNDLE_BASE + 6: _any("Arcane Burn (any element)", (7226, 7227, 7228, 7229, 7230, 7231),
                          "Arcane Burn of any element (put on enemies)."),
    BUNDLE_BASE + 7: _any("Ironclad (any version)", (411, 423, 2262), "Any of the game's Ironclads."),
    BUNDLE_BASE + 8: _any("Assault (any version)", (410, 422, 853), "Any of the game's Assaults."),
    BUNDLE_BASE + 9: _any("Super Armor (any version)", (412, 2270, 2535), "Any of the game's Super Armors."),
    BUNDLE_BASE + 10: _any("Summon Synchro (any version)", (194, 364, 365, 837, 838, 839),
                           "Any of the game's Summon Synchros."),
    BUNDLE_BASE + 11: _any("Offense Up (any version)", (2190, 2261), "Any of the game's Offense Ups."),
    BUNDLE_BASE + 12: _any("Critical Up (any version)", (2191, 2266), "Any of the game's Critical Ups."),
    BUNDLE_BASE + 13: _any("Curse of Four Wounds (any version)", (7050, 7112),
                           "Either of the game's Curses of Four Wounds."),
    BUNDLE_BASE + 14: _any("Movement Speed Up EX (any version)", (160, 185, 551),
                           "Any of the game's Movement Speed Up EX."),
}
KAJAS, MOMENTUM, FULL_MOMENTUM, ARCANE_OVERDRIVE, ETHEREAL, ARCANE_BURN, IRONCLAD, ASSAULT, \
    SUPER_ARMOR, SUMMON_SYNCHRO, OFFENSE_UP, CRITICAL_UP, FOUR_WOUNDS, SPEED_EX = \
    (BUNDLE_BASE + i for i in range(1, 15))


def canonical(sid):
    """The ID to watch for `sid`: its same-name bundle if it has one."""
    return MERGED.get(sid, sid)


def in_rotation(sid):
    """Whether `sid` is a rotation buff (a same-name bundle is one when a version is)."""
    return sid in ROTATION or (sid >= MERGE_BASE and sid in BUNDLES and bool(BUNDLES[sid].members & ROTATION))


SID_LISTS = ("buff_watch_you", "buff_watch_partner", "buff_watch_party", "buff_watch_target",
             "buff_hidden_you", "buff_hidden_partner", "buff_show_off")


def merge_settings(settings):
    """Move a character's watched IDs onto their same-name bundles; True if anything changed."""
    if not MERGED:
        return False
    changed = False
    for key in SID_LISTS:
        old = settings.get(key)
        if not isinstance(old, list):
            continue
        new = list(dict.fromkeys(canonical(sid) for sid in old))
        if new != old:
            settings[key], changed = new, True
    place = settings.get("buff_place")
    if isinstance(place, dict):
        new = {}
        for key, value in place.items():
            new.setdefault(str(canonical(int(key))) if key.isdigit() else key, value)
        if new != place:
            settings["buff_place"], changed = new, True
    return changed


def pick(bundle, current):
    """The member of `bundle` that decides its state, given {status ID: seconds left or None}
    of what is on: the one running out first among the slots' longest-lasting members. None
    when a slot has nothing on."""
    lasting = lambda sid: float("inf") if current[sid] is None else current[sid]
    chosen = []
    for slot in bundle.slots:
        on = [sid for sid in slot if sid in current]
        if not on:
            return None
        chosen.append(max(on, key=lasting))
    return min(chosen, key=lasting)


# ---------------------------------------------------------------- what goes where

# Rotation buffs: always on the rotation bar (unless moved by hand), the character's and the
# demon's versions alike.
ROTATION = frozenset({
    7032, 7033, 7031, 7059, 7030, 7236, 7237, ARCANE_OVERDRIVE, *BUNDLES[ARCANE_OVERDRIVE].members,
    MOMENTUM, *BUNDLES[MOMENTUM].members, FULL_MOMENTUM, *BUNDLES[FULL_MOMENTUM].members,
    7238, 7010, 7239, 7044, 7240, 7232, 7241, 7064, 7090, 7114, 7116, 7117, 7115, 7118, 7111, 7233,
    7113, 7077, 7121, 7242, 7122, 7235, 7034, 7035, 7124, 7036,
})
# What Enhancement and Support Bullet keep up on themselves and on the party: Assault,
# Ironclad, Element Up, Physical Enhancement, Ability Boost, Offense Up, Critical Up, Intensive
# Break Enhancement, Gracious HP/MP Regen, Fleetfoot Aura, Tetrakarn, Makarakarn, Hero's
# Radiance, Doping.
TEAM = (ASSAULT, IRONCLAD, 2192, 7024, 904, OFFENSE_UP, CRITICAL_UP, 7025, 7038, 7039, 7020, 101, 102,
        7085, 7022)
# Only on the party: Break Bullet, Grit, Full Grit.
PARTY_ONLY = (7234, 7042, 7043)
# Only ever on enemies: the three hexes (in this server's table: Close-Range, Long-Range and
# Spell Guard Crushed), Curse of Four Wounds, Damage Hex, Lifebreak, Arcane Burn.
ENEMY = (7100, 7101, 7102, FOUR_WOUNDS, 7110, 7245, ARCANE_BURN)
# Every new character watches these on itself, as reminders (shown while off): Movement Speed
# Up EX and Hustle Boost (from a Hustle Drink).
STARTING_BUFFS = (SPEED_EX, 635)
PRESETS_VERSION = 2      # raised when the presets change: characters get the new ones once


# ---------------------------------------------------------------- classes

@dataclass(frozen=True)
class Class:
    key: str
    name: str
    you: tuple = ()           # (status ID, or (status ID, class key it needs too)), ...
    partner: tuple = ()
    party: tuple = ()         # kept up on party members
    target: tuple = ()        # put on enemies
    demon_option: bool = False   # offer "also watch these on my demon"
    note: str = ""

    @property
    def supports(self):
        """A class that keeps buffs up on others: its party frames are on."""
        return bool(self.party)


# Two of Demolition Dash's buffs, Destructive Mind and Einheri, aren't in this server's status
# table under those names, so they aren't listed.
CLASSES = [
    Class("vanguard", "Vanguard", you=(7122, 7121, 7034, 7035, 7044, 7124, 7031, 7036)),
    Class("sharpshooter", "Sharpshooter", you=(7064,)),
    Class("magic_bullet", "Magic Bullet",
          you=(7006, 7089, 7098, (MOMENTUM, "essence_of_magic"), (7111, "curse_of_the_wretched"))),
    Class("enhancement", "Enhancement", demon_option=True,
          you=TEAM + (7083, KAJAS, 7084), party=TEAM,
          note="Also watched on your party (party frames)."),
    Class("curse_of_the_wretched", "Curse of the Wretched", you=(7111, 7232)),
    Class("demolition_dash", "Demolition Dash",
          you=(MOMENTUM, 7032, 7059, 7090, 7116, 7115, 7114, FULL_MOMENTUM, 7117, 7118)),
    Class("ashes_and_dust", "Ashes and Dust", you=(7042, 7043, 7064, 7124, 7044, 7062)),
    Class("sanguine_contract", "Sanguine Contract",
          partner=(SUPER_ARMOR, 7027, 7028, 7046, 7047, 7048, 7238, 7239, 7240, 7241, SUMMON_SYNCHRO,
                   7084, 7077, 7090, 7116, 7032, 7121, 7089, 7042, MOMENTUM),
          note="All of these are your demon's buffs."),
    Class("support_bullet", "Support Bullet",
          you=TEAM, party=TEAM + PARTY_ONLY + (7113, (7111, "curse_of_the_wretched")),
          note="Also watched on your party (party frames)."),
    Class("essence_of_magic", "Essence of Magic",
          you=(MOMENTUM, FULL_MOMENTUM, ARCANE_OVERDRIVE, 7113, 7010, ETHEREAL),
          target=(ARCANE_BURN,), note="Arcane Burn: watched on your target."),
    Class("berserker", "Berserker", you=(7032, 7030, 7031, 7059, 7236)),
    # For characters that don't fight much: no buffs picked for them; choose your own.
    Class("other", "Synther / SIer / Crafter / Other",
          note="No buffs are selected by default. Choose the buffs you want to track under Choose Buffs."),
]
BY_KEY = {c.key: c for c in CLASSES}
LISTS = ("you", "partner", "party", "target")


def _resolve(entries, chosen):
    out = []
    for entry in entries:
        sid, needs = entry if isinstance(entry, tuple) else (entry, None)
        if needs is None or needs in chosen:
            out.append(sid)
    return out


def preset_watch(classes, demon_classes):
    """{"you" | "partner" | "party" | "target": [IDs]} for the chosen class keys; the classes in
    `demon_classes` also put their own buffs on the partner's list. Any class watches the
    enemy-only debuffs on the target."""
    chosen = set(classes)
    lists = {who: [] for who in LISTS}
    for c in CLASSES:
        if c.key not in chosen:
            continue
        you = _resolve(c.you, chosen)
        lists["you"] += you
        lists["partner"] += _resolve(c.partner, chosen) + (you if c.demon_option and c.key in demon_classes else [])
        lists["party"] += _resolve(c.party, chosen)
        lists["target"] += _resolve(c.target, chosen)
    if chosen:
        lists["target"] += ENEMY
    return {who: list(dict.fromkeys(canonical(sid) for sid in ids)) for who, ids in lists.items()}


def supports(classes):
    """Whether any of these classes buffs others (Enhancement, Support Bullet)."""
    return any(BY_KEY[k].supports for k in classes if k in BY_KEY)


def apply_classes(settings, classes, demon_classes):
    """Change a character's watched buffs from its previous class choice to this one: buffs the
    old classes added go, the new classes' buffs come, and buffs picked by hand stay. The party
    frames are on for a class that buffs others, off otherwise."""
    old = preset_watch(settings.get("classes", []), settings.get("classes_demon", []))
    new = preset_watch(classes, demon_classes)
    for who in LISTS:
        watch = settings.get(f"buff_watch_{who}", [])
        kept = [sid for sid in watch if sid not in old[who] or sid in new[who]]
        settings[f"buff_watch_{who}"] = kept + [sid for sid in new[who] if sid not in kept]
        if f"buff_hidden_{who}" in settings:
            settings[f"buff_hidden_{who}"] = [sid for sid in settings[f"buff_hidden_{who}"]
                                              if sid in settings[f"buff_watch_{who}"]]
    if new["partner"]:
        settings["buffs_partner"] = True
    settings["party_enabled"] = settings["party_debuffs"] = supports(classes)
    settings["classes"] = [c.key for c in CLASSES if c.key in set(classes)]
    settings["classes_demon"] = [k for k in settings["classes"] if k in set(demon_classes)
                                 and BY_KEY[k].demon_option]
    settings["classes_asked"] = True
    settings["presets_version"] = PRESETS_VERSION
