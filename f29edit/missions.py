# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""Missions of X.EXE: what makes a mission won, its score and its name.

The mission number [F3A2] is shared by the theatres: 0x438D takes the
theatre's base from the bytes at 0x43C3 (theatre 0-3 = Arizona, Pacific,
Middle East, Europe: 44, 54, 69, 1) and skips as many placement groups, so
missions 1-43 are Europe, 44-53 Arizona, 54-68 Pacific, 69-97 Middle East;
98 builds a group of its own (docs/ANALIZA.md).

Won (v1 0x993E, called after the flight and while flying): the word at
table + 2 * mission points at a script, a list of conditions that must all
hold, ended by FF and the mission's score (after the flight 0xF58D gives
2 x score x a factor of the pilot's rank, 25-175, for a win):

    nn kk kk        at least nn (< 0x80) objects of code kk destroyed
                    (counter [2F8A + code], codes below 0x97)
    FE kk kk        no object of code kk left ([3021 + code])
    FD kk kk xx xx zz zz    the object of code kk placed at x, z destroyed
                    (found in the lists of destroyed objects [2E62],
                    [2E66]; x and z with the top bit flipped, as 0x4576
                    keeps them; any byte 80-FD works the same)
    FF ss           the end: won, score ss

The scripts of missions 1-98 lie one after the other (v1 0x99A2-0x9C7D,
731 bytes); the editor lays them out again in those bytes (the same script
once when they do not fit otherwise) and writes the table. Right after
them, before the table, is the script of the head-to-head game
(FD 0000 0000 0000 at 0x9C7D, its target written in at run time from
0xCFFB; its FF 00 is the table's word 0): left alone. The names are one
list of 97 texts (v1 0x8C10), name n - 1 for mission n; mission 98 (a
group of its own, 0x43E0) has none.
"""
import re
import struct

from f29edit.game import GameError

COUNT = 98
THEATRES = ("ARIZONA", "PACIFIC", "MIDDLE EAST", "EUROPE")
PLACEMENT = 12                  # theatre t places its objects in RETAL.01 #12 + t
CODES = 0x97                    # the game counts objects of codes below this (0x450E)
MAX_CONDS = 64                  # conditions of one mission the editor reads and writes
DUEL = 7                        # the head-to-head script before the table: FD and its target (0xCFFB)
# 993E: mov bl,[mission]; sub bh,bh; shl bx,1; mov si,[bx+table]; lodsb; cmp al,0FEh
SCRIPT_SIG = re.compile(rb"\x8a\x1e(..)\x2a\xff\xd1\xe3\x8b\xb7(..)\xac\x3c\xfe", re.S)
# 88A5: mov [mission],al; dec ax; mov si,names; call
NAMES_SIG = re.compile(rb"\xa2(..)\x48\xbe(..)\xe8", re.S)
# 439D: mov bx,[theatre]; sub ah,[bx+bases]; push ss; pop ds
BASES_SIG = re.compile(rb"\x8b\x1e(..)\x2a\xa7(..)\x16\x1f", re.S)


def _u16(b):
    return struct.unpack("<H", b)[0]


def find(img):
    """-> dict(table, start, end, names, bases) of the image, or None."""
    m, n, b = SCRIPT_SIG.search(img), NAMES_SIG.search(img), BASES_SIG.search(img)
    if not (m and n and b):
        return None
    table, names, bases = _u16(m.group(2)), _u16(n.group(2)), _u16(b.group(2))
    if table + 2 * (COUNT + 1) > len(img) or bases + 4 > len(img):
        return None
    ptrs = [_u16(img[table + 2 * i:table + 2 * i + 2]) for i in range(1, COUNT + 1)]
    start, end = min(ptrs), table - DUEL
    if img[end] != 0xFD:
        return None
    for p in ptrs:
        conds, q = decode(img, p)
        if conds is None or q > end:
            return None
    if not start < end:
        return None
    return dict(table=table, start=start, end=end, names=names, bases=list(img[bases:bases + 4]))


def decode(img, p):
    """Script at p -> ([conditions..., the end], position after it) or (None, p)."""
    out, q = [], p
    while q < len(img) and len(out) <= MAX_CONDS:
        b = img[q]
        if b == 0xFF:
            return out + [dict(kind="end", score=img[q + 1])], q + 2
        if b == 0xFE:
            out.append(dict(kind="all", code=_u16(img[q + 1:q + 3])))
            q += 3
        elif b >= 0x80:
            code, x, z = struct.unpack_from("<3H", img, q + 1)
            out.append(dict(kind="hit", code=code, x=_signed(x ^ 0x8000), z=_signed(z ^ 0x8000), mark=b))
            q += 7
        else:
            out.append(dict(kind="kill", count=b, code=_u16(img[q + 1:q + 3])))
            q += 3
    return None, p


def _signed(v):
    return v - 0x10000 if v >= 0x8000 else v


def encode(conds, score):
    """Conditions (as decode() gives them, without the end) and a score -> script bytes."""
    if len(conds) > MAX_CONDS:
        raise GameError("bad_value", "conditions", len(conds))
    out = bytearray()
    for c in conds:
        k = c.get("kind")
        if k == "kill":
            out += bytes([_int(c.get("count"), 1, 0x7F, "count")]) + struct.pack("<H", _int(c.get("code"), 0, CODES - 1, "code"))
        elif k == "all":
            out += b"\xfe" + struct.pack("<H", _int(c.get("code"), 0, CODES - 1, "code"))
        elif k == "hit":
            mark = c.get("mark", 0xFD)
            out += bytes([_int(mark, 0x80, 0xFD, "mark")])
            out += struct.pack("<H", _int(c.get("code"), 0, 0xFFFF, "code"))
            out += struct.pack("<2H", *(_int(c.get(a), -32768, 32767, a) & 0xFFFF ^ 0x8000 for a in ("x", "z")))
        else:
            raise GameError("bad_value", "condition", k)
    return bytes(out) + bytes([0xFF, _int(score, 0, 255, "score")])


def _int(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v) or not lo <= v <= hi:
        raise GameError("bad_value", what, v)
    return int(v)


def theatre_of(n, bases):
    """Mission n -> (theatre 0-3 or None, its placement group 1.. or None)."""
    if not 1 <= n < COUNT:
        return None, None
    starts = sorted((b, t) for t, b in enumerate(bases))
    for k, (b, t) in enumerate(starts):
        nxt = starts[k + 1][0] if k + 1 < len(starts) else COUNT
        if b <= n < nxt:
            return t, n - b + 1
    return None, None


def names(img, at):
    """Names of missions 1-97 (texts with words, texts.py); 98 has none. Edited in the texts."""
    from f29edit import texts
    t, out, q = texts.Texts(img), [], at
    for _ in range(COUNT - 1):
        r = texts.parse(img, q)
        if not r:
            break
        out.append(t.text(texts._trim(r[0])))
        q = r[1]
    return out + [""] * (COUNT - len(out))


def parse(img):
    """-> dict(ok, missions=[dict(n, name, theatre, group, conds, score)], size, used) for the image."""
    f = find(img)
    if not f:
        return dict(ok=False, missions=[], size=0, used=0)
    nm = names(img, f["names"])
    out, seen = [], set()
    for n in range(1, COUNT + 1):
        p = _u16(img[f["table"] + 2 * n:f["table"] + 2 * n + 2])
        conds, q = decode(img, p)
        seen.add((p, q))
        t, grp = theatre_of(n, f["bases"])
        out.append(dict(n=n, name=nm[n - 1], theatre=t, theatre_name=THEATRES[t] if t is not None else None,
                        placement=PLACEMENT + t if t is not None else None, group=grp,
                        conds=conds[:-1], score=conds[-1]["score"]))
    used = sum(q - p for p, q in seen)
    return dict(ok=True, missions=out, size=f["end"] - f["start"], used=used)


def patches(img, missions):
    """All 98 missions (conds, score) -> X.EXE patches [(offset, bytes)]: the scripts laid out again
    from the start of their area (when they do not fit so, each script once), the table pointing at them."""
    f = find(img)
    if not f:
        raise GameError("no_missions")
    if len(missions) != COUNT:
        raise GameError("bad_count", "missions", len(missions), COUNT)
    scripts = [encode(m.get("conds") or [], m.get("score")) for m in missions]
    size = f["end"] - f["start"]
    share = sum(map(len, scripts)) > size     # in the game's own order while they fit, else each script once
    area, at, ptrs = bytearray(), {}, []
    for s in scripts:
        if s not in at or not share:
            at[s] = f["start"] + len(area)
            area += s
        ptrs.append(at[s])
    if len(area) > size:
        raise GameError("missions_full", len(area), size)
    area += bytes(size - len(area))        # what is left over stays unused
    table = b"".join(struct.pack("<H", p) for p in ptrs)
    return [(f["start"], bytes(area)), (f["table"] + 2, table)]
