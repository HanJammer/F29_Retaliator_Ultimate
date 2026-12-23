# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""Edits: palettes and face colours (X.EXE), model vertices and face
colours, a whole new model from an OBJ, object placement. Each function
checks its input and returns either X.EXE patches [(image offset, bytes)]
or the new bytes of a resource; mod.apply() writes them."""
import math
import re
import struct

from f29edit import models
from f29edit.game import GameError

OBJ_SCALE = 100         # 1 OBJ unit = 100 game units
INT16 = (-32768, 32767)


def _int(v, lo, hi, what):
    """A whole number lo..hi (JSON may bring 5.0) or GameError."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v) or not lo <= v <= hi:
        raise GameError("bad_value", what, v)
    return int(v)


# ---- X.EXE tables --------------------------------------------------------

def palette_patches(g, n, rgb, ega=None):
    """Palette n (1-based, as Game.palettes) -> X.EXE patches. A colour of a
    theatre palette that the game does not fill itself lives in the base
    palette, so it changes there (and in the base's other theatres)."""
    if not 1 <= n <= len(g.palettes):
        raise GameError("no_palette", n)
    old, src = g.palettes[n - 1], g.pal_src[n - 1]
    if len(rgb) != 16 or (ega is not None and len(ega) != 16):
        raise GameError("bad_value", "palette", len(rgb))
    out = []
    for k in range(16):
        c = [_int(v, 0, 255, "rgb") for v in rgb[k]]
        if len(c) != 3:
            raise GameError("bad_value", "rgb", rgb[k])
        if c != list(old["rgb"][k]):
            out.append((src[k][0], bytes(c)))
        if ega is not None:
            e = _int(ega[k], 0, 15, "ega")
            if e != old["ega"][k]:
                at, mask = src[k][1], src[k][2]
                out.append((at, bytes([e if mask == 0xFF else (g.img[at] & 0xF0) | e])))
    return out


def face_colour_patches(g, pairs):
    """The 34 face colour pairs (palette index, palette index) -> patches."""
    if g.fc_at is None:
        raise GameError("no_face_colours")
    if len(pairs) != len(g.face_colours):
        raise GameError("bad_value", "pairs", len(pairs))
    data = bytes(_int(v, 0, 255, "pair") for p in pairs for v in p)
    if len(data) != 2 * len(g.face_colours):
        raise GameError("bad_value", "pairs", len(data))
    return [(g.fc_at, data)]


# ---- models --------------------------------------------------------------

def _model(lib, i):
    if not 0 <= i < len(lib["models"]):
        raise GameError("no_model", i)
    return lib["models"][i]


def model_bytes(data, i, verts=None, colours=None, ncol=34, lib=None):
    """Library bytes with model i changed: verts [[x, y, z]] (all of them),
    colours [face colour or None per primitive]. The library must parse the
    same way after."""
    lib = lib or models.parse_library(data)
    m = _model(lib, i)
    d = bytearray(data)
    if verts is not None:
        if len(verts) != len(m["verts"]):
            raise GameError("bad_count", "verts", len(verts), len(m["verts"]))
        lim = models.COORD_LIMIT
        for k, v in enumerate(verts):
            if len(v) != 3:
                raise GameError("bad_value", "vertex", v)
            struct.pack_into("<3h", d, m["offset"] + 1 + 6 * k, *(_int(c, -lim, lim, "coord") for c in v))
    prims = m["prims"]
    if colours is not None and len(colours) != len(prims):
        raise GameError("bad_count", "colours", len(colours), len(prims))
    for k, pr in enumerate(prims):
        if colours is not None and colours[k] is not None and pr["at"] is not None:
            d[pr["at"]] = _int(colours[k], 0, ncol - 1, "colour")
    new = bytes(d)
    if new == data:
        return data
    after = models.parse_library(new)
    shape = [(x["offset"], x["end"], len(x["prims"])) for x in lib["models"]]
    if [(x["offset"], x["end"], len(x["prims"])) for x in after["models"]] != shape:
        raise GameError("model_broken", i)
    return new


def obj_export(m, name):
    """A model as Wavefront OBJ: Y up (the game's Y grows downwards), 1 unit
    = 100 game units, one material per face colour (c00-c33)."""
    out = ["# F-29 Retaliator model %s: %d vertices, %d primitives in %d list(s)" %
           (name, len(m["verts"]), len(m["prims"]), m["parts"]),
           "# keep the vertex count and order; faces are matched by their vertices,",
           "# colours by material name (cNN = face colour NN of X.EXE); points are",
           "# written as 'l n n' so that modellers keep their vertices",
           "o %s" % name]
    out += ["v %g %g %g" % (x / OBJ_SCALE, -y / OBJ_SCALE, z / OBJ_SCALE) for x, y, z in m["verts"]]
    mtl, face = None, False
    used = set()
    for pr in m["prims"]:
        cur = "c%02d" % pr["c"] if pr["c"] is not None else "none"
        line = len(pr["v"]) < 3
        if cur != mtl or (line and face):      # a line after a face gets its own usemtl
            out.append("usemtl " + cur)
            mtl = cur
        face = not line
        v = pr["v"] * 2 if len(pr["v"]) == 1 else pr["v"]
        used.update(v)
        out.append(("l " if line else "f ") + " ".join(str(k + 1) for k in v))
    rest = [k for k in range(len(m["verts"])) if k not in used]
    if rest:                                    # unused vertices: keep them in the file
        out.append("usemtl none")
        out += ["l %d %d" % (k + 1, k + 1) for k in rest]
    return "\n".join(out) + "\n"


def _winding(v):
    """Vertex numbers from the smallest, keeping the order around the face."""
    k = v.index(min(v))
    return tuple(v[k:] + v[:k])


def _match(prims, recs):
    """(primitive, record) pairs: the same vertices in the same order first,
    then the same vertex set. Modellers keep one face of several on the same
    vertices (a two-sided fin, the same face in several lists): such a face
    also colours the other primitives on its vertices that had its colour,
    the ones that had another colour keep theirs."""
    by_wind, by_set = {}, {}
    for r in recs:
        by_wind.setdefault(_winding(list(r[0])), []).append(r)
        by_set.setdefault(frozenset(r[0]), []).append(r)
    used, got = set(), {}
    for step in (lambda p: by_wind.get(_winding(list(p["v"]))), lambda p: by_set.get(frozenset(p["v"]))):
        for k, p in enumerate(prims):
            if k in got:
                continue
            r = next((r for r in step(p) or () if id(r) not in used), None)
            if r is not None:
                used.add(id(r))
                got[k] = r
    first = {}                              # record -> colour of its first primitive
    for k in sorted(got):
        first.setdefault(id(got[k]), prims[k]["c"])
    for k, p in enumerate(prims):
        if k not in got:
            r = next((r for r in by_set.get(frozenset(p["v"]), ()) if first.get(id(r)) == p["c"]), None)
            if r is not None:
                got[k] = r
    return sorted(got.items())


def _obj_read(text):
    """OBJ text -> (verts in game units with the OBJ's Y, [(refs, material number or None, kind, material
    name)]). kind is "f" for a face, "l" for a line or point; a line after a face without a new usemtl
    gets no material (Blender writes edges last, with no material)."""
    verts, recs, mtl, name, fresh = [], [], None, None, True
    for line in text.splitlines():
        w = line.split()
        if not w:
            continue
        if w[0] == "v" and len(w) >= 4:
            try:
                verts.append([int(round(float(c) * OBJ_SCALE)) for c in w[1:4]])
            except ValueError:
                raise GameError("bad_obj", line) from None
        elif w[0] == "usemtl":
            name = w[1] if len(w) > 1 else ""
            mt = re.match(r"c(\d+)", name)
            mtl = int(mt.group(1)) if mt else None      # c05.001 -> 5
            fresh = True
        elif w[0] in ("f", "l", "p"):
            try:
                refs = [int(x.split("/")[0]) for x in w[1:]]
            except ValueError:
                raise GameError("bad_obj", line) from None
            refs = [r - 1 if r > 0 else len(verts) + r for r in refs]
            if any(not 0 <= r < len(verts) for r in refs):
                raise GameError("bad_obj", line)
            if w[0] == "f":
                fresh = False
                recs.append((refs, mtl, "f", name))
            else:
                recs.append((refs, mtl if fresh else None, "l", name if fresh else None))
    return verts, recs


def obj_fits(m, text):
    """True when the OBJ has the model's vertices (count) and only its faces (every face of the file
    is a primitive of the model): then obj_import() changes the model in place, otherwise the OBJ is
    a new shape for obj_model()."""
    verts, recs = _obj_read(text)
    if len(verts) != len(m["verts"]):
        return False
    have = {frozenset(p["v"]) for p in m["prims"]}
    return all(frozenset(r) in have for r, _c, kind, _n in recs if kind == "f")


def obj_import(m, text):
    """OBJ text -> (verts, colours, report). Vertices by count and order;
    each primitive takes the colour of the face with the same vertices
    (in order when the file has them all, otherwise see _match). Lines after a face without a new
    usemtl keep their colour: Blender writes edges last, with no material."""
    verts, recs = _obj_read(text)
    recs = [(r, c) for r, c, _k, _n in recs]
    if len(verts) != len(m["verts"]):
        raise GameError("bad_count", "verts", len(verts), len(m["verts"]))
    verts = [[x, -y, z] for x, y, z in verts]
    prims = m["prims"]
    colours = [None] * len(prims)
    in_order = len(recs) >= len(prims) and all(set(r) == set(p["v"]) for (r, _), p in zip(recs, prims))
    matched = 0
    if in_order:
        pairs = list(zip(range(len(prims)), recs))
    else:
        pairs = _match(prims, recs)
    for k, (_refs, c) in pairs:
        matched += 1
        if prims[k]["c"] is not None and c is not None:
            colours[k] = c
    return verts, colours, dict(matched=matched, prims=len(prims), records=len(recs))


# ---- a whole new model ------------------------------------------------------
# What X.EXE can draw (renderer 0xBC31..0xC35C in v1, see ANALIZA): the vertices are turned into a
# buffer of 200 entries at [FC1A]:0000 (a second array starts at +0x4B0), a filled polygon goes through
# a corner buffer at cs:FA80 that ends at the object table cs:FAD2 (8 bytes a corner, and clipping at
# the near plane can add one) and the filler draws convex polygons only. Faces are drawn in the order
# of the model, each one only from its front (counter-clockwise seen from outside, as Blender writes
# them); nothing sorts them.

MAX_VERTS = 200
MAX_CORNERS = 8         # the game's own models have at most 8
POINT_SIZE = 1000       # the word of a point record (0x20) of an imported point
PLANAR = 0.05           # a face further than this (times its size) from its plane is split into triangles


def _sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _normal(P):
    """Newell's normal of a polygon (not normalised)."""
    n = [0.0, 0.0, 0.0]
    for a, b in zip(P, P[1:] + P[:1]):
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    return n


def _convex(P, n):
    """Seen along n the polygon is convex and goes round once (nearly straight corners allowed)."""
    turn = 0.0
    for k in range(len(P)):
        a, b = _sub(P[k], P[k - 1]), _sub(P[(k + 1) % len(P)], P[k])
        a = _sub(a, [n[j] * _dot(a, n) / _dot(n, n) for j in range(3)])     # onto the plane
        b = _sub(b, [n[j] * _dot(b, n) / _dot(n, n) for j in range(3)])
        la, lb = math.sqrt(_dot(a, a)), math.sqrt(_dot(b, b))
        if not la or not lb:
            continue
        if _dot(_cross(a, b), n) / (la * lb * math.sqrt(_dot(n, n))) < -0.01:
            return False
        turn += math.acos(max(-1.0, min(1.0, _dot(a, b) / (la * lb))))
    return abs(turn - 2 * math.pi) < 1e-2


def _planar(P, n):
    ln = math.sqrt(_dot(n, n))
    if not ln:
        return False
    size = max(math.dist(p, P[0]) for p in P) or 1.0
    return all(abs(_dot(_sub(p, P[0]), n)) / ln <= PLANAR * size for p in P)


def _ears(refs, V, n):
    """Triangles of a simple polygon (ear clipping around normal n), corners in its order."""
    idx = list(refs)
    out = []

    def inside(p, a, b, c):
        return all(_dot(_cross(_sub(y, x), _sub(p, x)), n) >= 0 for x, y in ((a, b), (b, c), (c, a)))

    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = V[i0], V[i1], V[i2]
            if _dot(_cross(_sub(b, a), _sub(c, b)), n) <= 0:
                continue
            if any(inside(V[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            out.append([i0, i1, i2])
            del idx[k]
            break
        else:
            break               # no ear: a self-crossing face - fall back to a fan
    if len(idx) > 3:
        out += [[idx[0], idx[k], idx[k + 1]] for k in range(1, len(idx) - 1)]
    elif len(idx) == 3:
        out.append(idx)
    return out


def _faces(refs, V):
    """A face of the OBJ -> faces the game can fill: convex, flat, 3..MAX_CORNERS corners."""
    P = [V[r] for r in refs]
    n = _normal(P)
    if len(refs) == 3:
        return [refs]
    if not _dot(n, n):
        return []
    if _planar(P, n) and _convex(P, n):
        out, k = [], 1
        while k < len(refs) - 1:            # a fan of pieces of up to MAX_CORNERS corners
            piece = [refs[0]] + refs[k:k + MAX_CORNERS - 1]
            out.append(piece)
            k += MAX_CORNERS - 2
        return out
    return _ears(refs, V, n)


def obj_model(text, default_colour, ncol=34):
    """OBJ text -> (model bytes, report): a new model for the game. Vertices: Y up, 1 unit = 100 game
    units (as obj_export); unused ones are dropped. Faces: material cNN gives face colour NN, any other
    material (or none) default_colour; faces that are not flat or convex, or have more than MAX_CORNERS
    corners, are split. Lines become lines (0x1C), a line from a vertex to itself a point (0x20).
    Material "none" (obj_export writes it for the game's visibility tests and kept vertices) is skipped.
    The faces keep the order of the file: the game draws them in that order."""
    raw, recs = _obj_read(text)
    V = [[x, -y, z] for x, y, z in raw]
    prims, default, split = [], 0, 0
    for refs, mtl, kind, name in recs:
        if name == "none":
            continue
        refs = [r for k, r in enumerate(refs) if k == 0 or r != refs[k - 1]]
        if kind == "f" and len(refs) > 1 and refs[-1] == refs[0]:
            refs = refs[:-1]
        c = mtl if mtl is not None and 0 <= mtl < ncol else default_colour
        if kind == "f" and len(refs) >= 3:
            default += c != mtl
            parts = _faces(refs, V)
            split += len(parts) > 1
            prims += [(0x24 if len(f) == 3 else 0x28 if len(f) == 4 else 0x2C, c, f) for f in parts]
        elif len(refs) >= 2:
            prims += [(0x1C, c, [a, b]) for a, b in zip(refs, refs[1:])]
        elif refs and kind == "l" and mtl is not None:
            prims.append((0x20, c, refs[:1]))
    if not any(p[0] != 0x20 for p in prims):
        raise GameError("obj_empty")
    used = sorted({r for p in prims for r in p[2]})
    if len(used) > MAX_VERTS:
        raise GameError("too_many_verts", len(used), MAX_VERTS)
    new = {r: k for k, r in enumerate(used)}
    lim = models.COORD_LIMIT
    out = bytearray([len(used) - 1])
    for r in used:
        out += struct.pack("<3h", *(_int(int(round(c)), -lim, lim, "coord") for c in V[r]))
    for m, c, refs in prims:
        w = b"".join(struct.pack("<H", 6 * new[r]) for r in refs)
        if m == 0x2C:
            out += bytes([m, len(refs), c]) + w
        elif m == 0x20:
            out += bytes([m, c]) + w + struct.pack("<H", POINT_SIZE)
        else:
            out += bytes([m, c]) + w
    out.append(0)
    faces = sum(p[0] in (0x24, 0x28, 0x2C) for p in prims)
    return bytes(out), dict(verts=len(used), faces=faces, prims=len(prims), default=default,
                            default_colour=default_colour, split=split)


def model_replace(data, i, new_model, lib=None):
    """Library bytes with model i replaced by new_model (bytes from obj_model()). The model's object
    grows or shrinks with it: its length word, the offsets of its levels of detail that point past
    the model, and its size in the header (+22: half of X, Y, Z, as large as its largest model).
    -> new library bytes; GameError when the library would not read back the same way."""
    from f29edit import objects
    lib = lib or models.parse_library(data)
    m = _model(lib, i)
    a = next(((s, e) for s, e in objects.chain(data) if s <= m["offset"] < e), None)
    if a is None:
        raise GameError("model_broken", i)
    start, end = a
    delta = len(new_model) - (m["end"] - m["offset"])
    d = bytearray(data[:m["offset"]] + new_model + data[m["end"]:])
    struct.pack_into("<H", d, start - 2, end - start + delta)
    for k in range(4):                              # levels of detail (0xBBA3)
        e = start + 6 + 4 * k
        t = e + struct.unpack_from("<h", d, e + 2)[0]
        if t >= m["end"]:
            struct.pack_into("<h", d, e + 2, t + delta - e)
        elif m["offset"] < t:
            raise GameError("model_broken", i)
    after = models.parse_library(bytes(d))
    mine = [x for x in lib["models"] if start <= x["offset"] < end]
    ext = [0, 0, 0]
    for x in after["models"]:
        if start <= x["offset"] < end + delta:
            for v in x["verts"]:
                ext = [max(e, abs(c)) for e, c in zip(ext, v)]
    struct.pack_into("<3h", d, start + 22, *ext)
    new = bytes(d)
    after = models.parse_library(new)

    def shape(x, shift=0):
        return (x["offset"] + shift, len(x["verts"]), [(p["m"], p["c"], p["v"]) for p in x["prims"]])

    want = [shape(x, delta if x["offset"] > m["offset"] else 0) for x in lib["models"]]
    got = [shape(x) for x in after["models"]]
    mm = models.parse_model(new_model + b"\0" * 8, 0)
    if (len(got) != len(want) or got[:i] != want[:i] or got[i + 1:] != want[i + 1:] or not mm
            or got[i] != (m["offset"], len(mm["verts"]), [(p["m"], p["c"], p["v"]) for p in mm["prims"]])
            or len(objects.chain(new)) != len(objects.chain(data)) or not mine):
        raise GameError("model_broken", i)
    return new


# ---- placement -------------------------------------------------------------

def placement_bytes(data, records):
    """records: [type, x, y, z, offset] as placement.parse() gives them (any
    subset, offsets unchanged; points have type -1 and keep it) -> new bytes."""
    from f29edit import placement
    p = placement.parse(data)
    known = {r[4] for g in p["groups"] for r in g}
    points = {r[4] for r in p["points"]}
    d = bytearray(data)
    for rec in records:
        if len(rec) < 5 or (rec[4] not in known and rec[4] not in points):
            raise GameError("bad_value", "record", rec)
        x, y, z = (_int(v, INT16[0], INT16[1], "coord") for v in rec[1:4])
        if rec[4] in points:
            struct.pack_into("<3h", d, rec[4], x, y, z)
        else:
            struct.pack_into("<B3h", d, rec[4], _int(rec[0], 0, 254, "type"), x, y, z)
    return bytes(d)


def _placement_checked(groups, points, libs):
    """Placement bytes, refused when the game has no room for them (placement.budget())."""
    from f29edit import placement
    new = placement.build(groups, points)
    for code, *args in placement.budget(placement.parse(new), libs)["problems"]:
        raise GameError("placement_" + code, *args)
    return new


def placement_add(data, group, rec, libs):
    """Add an object at the end of a group: group 0 scenery, -1 the points (clouds), 1.. a mission;
    rec = [type, x, y, z] (the type is ignored for a point). -> (new bytes, offset of the new record)."""
    from f29edit import placement
    p = placement.parse(data)
    groups, points = p["groups"], p["points"]
    x, y, z = (_int(v, INT16[0], INT16[1], "coord") for v in rec[1:4])
    if group == -1:
        if len(points) >= 255:
            raise GameError("placement_points_full", 255)
        points.append([placement.NO_TYPE, x, y, z])
    elif 0 <= group < len(groups):
        limit = placement.SCENERY_TYPES if group == 0 else placement.MISSION_TYPES
        groups[group].append([_int(rec[0], 0, limit - 1, "type"), x, y, z])
    else:
        raise GameError("bad_value", "group", group)
    new = _placement_checked(groups, points, libs)
    q = placement.parse(new)
    added = q["points"][-1] if group == -1 else q["groups"][group][-1]
    return new, added[4]


def placement_delete(data, offset, libs):
    """Remove the record or point at offset. -> new bytes (shorter by 7 or 6)."""
    from f29edit import placement
    p = placement.parse(data)
    groups = [[r for r in g if r[4] != offset] for g in p["groups"]]
    points = [r for r in p["points"] if r[4] != offset]
    if sum(map(len, groups)) + len(points) == sum(map(len, p["groups"])) + len(p["points"]):
        raise GameError("bad_value", "record", offset)
    return _placement_checked(groups, points, libs)
