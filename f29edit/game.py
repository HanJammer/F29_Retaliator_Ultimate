# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""A game directory opened read-only: version, archive index, palettes."""
import hashlib
import os
import re
import struct

import f29edit  # noqa: F401  (puts tools/ on sys.path)
import retal_archive as ra
from f29edit import models, objects, placement

# overlay size (paragraphs) in the segment size table -> version
OVERLAY_PARA = {0x1EA: "v1", 0x1F2: "v2"}
SIZES_SIG = bytes.fromhex("0000001000100010")
# palette loader: mov di,TABLE / mov si,di / add si,ax / mov cx,20h
PAL_SIG = re.compile(rb"\xbf(..)\x8b\xf7\x03\xf0\xb9\x20\x00", re.S)
PAL_SIZE = 64
# Theatre colours (4 theatres: Arizona, Pacific, Middle East, Europe). The
# flight palette gets 3 colours per theatre: mov al,14h / mul byte [theatre]
# / mov si,TABLE / add si,ax / mov bp,SLOTS / mov cx,3 / mov dx,PALETTE
# (v1 0xED91: table 0x4526, slots 3 8 11, palette 1). The map screens copy
# palette AL and put 4 colours into slots 2 7 9 11: mov al,8 / call /
# mov bp,SLOTS / mov si,TABLE / mov ax,[theatre] / mov cx,4 / shl ax,cl
# (v1 0xE68E: table 0x6EC1). A colour is 4 bytes: R G B (0-255) + EGA colour.
FLIGHT_SIG = re.compile(rb"\xb0\x14\xf6\x26..\xbe(..)\x03\xf0\xbd(..)\xb9(.)\x00\xba(..)", re.S)
# the memorial screen after the pilot's death (0xF7D0): palette 8 with two
# colours changed (`mov al,8; call 6A30h; mov bp,6F01h; mov si,6F03h; mov cx,2`)
MEMORIAL_SIG = re.compile(rb"\xb0(.)\xe8..\xbd(..)\xbe(..)\xb9(.)\x00\xe8", re.S)
MAP_COLOUR_SIG = re.compile(rb"\xb0(.)\xe8..\xbd(..)\xbe(..)\xa1..\xb9\x04\x00\xd3\xe0\x03\xf0", re.S)
THEATRES = 4

# What each resource holds, as far as it is known (docs/ANALIZA.md).
KIND_BY_TYPE = {1: "image", 2: "sprites", 3: "graphics", 4: "sprites", 5: "sprites", 6: "maps"}
KNOWN = {
    (0, 3): "credits", (0, 8): "image", (0, 12): "cockpit", (0, 15): "sound",
    (1, 8): "models", (1, 9): "models", (1, 10): "models", (1, 11): "models",
    (1, 12): "placement", (1, 13): "placement", (1, 14): "placement", (1, 15): "placement",
}
# What a resource is, in the words of the game (named by the user from the
# screens). The list shows "kind / title".
TITLES = {
    (0, 0): "OCEAN LOGO", (0, 1): "TITLE SCREEN", (0, 2): "CREDITS SCREEN", (0, 3): "CREDIT TITLES",
    (0, 4): "CHEYENNE MOUNTAIN", (0, 5): "TACTICAL AIR COMMAND", (0, 6): "ENROLMENT",
    (0, 7): "CLOUD BACKDROP", (0, 8): "COCKPIT SET", (0, 9): "MFD OVERLAYS", (0, 10): "F-22 OVERLAY",
    (1, 0): "ARIZONA", (1, 1): "PACIFIC", (1, 2): "MIDDLE EAST", (1, 3): "EUROPE",
    (1, 4): "ARIZONA", (1, 5): "PACIFIC", (1, 6): "MIDDLE EAST", (1, 7): "EUROPE",
    (1, 8): "PLAYER", (1, 9): "SCENERY", (1, 10): "UNITS", (1, 11): "SCENERY DESTROYED",
    (1, 12): "ARIZONA", (1, 13): "PACIFIC", (1, 14): "MIDDLE EAST", (1, 15): "EUROPE",
    (1, 16): "USA DEFEATED", (1, 17): "PEACE", (1, 18): "RUSSIA DEFEATED",
}
# The resource list grouped by what the resources hold (an option of the UI; the game groups them by
# where they go in memory): group -> resources in the order shown.
CONTENT_GROUPS = [
    ("screens", [(0, 0), (0, 1), (0, 2), (0, 3), (0, 4), (0, 5), (0, 6), (0, 7), (1, 16), (1, 17), (1, 18)]),
    ("cockpit", [(0, 8), (0, 9), (0, 12), (0, 13)]),
    ("sprites", [(0, 10), (0, 11), (0, 14)]),
    ("theatres", [(1, 0), (1, 4), (1, 12), (1, 1), (1, 5), (1, 13), (1, 2), (1, 6), (1, 14),
                  (1, 3), (1, 7), (1, 15)]),
    ("models", [(1, 8), (1, 9), (1, 10), (1, 11)]),
]
# Type 1 images other than 320x200: size -> width
IMAGE_WIDTH = {9120: 240, 21760: 320}
# Palette (X.EXE table entry) of a screen. From the code: the show-screen
# routine 0xE43D gets AX = resource, BL = palette (0/2 -> 13, 0/6 -> 5,
# 0/1 -> 3, 0/4 -> 4, 0/5 -> 7, RETAL.01 #4-7 -> 9 + theatre); the Ocean
# logo fades in with palette 2 (0x005F). DOSBox screenshots agree and show
# the menu, plane choice and arming screens (0/7, 0/10) with palette 6 and
# the cockpit (0/8, 0/9) with the flight palette. The victory pictures
# (RETAL.01 #16-18, 320x136 at y 32) with 14 + n (X.EXE 0x9312: resource
# 0x210 + n, palette 0x0E + n). "flight" = palette 1 with the colours of
# theatre 0.
SCREEN_PAL = {(0, 0): 2, (0, 1): 3, (0, 2): 13, (0, 4): 4, (0, 5): 7, (0, 6): 5, (0, 7): 6,
              (0, 8): "flight", (0, 9): "flight", (0, 10): 6, (1, 4): 9, (1, 5): 10, (1, 6): 11,
              (1, 7): 12, (1, 16): 14, (1, 17): 15, (1, 18): 16}
# Type 6 (theatre maps, RETAL.01 #k = theatre k): the sections X.EXE 0xD525
# converts after loading. 0x2000 is the moving map in the cockpit (flight
# palette), 0x0000 the base choice and 0x4880 the war update screen (map
# palette), 0x5080 64x64 two-bit frames drawn with 0x67D1 (from [FC24]).
MAP_SECTIONS = [("map_theatre", 0x0000, 0x2000, "planar", 128, "map"),
                ("map_cockpit", 0x2000, 0x2880, "planar", 144, "flight"),
                ("map_small", 0x4880, 0x0800, "planar", 64, "map"),
                ("map_frames", 0x5080, 0x3C00, "plane2", 64, None)]

# Sprite sets of X.EXE v1, from the draw calls (docs/ANALIZA.md): name,
# offset, mode, width, height, frames, palette and, for pieces of one
# picture, the screen position they are drawn at and the resource a piece
# comes from when it is another one. A set is used only when the
# resource has the expected size. Planar sprites are 4 bytes per 8 pixels
# like the screens (type 4/5: colour 3 is transparent), two-bit ones
# ("plane2", type 3) are a word per 8 pixels and get their colours from the
# caller. 0/11 and 0/12 are loaded at [FC20]:0 and :2260, 0/13 and 0/14 at
# [FC22]:0 and :3EA8, 0/3 at [FC1C]:1006.
# explosion sizes, table 0xBB0E: offset in [FC22] (0/14 starts at 0x3EA8),
# width / 2, height / 2; 6 frames each, near to far
EXPLOSIONS = [(0x404C, 24, 24), (0x5B4C, 16, 16), (0x674C, 12, 12), (0x6E0C, 8, 8),
              (0x710C, 8, 6), (0x734C, 4, 4), (0x740C, 4, 3), (0x749C, 4, 2)]
SPRITES = {
    (0, 3): (6036, [("credits", 0, "plane2", 208, 60, 1, None),          # 0x0158-0x018F
                    ("credits", 3120, "plane2", 304, 21, 1, None),
                    ("credits", 4716, "plane2", 240, 22, 1, None)]),
    # the empty monitor of the computer screens (0xE509): top and bottom
    # from 0/8, the sides from 0/11
    (0, 11): (8800, [("monitor", 44160, "planar", 320, 8, 1, 8, (0, 0), (0, 8)),
                     ("monitor", 45440, "planar", 320, 8, 1, 8, (0, 192), (0, 8)),
                     ("monitor", 0, "planar", 8, 184, 1, 8, (0, 8)),          # 0xE524
                     ("monitor", 736, "planar", 8, 184, 1, 8, (312, 8)),
                     ("f29", 1472, "planar", 104, 100, 1, 6, (192, 45)),   # 0xE155
                     ("f29", 6672, "planar", 56, 50, 1, 6, (256, 145)),
                     ("lamp", 8072, "planar", 24, 12, 2, "flight"),        # 0xB02A
                     ("unknown", 8360, "planar", 80, 11, 1, "flight")]),
    # type 1 resources that hold more than one picture: the cockpit and its
    # pieces (0x65A0 / 0x659B from [FC1E]), the MFD screens, the F-22
    (0, 8): (50048, [("cockpit", 0, "planar", 320, 276, 1, "flight"),
                     ("monitor", 44160, "planar", 320, 8, 1, 8, (0, 0)),        # 0xE509
                     ("monitor", 45440, "planar", 320, 8, 1, 8, (0, 192)),
                     ("monitor", 0, "planar", 8, 184, 1, 8, (0, 8), (0, 11)),
                     ("monitor", 736, "planar", 8, 184, 1, 8, (312, 8), (0, 11)),
                     ("lamp", 46720, "planar", 32, 12, 2, "flight"),            # 0xB01F
                     ("eject", 47104, "planar", 64, 10, 1, "flight"),           # 0xB3C8
                     ("rwr", 47424, "planar", 32, 23, 1, "flight"),             # 0xA9C7
                     ("flag", 47792, "planar", 48, 94, 1, "memorial")]),        # 0xF539
    (0, 9): (13312, [("mfd", 0, "planar", 64, 52, 5, "flight"),                 # 0xB45A
                     ("mfd_noise", 8320, "planar", 64, 156, 1, "flight")]),     # 0xB7E5
    (0, 10): (10760, [("f22", 0, "planar", 80, 193, 1, 6, (8, 2)),              # 0xE177
                      ("f22", 7720, "planar", 64, 95, 1, 6, (88, 38))]),
    (0, 12): (3190, [("label", 0, "plane2", 32, 5, 1, None),               # table 0xB0F2
                     ("label", 40, "plane2", 24, 5, 1, None),
                     ("label", 70, "plane2", 24, 7, 1, None),
                     ("labels_mfd", 112, "plane2", 16, 60, 1, None),
                     ("label", 352, "plane2", 16, 7, 2, None),
                     ("label", 408, "plane2", 16, 5, 2, None),
                     ("sight", 448, "plane2", 32, 23, 1, None),             # 0xACA0
                     ("gauge", 632, "plane2", 48, 37, 1, None),
                     ("plane_icon", 1076, "plane2", 56, 11, 1, None),       # 0xDD8C
                     ("font_small", 1230, "plane2", 8, 5, 62, None),        # 0x599A, computer screens
                     ("font_hud", 1850, "plane2", 8, 10, 64, None),         # 0x5852, menus
                     ("ring", 3130, "plane2", 16, 15, 1, None)]),           # 0xB625
    (0, 13): (16040, [("canopy", 0, "planar", 144, 33, 1, "flight"),       # 0x6680 calls
                      ("canopy", 2376, "planar", 192, 31, 1, "flight"),
                      ("canopy", 5352, "planar", 240, 42, 1, "flight"),
                      ("sight", 10392, "planar", 48, 43, 1, "flight"),
                      ("weapons", 11424, "planar", 16, 29, 10, 6),          # 0xDCD1
                      ("unknown", 13744, "planar", 144, 8, 1, "flight"),
                      ("parachute", 14320, "planar", 80, 43, 1, "flight")]),
    (0, 14): (13908, [("pilot", 0, "planar", 24, 29, 1, "flight"),
                      ("piece", 348, "planar", 8, 9, 2, "flight")] +
                     [("explosion", off - 0x3EA8, "planar", 2 * w, 2 * h, 6, "flight") for off, w, h in EXPLOSIONS]),
}


def views(r, tp=None):
    """Ready-made image views for a resource: name, mode, width, offset,
    height, frames and palette (index into Game.palettes + 1, 0 = default
    colours). tp: the theatre palettes, {"flight": [...], "map": [...]}."""
    tp = tp or {}
    out = _views(r)
    screen = SCREEN_PAL.get((r["arc"], r["idx"]), "flight")
    for v in out:
        p = v.pop("pal", screen)
        if isinstance(p, str):
            p = resolve_pal(p, tp, v.pop("theatre", 0))
        v["pal"] = 0 if v["mode"] == "plane2" or p is None else p
        v.pop("theatre", None)
    return out


def resolve_pal(kind, tp, theatre=0):
    """A palette kind ("flight", "map", "memorial") -> palette number."""
    lst = (tp or {}).get(kind) or []
    if theatre < len(lst):
        return lst[theatre]
    return lst[0] if lst else (1 if kind == "flight" else 8)


def _views(r):
    t, size, kind = r["type"], r["size"], r["kind"]
    out = []
    sprites = SPRITES.get((r["arc"], r["idx"]))
    if sprites and sprites[0] == size:
        out.append(dict(name="sheet", mode="sheet", width=320, offset=0, height=0, frames=1,
                        pal="flight" if any(s[6] == "flight" for s in sprites[1]) else None))
        seen = set()
        for name, off, mode, w, h, n, pal, pos, src in sprite_set(r):
            if pos:                 # pieces of one picture: one view for all
                if name not in seen:
                    seen.add(name)
                    out.append(dict(name=name, mode="sheet", group=name, width=320, offset=0, height=0,
                                    frames=1, pal=pal))
            elif not src:
                out.append(dict(name=name, mode=mode, width=w, offset=off, height=h * n, frames=n, pal=pal))
    elif kind == "maps":
        for name, off, n, mode, w, pal in MAP_SECTIONS:
            n = min(n, size - off)          # the Pacific map has 5 of the 15 frames
            if n > 0:
                rows = n * 8 // (w * (4 if mode != "plane2" else 2))
                out.append(dict(name=name, mode=mode, width=w, offset=off, height=rows, frames=1,
                                pal=pal, theatre=r["idx"]))
    elif t == 3:
        out.append(dict(name="font8", mode="plane2", width=8, offset=0, height=0, frames=1))
    elif t == 1:
        w = 320 if size % 32000 == 0 else IMAGE_WIDTH.get(size, 320)
        out.append(dict(name="image", mode="planar", width=w, offset=0,
                        height=200 if size == 32000 else 0, frames=1))
    elif t in (2, 4, 5):
        out.append(dict(name="sprites", mode="planar", width=64, offset=0, height=0, frames=1))
    return out


def sprite_set(r):
    """The known sprites of a resource as (name, offset, mode, width,
    height, frames, palette, position, source) tuples, or []."""
    s = SPRITES.get((r["arc"], r["idx"]))
    return [tuple(x) + (None,) * (9 - len(x)) for x in s[1]] if s and s[0] == r["size"] else []


# face colour table (X.EXE v1 image 0x109B8, segment [FC1A]:09B8): found by
# its entries 1-5, which the EGA/Tandy copy does not share
FACE_COLOUR_SIG = bytes.fromhex("0d0d09090b0b08080303")
# ... and by the code that copies another card's table over it (v1 0x64A6:
# push dx / push si / push bx / mov di,09B8h / mov es,[FC1A]); [FC1A] is the
# second 64 KiB of the image. Edits change the table, the code stays.
FACE_COLOUR_CODE = re.compile(rb"\x52\x56\x53\xbf(..)\x8e\x06", re.S)
PALETTES = 16
FACE_COLOURS = 34


class GameError(Exception):
    """code: key of the UI message (static/js/i18n.js), args: its arguments."""

    def __init__(self, code, *args):
        super().__init__(code, *args)
        self.code = code
        self.args_ = [str(a) for a in args]


class Game:
    def __init__(self, path):
        path = os.path.abspath(path)
        exe_path = os.path.join(path, "X.EXE")
        if not os.path.isfile(exe_path):
            raise GameError("no_exe", path)
        self.path = path
        exe = open(exe_path, "rb").read()
        if exe[:2] != b"MZ":
            raise GameError("bad_exe", exe_path)
        hdr = struct.unpack_from("<H", exe, 8)[0] * 16
        self.img = exe[hdr:]
        self.exe_md5 = hashlib.md5(exe).hexdigest()
        self.version = self._version()
        self.palettes = self._palettes()
        self.theatre_pals = self._theatre_palettes()
        self.face_colours = self._face_colours()
        self.archives = []
        self.resources = []
        try:
            for arc in (0, 1):
                name = "RETAL.%02d" % arc
                fn = os.path.join(path, name)
                if not os.path.isfile(fn):
                    raise GameError("no_archive", name)
                data = open(fn, "rb").read()
                self.archives.append(data)
                _, idx = ra.read_index(self.img, arc, len(data))
                for i in range(len(idx) - 1):
                    off, typ = idx[i]
                    self.resources.append(dict(arc=arc, idx=i, type=typ, off=off,
                                               packed=idx[i + 1][0] - off))
        except (ValueError, IndexError, struct.error) as e:
            raise GameError("bad_index", e) from e
        self._cache = {}
        for r in self.resources:
            r["size"] = len(self.data(r["arc"], r["idx"]))
            r["kind"] = KNOWN.get((r["arc"], r["idx"]), KIND_BY_TYPE.get(r["type"], "data"))
            r["title"] = TITLES.get((r["arc"], r["idx"]), "")
            r["group"], r["order"] = next(((g, lst.index((r["arc"], r["idx"]))) for g, lst in CONTENT_GROUPS
                                           if (r["arc"], r["idx"]) in lst), ("other", 0))
            r["views"] = views(r, self.theatre_pals)

    def _version(self):
        i = self.img.find(SIZES_SIG)
        if i < 0:
            return "?"
        para = struct.unpack_from("<H", self.img, i + 16)[0]
        if para in OVERLAY_PARA:
            return OVERLAY_PARA[para]
        return "SB" if para > 0x1F2 else "?"

    def _palettes(self):
        """VGA palettes from X.EXE: 64 B each, 48 B RGB (0-255) + 16 EGA
        colour numbers. Entry 0 of the table is the blank working copy."""
        m = PAL_SIG.search(self.img)
        if not m:
            return []
        table = struct.unpack("<H", m.group(1))[0]
        out = []
        # where each colour lives in the image: [rgb offset, EGA offset, EGA mask]
        self.pal_src = []
        n = 1
        while True:
            p = self.img[table + PAL_SIZE * n:table + PAL_SIZE * (n + 1)]
            # entries 1-16; the editor may change colour 0, so only the EGA
            # numbers (0-15 in every real entry) tell where the table ends
            if n > PALETTES or len(p) < PAL_SIZE or any(b > 15 for b in p[48:]):
                break
            out.append(dict(rgb=[list(p[k:k + 3]) for k in range(0, 48, 3)], ega=list(p[48:])))
            at = table + PAL_SIZE * n
            self.pal_src.append([[at + 3 * k, at + 48 + k, 0xFF] for k in range(16)])
            n += 1
        self.pal_table = table
        return out

    def _theatre_palettes(self):
        """Append the flight and map palettes of each theatre (base palette
        with the theatre's colours in the slots the game fills at run time)
        -> {"flight": [n, ...], "map": [n, ...]}, 1-based palette numbers."""
        out = {}
        n = len(self.palettes)
        m = FLIGHT_SIG.search(self.img)
        if m and n:
            table, slots = (struct.unpack("<H", m.group(k))[0] for k in (1, 2))
            count = m.group(3)[0]
            base = (struct.unpack("<H", m.group(4))[0] - self.pal_table) // PAL_SIZE
            out["flight"] = self._add_theatres("flight", base, table, 20, self.img[slots:slots + count])
        m = MAP_COLOUR_SIG.search(self.img)
        if m and n:
            base = m.group(1)[0]
            slots, table = (struct.unpack("<H", m.group(k))[0] for k in (2, 3))
            out["map"] = self._add_theatres("map", base, table, 16, self.img[slots:slots + 4])
        m = MEMORIAL_SIG.search(self.img)
        if m and n:
            base = m.group(1)[0]
            slots, table = (struct.unpack("<H", m.group(k))[0] for k in (2, 3))
            count = m.group(4)[0]
            out["memorial"] = self._add_theatres("memorial", base, table, 0, self.img[slots:slots + count], 1)
        return out

    def _add_theatres(self, kind, base, table, step, slots, count=THEATRES):
        if not 1 <= base <= 16 or base > len(self.palettes):
            return []
        nums = []
        for t in range(count):
            p = self.palettes[base - 1]
            rgb = [list(c) for c in p["rgb"]]
            ega = list(p["ega"])
            src = [list(s) for s in self.pal_src[base - 1]]
            for k, slot in enumerate(slots):
                at = table + step * t + 4 * k
                c = self.img[at:at + 4]
                if slot < 16 and len(c) == 4:
                    rgb[slot] = list(c[:3])
                    ega[slot] = c[3] & 15
                    src[slot] = [at, at + 3, 0x0F]
            self.palettes.append(dict(rgb=rgb, ega=ega, base=base, theatre=t, kind=kind,
                                      own=[k for k, s in enumerate(src) if s[2] == 0x0F]))
            self.pal_src.append(src)
            nums.append(len(self.palettes))
        return nums

    def _face_colours(self):
        """Colour table of the 3D faces (VGA): a face's colour byte picks a
        pair of palette indices, the two colours of a dither. 34 pairs: 0 is
        black, 1-15 solid, 16-31 mixes, 32 and 33 hold values above 15: the
        shadow faces under objects use them. Non-VGA cards copy their own
        table over it (X.EXE v1 0x649C: 22h words from 0x6458 to es:09B8)."""
        m = FACE_COLOUR_CODE.search(self.img)
        i = struct.unpack("<H", m.group(1))[0] + 0x10000 if m else -1
        if not 0 <= i <= len(self.img) - 2 * FACE_COLOURS:
            i = self.img.find(FACE_COLOUR_SIG) - 2      # the table starts with 00 00
        self.fc_at = i if i >= 0 else None
        if i < 0:
            return []
        t = self.img[i:i + 2 * FACE_COLOURS]
        return [[t[k], t[k + 1]] for k in range(0, len(t) - 1, 2)]

    def find(self, arc, idx):
        for r in self.resources:
            if r["arc"] == arc and r["idx"] == idx:
                return r
        raise GameError("no_resource", "%d/%d" % (arc, idx))

    def packed(self, arc, idx):
        r = self.find(arc, idx)
        return self.archives[arc][r["off"]:r["off"] + r["packed"]]

    def data(self, arc, idx):
        key = (arc, idx)
        if key not in self._cache:
            self._cache[key] = ra.unrle(self.packed(arc, idx))
        return self._cache[key]

    def models(self, arc, idx):
        key = ("models", arc, idx)
        if key not in self._cache:
            self._cache[key] = models.parse_library(self.data(arc, idx))
        return self._cache[key]

    def best_models(self):
        """{(library, object): its full model} for the object libraries RETAL.01 #8-#11 (objects.py)."""
        if "best_models" not in self._cache:
            out = {}
            for lib in objects.LIBS:
                for o in objects.library(self.data(1, lib), self.models(1, lib)["models"]):
                    if o["best"] is not None:
                        out[(lib, o["i"])] = o["best"]
            self._cache["best_models"] = out
        return self._cache["best_models"]

    def placement_libs(self):
        """What placement.budget() needs of the object libraries of this game."""
        if "placement_libs" not in self._cache:
            libs = {k: objects.sizes(self.data(1, k)) for k in (8, 9, 10, 11)}
            libs["raw"] = {k: len(self.data(1, k)) for k in (8, 9, 10, 11)}
            self._cache["placement_libs"] = libs
        return self._cache["placement_libs"]

    def placement(self, arc, idx):
        p = placement.parse(self.data(arc, idx))
        p["budget"] = placement.budget(p, self.placement_libs())
        return p

    def summary(self):
        from f29edit import mod
        return dict(path=self.path, version=self.version, exe_md5=self.exe_md5,
                    mod=mod.is_mod(self.path), source=mod.source_of(self.path),
                    resources=self.resources, palettes=self.palettes, face_colours=self.face_colours,
                    theatre_pals=self.theatre_pals)
