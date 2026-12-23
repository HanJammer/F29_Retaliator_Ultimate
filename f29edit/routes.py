# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""How the objects of a mission move: behaviour entries and routes of X.EXE.

When the game places an object of a mission group (v1 0x4576) it looks for
its code in the mission's list of behaviour entries: the byte at
table + mission (v1 0x4641, 100 bytes for missions 0-99) is the offset of
the list in a pool (v1 0x4603, 62 bytes); a list is entry numbers times 3,
the last one with bit 7. Lists share their tails, and offset 62 is the
table's own byte 0 (0x80: the list of entry 0 alone). The first entry of
the list with the object's code wins; an object without one stands still.

An entry (v1 0x4DEC, 6 bytes) is the object's code, the list of objects it
goes into in flight and a start routine. The start routines (v1 0x4D6F-
0x4DEB) give the object a route ([bp+49]): one route, one of six at random
(around its position moved by 0x80), or one route in mission 46 and
another elsewhere; the aircraft and the missile launchers have none.

A route is a little program (v1 0x48B7-0x4D56, run by 0x4737; the jump
table at 0x46A5 is indexed by the op byte):
    00              back to the start of the route, from where the object stood
    02 v            speed v (bit 7: backwards)
    04 dx dz        go to the object's start + (dx, dz)
    06 dx dz y      the same at height y
    08 x z          go to x, z (map coordinates, as the editor shows them)
    0A b t          stop for t*4 ticks (b goes to [bp+48])
    0C a            turn by a
    0E n / 10       repeat what is between them n times
    12              while byte 0x46C0 is 0 (the first pass): put every object
                    with this route at its start (0x46BF); later nothing
    14 / 16         fire at the player when he is close and low: a random
                    byte below [3075] (14) or [3076]/2 (16) fires (0x4793, 0x478B)
    18              [F26E] = max(it, 0x0C) (0xA02B), a flight-end code whose
                    meaning is not checked; the end of the routes of code 150
The editor changes the lists (laid out again in the pool) and the numbers
inside routes (in place); it never changes entries, start routines or the
ops of a route.
"""
import re
import struct

from f29edit.game import GameError

MISSIONS = 98                   # missions 1-98 are edited; 0 and 99 are left alone
TABLE = 100
SEL_SIG = re.compile(rb"\x8a\x1e(..)\x2a\xff\x8a\x9f(..)\x8d\xb7(..)\x8a\x1c\x46\xd0\xe3\x72.\x39\x87(..)\x75", re.S)
OPS_SIG = re.compile(rb"\xac\x8a\xd8\xff\xa7(..)", re.S)
# the launchers' list in flight: mov si,list; call; mov ax,bp; xchg [..],ax (v1 0x3F23)
SAM_SIG = re.compile(rb"\xbe(..)\xe8..\x8b\xc5\x87\x06", re.S)
ARGS = {0x00: "", 0x02: "B", 0x04: "hh", 0x06: "hhh", 0x08: "hh", 0x0A: "Bb", 0x0C: "h",
        0x0E: "B", 0x10: "", 0x12: "", 0x14: "", 0x16: "", 0x18: ""}
MAX_OPS = 200
MAX_ENTRIES = 42                # a list byte is entry * 3 in 7 bits


def _u16(b, at=0):
    return struct.unpack_from("<H", b, at)[0]


def find(img):
    """-> dict(mission, table, pool, entries, ops, sam) addresses, or None."""
    m, o = SEL_SIG.search(img), OPS_SIG.search(img)
    if not m or not o:
        return None
    f = dict(mission=_u16(m.group(1)), table=_u16(m.group(2)), pool=_u16(m.group(3)), entries=_u16(m.group(4)),
             ops=_u16(o.group(1)))
    if not 0 < f["table"] - f["pool"] <= 128 or f["table"] + TABLE > len(img):
        return None
    s = SAM_SIG.search(img)
    f["sam"] = _u16(s.group(1)) if s else None
    return f


def lists_of(img, f):
    """-> [list of entry numbers] for missions 0-99 (None where the offset leaves the pool and table)."""
    out = []
    for n in range(TABLE):
        q, lst = f["pool"] + img[f["table"] + n], []
        while f["pool"] <= q < f["table"] + TABLE and len(lst) < 32:
            b = img[q]
            q += 1
            lst.append((b & 0x7F) // 3)
            if b & 0x80:
                break
        else:
            lst = None
        out.append(lst)
    return out


def decode(img, a):
    """Route at a -> ([dict(op, args, at)], end) or (None, a): up to and with the first op 00."""
    out, q = [], a
    while q < len(img) and len(out) < MAX_OPS:
        op = img[q]
        if op not in ARGS:
            return None, a
        fmt = ARGS[op]
        n = struct.calcsize("<" + fmt)
        args = list(struct.unpack_from("<" + fmt, img, q + 1)) if fmt else []
        out.append(dict(op=op, args=args, at=q))
        q += 1 + n
        if op == 0:
            return out, q
    return None, a


def _stub(img, h, f):
    """Start routine at h -> dict(kind, routes, ...)."""
    b = img[h:h + 16]
    if b[:1] == b"\xc3":
        return dict(kind="none", routes=[])
    if b[:1] == b"\xb8" and b[3:5] == b"\x80\x3e" and b[8:10] == b"\x74\x08" and b[10:11] == b"\xb8":
        # mov ax,a; cmp byte [mission],n; je; mov ax,b: route a in mission n, b in the others
        return dict(kind="mission", routes=[_u16(b, 1), _u16(b, 11)], mission=b[7])
    if b[:1] == b"\xb8" and (b[3:4] == b"\xeb" or b[3:6] == b"\x89\x46\x49"):   # jmp, or mov [bp+49],ax
        return dict(kind="route", routes=[_u16(b, 1)])
    if b[:1] == b"\xbf":
        t = _u16(b, 1)
        return dict(kind="random", routes=[_u16(img, t + 2 * k) for k in range(6)], shift=0x80)
    return dict(kind="ai", routes=[])


def parse(img):
    """-> dict(ok, entries, routes {address: ops}, lists [missions 0-99], pool size and use)."""
    f = find(img)
    if not f:
        return dict(ok=False)
    lists = lists_of(img, f)
    entries, routes = [], {}
    first = _u16(img, f["entries"] + 2)
    for k in range(MAX_ENTRIES):
        # the entries end where the records stop looking like one (v1: 25, then a record with list 0)
        code, lst, h = struct.unpack_from("<3H", img, f["entries"] + 6 * k)
        if code > 0xFF or not lst or abs(lst - first) > 0x40:
            break
        e = dict(i=k, code=code, list=lst, start=h)
        e.update(_stub(img, h, f))
        if e["kind"] == "none" and lst == f["sam"]:
            e["kind"] = "launcher"
        for r in e["routes"]:
            if r not in routes:
                ops, _end = decode(img, r)
                if ops is None:
                    return dict(ok=False)
                routes[r] = ops
        entries.append(e)
    return dict(ok=True, entries=entries, routes=routes, lists=lists, pool=f["table"] - f["pool"],
                pool_used=_pool_used(img, f, lists))


def _pool_used(img, f, lists):
    used = set()
    for n in range(TABLE):
        q = f["pool"] + img[f["table"] + n]
        while f["pool"] <= q < f["table"]:
            used.add(q)
            if img[q] & 0x80:
                break
            q += 1
    return len(used)


def _bytes(lst):
    return bytes(3 * e for e in lst[:-1]) + bytes([3 * lst[-1] | 0x80])


def list_patches(img, lists):
    """Lists of missions 1-98 -> X.EXE patches: the pool laid out again (longest first, a list that is
    the tail of one already there shares it; [0] alone is the table's own byte 0), the table's bytes
    1-98. Unchanged lists change nothing."""
    f = find(img)
    if not f:
        raise GameError("no_routes")
    cur = lists_of(img, f)
    if len(lists) != MISSIONS:
        raise GameError("bad_count", "lists", len(lists), MISSIONS)
    count = len(parse(img)["entries"])
    if not count:
        raise GameError("no_routes")
    new = []
    for lst in lists:
        if not isinstance(lst, list) or not 1 <= len(lst) <= 16 or not all(
                isinstance(e, int) and not isinstance(e, bool) and 0 <= e < count for e in lst):
            raise GameError("bad_value", "list", lst)
        new.append(list(lst))
    if new == cur[1:MISSIONS + 1]:
        return []
    size = f["table"] - f["pool"]
    zero = img[f["table"]] == 0x80          # the table's byte 0 is the list [0]
    pool, at = bytearray(), {}
    todo = sorted({tuple(x) for x in new}, key=len, reverse=True)
    # one list that ends with entry 0 goes last: its 0x80 can be the table's byte 0 (the game does so)
    last = next((x for x in todo if zero and x[-1] == 0 and len(x) > 1 and
                 not any(y != x and y[-len(x):] == x for y in todo)), None)
    if last:
        todo.remove(last)
        todo.append(last)
    for lst in todo:
        b = _bytes(list(lst))
        if zero and list(lst) == [0]:
            at[lst] = size
            continue
        k = pool.find(b)                    # only its last byte has bit 7: a match is the tail of a list
        if k < 0:
            k = len(pool)
            pool += b
        at[lst] = k
    if last and pool[-1:] == b"\x80" and at[last] + len(last) == len(pool):
        del pool[-1]
    if len(pool) > size:
        raise GameError("routes_full", len(pool), size)
    pool += bytes([0x80]) * (size - len(pool))      # unused: lists of entry 0
    table = bytes(at[tuple(x)] for x in new)
    return [(f["pool"], bytes(pool)), (f["table"] + 1, table)]


def route_patches(img, address, ops):
    """New numbers for the ops of the route at address (the same ops in the same order) -> patches."""
    f = find(img)
    if not f:
        raise GameError("no_routes")
    known = parse(img)["routes"]
    if address not in known:
        raise GameError("no_route", address)
    old = known[address]
    if len(ops) != len(old) or any(not isinstance(o, dict) or o.get("op") != p["op"] for o, p in zip(ops, old)):
        raise GameError("route_ops", address)
    out = []
    for o, p in zip(ops, old):
        fmt = ARGS[p["op"]]
        if not fmt:
            continue
        args = o.get("args")
        if not isinstance(args, list) or len(args) != len(fmt):
            raise GameError("bad_value", "args", args)
        for v, c in zip(args, fmt):
            lo, hi = {"B": (0, 255), "b": (-128, 127), "h": (-32768, 32767)}[c]
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                raise GameError("bad_value", "args", v)
        b = struct.pack("<" + fmt, *args)
        if img[p["at"] + 1:p["at"] + 1 + len(b)] != b:
            out.append((p["at"] + 1, b))
    return out
