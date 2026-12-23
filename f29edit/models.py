# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""3D model libraries (RETAL.01 #8-#11).

A model is: 1 byte vertex count - 1, then X, Y, Z signed words per vertex,
then primitives up to a 0x00 byte. Primitives start with a marker byte;
vertex references are words holding the vertex number * 6. Known layouts
(after the AnimaInCorpore/F030F29 notes, checked here against the data):

    04 c v v v      triangle            24 c v v v      triangle
    28 c v v v v    quad                2C n c v*n      polygon of n
    1C c v v        line                20 c v w        point (+ word)
    14 v v v w      triangle, no colour (stands before each 0x0C: a test?)
    0C 01 05 00 08 j j   branch: offset + j is the same target for every
                         0x0C of a model, so the lists are alternatives

c is a colour byte: an index into X.EXE's face colour table (pairs of
palette indices, see game.py). Unknown bytes are skipped by the shortest
run after which the rest of the model parses again, and reported. Models
sit behind a 44-byte object header (LOD distances and colours, not decoded);
the library is scanned for anything that parses.
"""
import struct

COORD_LIMIT = 20000
MAX_VERTS = 200         # the vertex buffer of X.EXE's renderer (0xBC31) holds 200; 0xFF marks a dot
KNOWN = {0x04: (8, 3, 2), 0x24: (8, 3, 2), 0x28: (10, 4, 2), 0x1C: (6, 2, 2), 0x20: (6, 1, 2),
         0x14: (9, 3, 1)}
POLY = 0x2C
HEADER = 44
BRANCH = 0x0C
BRANCH_SIZE = 7
MAX_SKIP = 48


def _known(d, q):
    """-> (size, corners, first ref offset, colour offset or None) or None."""
    m = d[q]
    if m == POLY:
        if q + 1 >= len(d):
            return None
        n = d[q + 1]
        return (3 + 2 * n, n, 3, 2) if 3 <= n <= 16 else None
    k = KNOWN.get(m)
    if not k:
        return None
    size, corners, first = k
    return size, corners, first, (1 if first >= 2 else None)


def _prim(d, q, nv):
    """Primitive at q -> (size, colour, [vertex numbers], colour offset) or
    None if invalid."""
    k = _known(d, q)
    if not k:
        return None
    size, corners, first, col = k
    if q + size > len(d):
        return None
    refs = []
    for j in range(corners):
        r = struct.unpack_from("<H", d, q + first + 2 * j)[0]
        if r % 6 or r // 6 >= nv:
            return None
        refs.append(r // 6)
    return size, (d[q + col] if col is not None else None), refs, (q + col if col is not None else None)


def _branch(d, q):
    """0x0C record at q -> its target, or None."""
    if d[q] != BRANCH or q + BRANCH_SIZE > len(d) or d[q + 4] != 0x08:
        return None
    return q + struct.unpack_from("<H", d, q + 5)[0]


def _parse_list(d, q, nv, skips=2):
    """Primitives from q up to a 0x00 byte -> (prims, unknown, index of the
    0x00, branches) or None. An unknown marker is skipped by the shortest run
    after which the rest parses (at most `skips` such runs)."""
    prims, unknown, branches = [], [], []
    while q < len(d):
        m = d[q]
        if m == 0:
            return (prims, unknown, q, branches) if prims or branches else None
        t = _branch(d, q)
        if t is not None and (prims or branches):
            branches.append(dict(offset=q, target=t, bytes=d[q:q + BRANCH_SIZE].hex(" "), after=len(prims)))
            q += BRANCH_SIZE
            continue
        pr = _prim(d, q, nv)
        if pr:
            size, colour, refs, at = pr
            prims.append(dict(m=m, c=colour, v=refs, at=at, o=q))
            q += size
            continue
        if not (prims or branches) or skips <= 0:
            return None
        for s in range(1, MAX_SKIP):
            rest = _parse_list(d, q + s, nv, skips - 1)
            if rest:
                unknown.append(dict(offset=q, size=s, bytes=d[q:q + s].hex(" ")))
                for b in rest[3]:
                    b["after"] += len(prims)
                return prims + rest[0], unknown + rest[1], rest[2], branches + rest[3]
        return None
    return None


def _starts_model(d, p):
    """A new model (its vertices and a first primitive) begins at p."""
    if p >= len(d):
        return False
    nv = d[p] + 1
    q = p + 1 + 6 * nv
    if nv < 3 or nv > MAX_VERTS or q >= len(d):
        return False
    if any(abs(c) > COORD_LIMIT for c in struct.unpack_from("<%dh" % (3 * nv), d, p + 1)):
        return False
    return _prim(d, q, nv) is not None


def parse_model(d, p):
    """Model at p -> dict or None."""
    if p >= len(d):
        return None
    nv = d[p] + 1
    q = p + 1 + 6 * nv
    if nv < 1 or nv > MAX_VERTS or q >= len(d):
        return None
    verts = [list(struct.unpack_from("<3h", d, p + 1 + 6 * i)) for i in range(nv)]
    if any(abs(c) > COORD_LIMIT for v in verts for c in v):
        return None
    prims, unknown, branches, part = [], [], [], 0

    def done(end):
        return dict(offset=p, end=end, verts=verts, prims=prims, unknown=unknown, parts=part, branches=branches)

    while True:
        lst = _parse_list(d, q, nv)
        if not lst:
            return done(q) if prims else None
        for pr in lst[0]:
            pr["part"] = part
        for b in lst[3]:
            b["part"] = part
            b["after"] += len(prims)
        prims += lst[0]
        unknown += lst[1]
        branches += lst[3]
        part += 1
        q = lst[2] + 1
        # another primitive list over the same vertices (an alternative
        # picked by the 0x0C branches) may follow, ending in its own 0x00
        if _starts_model(d, q):
            return done(q)
        if q + 1 < len(d) and d[q] == 0 and not _starts_model(d, q + 1) and _parse_list(d, q + 1, nv):
            q += 1          # an empty list
            part += 1
        nxt = _parse_list(d, q, nv)
        if not nxt or len(nxt[0]) < 2:
            return done(q)


def parse_library(d):
    """-> dict(models=[...], parsed=bytes covered by models)."""
    models, p, covered = [], 0, 0
    while p < len(d):
        m = parse_model(d, p)
        if m and len(m["verts"]) >= 2:
            if m["offset"] >= HEADER:
                m["header"] = d[m["offset"] - HEADER:m["offset"]].hex(" ")
            models.append(m)
            covered += m["end"] - m["offset"]
            p = m["end"]
        else:
            p += 1
    for i, m in enumerate(models):
        m["index"] = i
        m["unknown_bytes"] = sum(u["size"] for u in m["unknown"])
    return dict(models=models, size=len(d), covered=covered)
