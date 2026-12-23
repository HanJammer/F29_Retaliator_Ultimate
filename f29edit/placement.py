# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""Object placement of a theatre (RETAL.01 #12-#15), as X.EXE reads it:

- group 0, the permanent scenery: 7-byte records - object type, X, Y
  (height, the game's Y grows downwards), Z as signed words - ended by
  0xFF (walker v1 0x4368). The type is the number of an object of the
  library RETAL.01 #9 (objects.py);
- a count byte N and N 6-byte points (X, Y, Z): the game puts object 4 of
  RETAL.01 #8 there (v1 0x4326, [FADA]) - a cloud: one flat polygon of
  about 3600 x 2800 units, the points hang at a height of 3500-4300;
- the mission groups: 7-byte records as in group 0, each group ended by
  0xFF (v1 0x438D picks one by the mission number); the type is an object
  of RETAL.01 #10.

Same units as the 3D models: a model at its record's position stands on
the ground (a control tower 260 high is placed at Y = -130).

Memory (v1 0xECE0, v2 0xEE0F): the placement is read to SS:EA20 (SS =
[FC1C], stack SS:0200-0C00), so it may grow to the end of the segment
(SIZE_MAX); the game itself goes up to 5538 B (Europe). The objects the
placement makes are laid one after another from SS:1006 (51 B a scenery
object, 92-97 B a mission object), far below EA20. The libraries go to
[FC1A]:0A20 - #8 whole, then #9 loaded whole and cut down to the types the
theatre uses, #10 loaded whole and cut down to the types of the mission,
then #11 loaded whole (v1 0xECF1-0xED8E) - so the types a theatre uses
must leave room for that (budget()). The game counts the objects of each
code below 0x97 in a byte (v1 0x450E).
"""
import struct

RECORD = 7
POINT = 6
END = 0xFF
NO_TYPE = -1          # points have no type byte
SIZE_MAX = 0x10000 - 0xEA20
LIB_BASE = 0x0A20     # [FC1A]:0A20, where #8 is loaded
LIB_END = 0x10000
CODE_COUNTED = 0x97   # codes below this are counted in a byte
SCENERY_TYPES = 100   # objects of #9
MISSION_TYPES = 20    # objects of #10


def _group(d, p):
    recs = []
    while p < len(d) and d[p] != END:
        if p + RECORD > len(d):
            return recs, None
        t, x, y, z = struct.unpack_from("<B3h", d, p)
        recs.append([t, x, y, z, p])
        p += RECORD
    return recs, (p + 1 if p < len(d) else None)


def parse(d):
    """-> groups (0 = scenery, then missions), points, size, tail (bytes not understood)."""
    scenery, p = _group(d, 0)
    groups, points = [scenery], []
    if p is not None and p < len(d):
        n = d[p]
        if p + 1 + POINT * n <= len(d):
            points = [[NO_TYPE, *struct.unpack_from("<3h", d, p + 1 + POINT * i), p + 1 + POINT * i]
                      for i in range(n)]
            p += 1 + POINT * n
            while p is not None and p < len(d):
                g, p = _group(d, p)
                groups.append(g)
    tail = d[p:] if p is not None else b""
    return dict(groups=groups, points=points, size=len(d), tail=tail.hex(" "),
                scenery_types=sorted({r[0] for r in groups[0]}),
                mission_types=sorted({r[0] for g in groups[1:] for r in g}))


def build(groups, points):
    """Bytes of a placement from groups (0 = scenery, then missions; records [type, x, y, z, ...]) and
    points ([_, x, y, z, ...]) - parse() read back gives the same records."""
    out = bytearray()
    for i, g in enumerate(groups):
        for r in g:
            out += struct.pack("<B3h", r[0], *r[1:4])
        out.append(END)
        if i == 0:
            if len(points) > 255:
                raise ValueError("points")
            out.append(len(points))
            for r in points:
                out += struct.pack("<3h", *r[1:4])
    return bytes(out)


def budget(p, libs):
    """What a placement p (parse()) needs of the game's memory, against what it has.
    libs: {lib: [(length, code)] of its objects (objects.sizes()), "raw": {lib: unpacked size}}.
    -> dict(size, size_max, lib_end, lib_max, code_count, code_max, problems)."""
    used = {k: sum(n for n, _ in libs[k]) for k in (8,)}
    c9 = sum(libs[9][t][0] for t in p["scenery_types"] if t < len(libs[9]))
    pos = LIB_BASE + used[8] + c9
    # #9 is read whole behind #8 before 0x431A keeps the types in use, #10 and #11 behind those
    lib_end = max(LIB_BASE + used[8] + libs["raw"][9], pos + libs["raw"][10])
    counts = {}
    for r in p["groups"][0]:
        if r[0] < len(libs[9]):
            c = libs[9][r[0]][1]
            counts[c] = counts.get(c, 0) + 1
    worst = 0
    for g in p["groups"][1:] or [[]]:
        c10 = sum(libs[10][t][0] for t in {r[0] for r in g} if t < len(libs[10]))
        lib_end = max(lib_end, pos + c10 + libs["raw"][11])
        mc = dict(counts)
        for r in g:
            if r[0] < len(libs[10]):
                c = libs[10][r[0]][1]
                mc[c] = mc.get(c, 0) + 1
        worst = max([worst] + [n for c, n in mc.items() if c is not None and c < CODE_COUNTED])
    problems = []
    if p["size"] > SIZE_MAX:
        problems.append(("too_big", p["size"], SIZE_MAX))
    if lib_end > LIB_END:
        problems.append(("lib_full", lib_end, LIB_END))
    if worst > 255:
        problems.append(("code_count", worst, 255))
    return dict(size=p["size"], size_max=SIZE_MAX, lib_end=lib_end, lib_max=LIB_END,
                code_count=worst, code_max=255, problems=problems)
