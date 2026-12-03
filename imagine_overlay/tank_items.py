"""The items the game's Material Tank holds: what Store in tank (tank_store.py) may store.

The tank lists every kind it can hold, also the ones a character has none of (an entry at 0), so
its list (tank.py reads it: the tree's item numbers) is the list of storable items. SHIPPED is that
list as read off the game (306 kinds, 2026-12-03, the same on two characters). The devs
rarely make another item storable (about once a year: a farmed "Other" item, like Masakado's Soul
Fragment); the app learns those itself (learn) when any character opens the tank. Items are never
taken off the tank's list.
"""

SHIPPED = frozenset({
    133, 134, 135, 136, 701, 702, 703, 704, 705, 706, 707, 708, 709, 710, 711, 712, 713, 714, 715,
    811, 5246, 5289, 5290, 5291, 5292, 5293, 5294, 5314, 5332, 5333, 5340, 5341, 5342, 5343, 5344,
    5345, 5346, 5347, 5348, 5349, 5350, 5501, 5614, 5615, 5616, 5617, 5618, 5619, 5620, 5621, 5622,
    5623, 5624, 5625, 5626, 5627, 5628, 5629, 5630, 5631, 5632, 5633, 5634, 5635, 5636, 5637, 5638,
    5639, 5640, 5641, 5642, 5643, 5644, 5645, 5646, 5647, 5648, 5649, 5687, 5704, 5705, 5710, 7700,
    12054, 12055, 12138, 12142, 12203, 12380, 12381, 12421, 12422, 12423, 12424, 12425, 12426,
    12427, 12485, 12511, 12515, 12518, 12529, 12530, 12531, 12532, 12533, 12534, 12535, 12536,
    12537, 12538, 12550, 12551, 12658, 12712, 12739, 12740, 12741, 12792, 12832, 12860, 12861,
    12862, 12863, 12864, 12865, 12866, 12867, 12868, 12869, 12886, 12887, 12983, 12984, 12985,
    12986, 12987, 12988, 21379, 21393, 21394, 21395, 21472, 21488, 21590, 21853, 21858, 21859,
    21860, 21941, 21983, 38002, 38039, 38040, 38071, 38106, 38134, 38147, 38159, 38172, 38178,
    38179, 38224, 38229, 40138, 40139, 40140, 40141, 40142, 40143, 40144, 40145, 40146, 40147,
    40148, 40149, 40150, 40151, 40152, 40153, 42101, 42102, 42103, 42104, 42105, 42106, 42107,
    42108, 42109, 42110, 42111, 42112, 42113, 42114, 42115, 42116, 42301, 42302, 42303, 42304,
    42305, 42306, 42307, 42308, 42309, 42310, 42311, 42312, 42313, 42314, 42315, 42501, 42502,
    42503, 42504, 42505, 42701, 42702, 42703, 42704, 42705, 42706, 42707, 42708, 42709, 42710,
    42711, 42712, 42713, 42714, 42715, 42716, 44001, 44002, 44003, 44004, 44005, 44006, 44007,
    44008, 44009, 44010, 44011, 44012, 44013, 44014, 44015, 44016, 44017, 44018, 44019, 44020,
    44021, 44022, 44023, 44024, 44025, 44026, 44027, 44028, 44029, 44030, 44031, 44032, 44033,
    44034, 44035, 44036, 49002, 54984, 54985, 54986, 54987, 54988, 54989, 54990, 54991, 54992,
    54993, 54994, 54995, 54996, 54997, 54998, 54999, 55000, 55001, 55004, 55293, 123472, 123473,
    123474, 123477, 123478, 123490, 123492, 123493, 123494, 123495, 123496, 123498, 123500, 123501,
    130133, 130201, 135000
})
# A tank list is taken to learn from only when it holds nearly all of SHIPPED: something else in
# memory that merely looks like the tank (tank.find_head) can never add an item.
SHARED_AT_LEAST = 0.9


def learn(tree_items, learned=()):
    """The items of the tank list `tree_items` that are neither SHIPPED nor in `learned` yet: new
    storable items. None of them if `tree_items` isn't the tank's (too few of SHIPPED in it)."""
    tree = {int(i) for i in tree_items}
    if len(tree & SHIPPED) < SHARED_AT_LEAST * len(SHIPPED):
        return set()
    return tree - SHIPPED - {int(i) for i in learned}


def storable(learned=()):
    """Every item Store in tank may store: SHIPPED and the ones learned."""
    return SHIPPED | {int(i) for i in learned if str(i).isdigit()}
