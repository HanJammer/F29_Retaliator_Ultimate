# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""Object libraries RETAL.01 #8-#11 and what X.EXE knows about them.

A library is a chain of objects: a word with the length of the object
(without that word), the object, the next word ... ended by a 0 word. The
object starts with its header (distances and codes of its levels of
detail, then its models, models.py). The game loads #8 at [FC1A]:0A20 and
the libraries after it (v1 0xECF1-0xED83); the loader 0x4490 numbers the
objects of a library from 0 - the number is the type byte of the placement
records (placement.py): group 0 counts in #9, the mission groups in #10.
#8 holds the player's aircraft and weapons (its first 18 table entries are
kept at [FAD2]), #11 the objects the game makes itself (debris, smoke).

The word at 0x1C of an object (after the length word) is its code: the
game picks the object's behaviour by it (v1 0x4576) and the mission targets
name objects by it - the target table (v1 0xD0A1, 7-byte records: code, X,
Z, number of the name in the list at 0xD02B, which the code at 0xD018
prints) gives the only names of objects the game has.

The words before the code's neighbours: +0x1E the points for destroying the
object (negative for a hospital or a church; v1 0x9930 adds them up), +0x20
its strength (copied to the object in flight, v1 0x4500; a hit takes off
the damage, v1 0x9824, and an object with a negative strength - terrain,
rivers, roads, clouds - cannot be destroyed), +0x22 the wreck it turns into.
"""
import re
import struct

LIBS = (8, 9, 10, 11)
CODE = 0x1C
POINTS = 0x1E
STRENGTH = 0x20
# CFEB: mov bl,[bx+index]; mov si,bx; ... lea si,[bx+si+records]
TARGETS_SIG = re.compile(rb"\x8a\x9f(..)\x8b\xf3\xd1\xe6\x03\xf3\xd1\xe6\x8d\xb0(..)", re.S)
NAMES_SIG = re.compile(rb"\xac\xbe(..)\xe8", re.S)
# 4326: the points after group 0 get the object at cs:[FADA] (an entry of the table at FAD2)
POINT_SIG = re.compile(rb"\xac\x2a\xe4\x8b\xc8\xe3.\x55\x51\xe8..\xc7\x46\x2c..\x2e\x8b\x1e(..)", re.S)
TABLE_SIG = re.compile(rb"\xbf(..)\xb9\x12\x00\xf3\xa5", re.S)


def _u16(b):
    return struct.unpack("<H", b)[0]


def chain(d):
    """-> [(start, end)] of the objects of a library (start = after the length word)."""
    out, p = [], 0
    while p + 2 <= len(d):
        n = _u16(d[p:p + 2])
        if n == 0 or p + 2 + n > len(d):
            break
        out.append((p + 2, p + 2 + n))
        p += 2 + n
    return out


def sizes(d):
    """-> [(length, code)] of the objects of a library: what the game copies of an object when it keeps
    only the types in use (v1 0x4490), and the code at +0x1C."""
    return [(b - a, struct.unpack_from("<H", d, a + CODE)[0] if a + CODE + 2 <= b else None)
            for a, b in chain(d)]


def library(d, lib):
    """Objects of one library with their models (lib = models.parse_library(d)["models"])."""
    objs = []
    for i, (a, b) in enumerate(chain(d)):
        ms = [j for j, m in enumerate(lib) if a <= m["offset"] < b]
        # the full level of detail: the most filled polygons (a far level of a river is 9 lines against the
        # 7 polygons of the near one); in every library it is the last model of the object
        best = max(ms, key=lambda j: (sum(len(p["v"]) >= 3 for p in lib[j]["prims"]), len(lib[j]["prims"]),
                                      len(lib[j]["verts"]))) if ms else None
        code = struct.unpack_from("<H", d, a + CODE)[0] if a + CODE + 2 <= b else None
        points, strength = struct.unpack_from("<hh", d, a + POINTS) if a + STRENGTH + 2 <= b else (None, None)
        objs.append(dict(i=i, offset=a, end=b, code=code, models=ms, best=best, points=points, strength=strength))
    return objs


def targets(img):
    """-> (records [(code, x, z, name number)], address of the name list) or ([], None)."""
    m = TARGETS_SIG.search(img)
    if not m:
        return [], None
    index, base = _u16(m.group(1)), _u16(m.group(2))
    n = NAMES_SIG.search(img, m.end(), m.end() + 80)
    if not n or not base < index <= base + 7 * 64:
        return [], None
    recs = [struct.unpack_from("<hhhB", img, base + 7 * i) for i in range((index - base) // 7)]
    return [(c & 0xFFFF, x, z, k) for c, x, z, k in recs], _u16(n.group(1))


def point_object(img):
    """The object of #8 the game puts on the points after group 0 (4 in both versions) or None."""
    a, b = POINT_SIG.search(img), TABLE_SIG.search(img)
    if not a or not b:
        return None
    k = _u16(a.group(1)) - _u16(b.group(1))
    return k // 2 if 0 <= k < 36 and k % 2 == 0 else None


def names_by_code(img, names):
    """{object code: name} from the mission targets; names = the texts of the name list in order."""
    recs, _ = targets(img)
    out = {}
    for code, _x, _z, k in recs:
        if k < len(names) and code not in out:
            out[code] = names[k]
    return out
