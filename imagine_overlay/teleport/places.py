"""The Ariadne's Thread destinations: the game's list, and the hotbar's pictures of them.

The list in the game (its "Choose Destination" window) is grouped: a group heading (Home III,
Dungeons, Shibuya Field, ...) and the places under it. A place is known by its group and its
name, since names repeat (every town has a Terminal, every field a Yagiya). How much of the list
a character has depends on how far along the story it is: KNOWN is the whole list as one
character had it, used until the game shows a character's own (core.read_list).
"""
import os

from ..storage import asset

# (name, is a group heading), in the game's order
KNOWN = [
    ("Home III", True),
    ("Home Point", False),
    ("Terminal", False),
    ("Cathedral of Shadows", False),
    ("Virtual Battle", False),
    ("Community Area", False),
    ("Shinjuku Babel", True),
    ("Elevator Attendant", False),
    ("Central Control Room", False),
    ("North-Side Terminal", False),
    ("South-Side Terminal", False),
    ("Cathedral of Shadows", False),
    ("Community Area", False),
    ("Arcadia", True),
    ("Home Point", False),
    ("Terminal", False),
    ("Cathedral of Shadows", False),
    ("Judah's Temple", False),
    ("Souhonzan", True),
    ("Home Point", False),
    ("Terminal", False),
    ("Cathedral of Shadows", False),
    ("Doukan's Temple", False),
    ("Protopia", True),
    ("Home Point", False),
    ("Terminal", False),
    ("Union Guard Mishio", False),
    ("Cathedral of Shadows", False),
    ("Kakyo Castle", True),
    ("Entrance", False),
    ("Bet Counter", False),
    ("Cultivation Laboratory", False),
    ("Golden Ark Casino", False),
    ("Dungeons", True),
    ("Suginami Tunnels", False),
    ("Nakano Ruins", False),
    ("Shibuya Quartz", False),
    ("Celu Tower", False),
    ("Old Ichigaya Camp", False),
    ("Kagurazaka Zhu Que Cavern", False),
    ("Shinagawa Catacombs", False),
    ("Ueno Mirage", False),
    ("Other Dungeons", True),
    ("Home III Service Entrance", False),
    ("Old Tokyo Metro", False),
    ("Shibuya Metro", False),
    ("TMG Building", False),
    ("Shinjuku Wonder Underground", False),
    ("Nakano Boundless Domain", False),
    ("Limbus Hongo Ichigaya", False),
    ("Limbus Hongo Ueno", False),
    ("Shinagawa Ice Cave", False),
    ("Distortion Floor", False),
    ("Home II\u3000Shinagawa Waterway Route Entrance", False),
    ("Home II\u3000Shibuya Metro Route Entrance", False),
    ("Home II\u3000Old Ichigaya Route Entrance", False),
    ("Mount Kurama", False),
    ("Nakano Camp", False),
    ("Dark Babel", False),
    ("Secret Room Home III", False),
    ("Secret Room Shinjuku Babel", False),
    ("Suginami Sewers", False),
    ("Diaspora", True),
    ("Suginami", False),
    ("Shinagawa", False),
    ("Suginami Field", True),
    ("Home III Camp", False),
    ("Junkerman", False),
    ("Nakano Field", True),
    ("Yagiya", False),
    ("Yaginuma", False),
    ("Obelisk", False),
    ("Chamber of Life", False),
    ("Shibuya Field", True),
    ("Yagiya", False),
    ("Obelisk", False),
    ("Shinjuku Field", True),
    ("Gomory", False),
    ("Ichigaya Field", True),
    ("Yagiya", False),
    ("Obelisk", False),
    ("Shinagawa Field", True),
    ("Yagiya", False),
    ("Ueno Field", True),
    ("Yagiya", False),
    ("Kuchinawa Cave", False),
    ("Kisaragi", False),
    ("Tower of the Dark Priests", False),
    ("Ikebukuro Field", True),
    ("Yagiya", False),
    ("Cathedral of Shadows", False),
    ("Gambler Kino", False),
    ("Herculean Dwarf (West)", False),
    ("Herculean Dwarf (East)", False),
    ("Zoushigaya Cemetery Entrance", False),
]
ICON_SIZE = 96          # the pictures in assets/places are this square

# (group, place) -> its picture in assets/places
ICON_FILES = {
    ("Home III", "Home Point"): "home3_homepoint.png",
    ("Home III", "Terminal"): "home3_terminal.png",
    ("Home III", "Cathedral of Shadows"): "home3_cathedral.png",
    ("Home III", "Virtual Battle"): "home3_virtual_battlel.png",
    ("Home III", "Community Area"): "home3_community_area.png",
    ("Shinjuku Babel", "Elevator Attendant"): "shinjuku_babel_elevator_attendant.png",
    ("Shinjuku Babel", "Central Control Room"): "shinjuku_babel_central_control_room.png",
    ("Shinjuku Babel", "North-Side Terminal"): "shinjuku_babel_north_side_terminal.png",
    ("Shinjuku Babel", "South-Side Terminal"): "shinjuku_babel_south_side_terminal.png",
    ("Shinjuku Babel", "Cathedral of Shadows"): "shinjuku_babel_cathedral.png",
    ("Shinjuku Babel", "Community Area"): "shinjuku_babel_community_area.png",
    ("Arcadia", "Cathedral of Shadows"): "arcadia_cathedral.png",
    ("Souhonzan", "Cathedral of Shadows"): "souhonzan_cathedral.png",
    ("Protopia", "Cathedral of Shadows"): "protopia_cathedral.png",
    ("Dungeons", "Suginami Tunnels"): "suginami_tunnels.png",
    ("Dungeons", "Nakano Ruins"): "Nakano_ruins.png",
    ("Dungeons", "Shibuya Quartz"): "shibuya_quartz.png",
    ("Dungeons", "Celu Tower"): "celu_tower.png",
    ("Dungeons", "Old Ichigaya Camp"): "old_ichigaya_camp.png",
    ("Dungeons", "Kagurazaka Zhu Que Cavern"): "kagurazaka_suzuku_cavern.png",
    ("Dungeons", "Shinagawa Catacombs"): "shinagawa_catacombs.png",
    ("Dungeons", "Ueno Mirage"): "ueno_mirage.png",
    ("Other Dungeons", "Shibuya Metro"): "shibuya_metro.png",
    ("Other Dungeons", "TMG Building"): "TMG_Building.png",
    ("Other Dungeons", "Nakano Boundless Domain"): "nakano_boundless.png",
    ("Other Dungeons", "Home II　Shinagawa Waterway Route Entrance"): "home2_shinagawa.png",
    ("Other Dungeons", "Home II　Shibuya Metro Route Entrance"): "home2_shibuya.png",
    ("Other Dungeons", "Home II　Old Ichigaya Route Entrance"): "home2_ichigaya.png",
    ("Other Dungeons", "Nakano Camp"): "nakano_camp.png",
    ("Other Dungeons", "Dark Babel"): "dark_babel.png",
    ("Other Dungeons", "Suginami Sewers"): "suginami_sewers.png",
    ("Diaspora", "Suginami"): "diaspora_suginami.png",
    ("Diaspora", "Shinagawa"): "diaspora_shinagawa.png",
    ("Nakano Field", "Yagiya"): "nakano_yagiya.png",
    ("Shibuya Field", "Yagiya"): "shibuya_yagiya.png",
    ("Ichigaya Field", "Yagiya"): "ichigaya_yagiya.png",
    ("Ueno Field", "Yagiya"): "ueno_yagiya.png",
    ("Ikebukuro Field", "Yagiya"): "ikebukuro_yagiya.png",
    ("Ueno Field", "Kisaragi"): "kisaragi.png",
    ("Ikebukuro Field", "Gambler Kino"): "gambler_kino.png",
}


def places(entries):
    """[(group, place)] of a list of (name, is a group heading): the places, each with its group."""
    out, group = [], ""
    for name, heading in entries:
        if heading:
            group = name
        else:
            out.append((group, name))
    return out


def key(place):
    """A place as one string, for the settings: "Home III / Home Point"."""
    return f"{place[0]} / {place[1]}"


def from_key(text):
    group, _, name = str(text).partition(" / ")
    return (group, name) if name else None


def label(place):
    """How a place is shown: "Home Point (Home III)"; the Home II entrances without the
    repeated "Home II"."""
    group, name = place
    name = name.replace("　", " ")
    return f"{name} ({group})"


def icon_path(place):
    """Its picture's file: the player's own (own_pictures.py), else the app's; None if none."""
    from .own_pictures import existing
    own = existing(place)
    if own:
        return own
    name = ICON_FILES.get(tuple(place))
    path = asset(os.path.join("places", name.lower())) if name else None
    return path if path and os.path.isfile(path) else None


def index_of(entries, place):
    """Where `place` is in a list of (name, is a group heading), or None if not there."""
    group = ""
    for i, (name, heading) in enumerate(entries):
        if heading:
            group = name
        elif (group, name) == tuple(place):
            return i
    return None
