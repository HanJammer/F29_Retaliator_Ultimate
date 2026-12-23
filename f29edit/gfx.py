# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""Raw data -> pixels. The game's screens are 16-colour planar: every 4
bytes cover 8 pixels, one byte per bit plane (plane 0 = bit 0 of the
colour). Other modes are for looking at unknown data."""
import io

import numpy as np
from PIL import Image

# the 16 colours an EGA shows in a 200-line mode (CGA set)
CGA16 = [(0, 0, 0), (0, 0, 170), (0, 170, 0), (0, 170, 170), (170, 0, 0), (170, 0, 170),
         (170, 85, 0), (170, 170, 170), (85, 85, 85), (85, 85, 255), (85, 255, 85), (85, 255, 255),
         (255, 85, 85), (255, 85, 255), (255, 255, 85), (255, 255, 255)]
GREY256 = [(i, i, i) for i in range(256)]
# two-bit graphics get their colours from the code that draws them
GREY4 = [(0, 0, 0), (96, 96, 96), (176, 176, 176), (255, 255, 255)] + CGA16[4:]
SHEET_BG = (40, 36, 52)
SHEET_GAP = 4
SHEET_MAX_W = 640

MODES = ("planar", "planes", "words", "plane2", "nibble", "byte", "mono")
MAX_W = 2048


def bytes_per_row(mode, width):
    return {"planar": width // 2, "planes": width // 2, "words": width // 2, "plane2": width // 4,
            "nibble": width // 2, "byte": width, "mono": width // 8}[mode]


def decode(data, mode="planar", width=320, offset=0, height=0):
    """-> 2D uint8 array of colour numbers."""
    if mode not in MODES:
        raise ValueError(mode)
    width = max(8, min(MAX_W, width - width % 8))
    a = np.frombuffer(data, np.uint8)[max(0, offset):]
    bpr = bytes_per_row(mode, width)
    rows = len(a) // bpr
    if height:
        rows = min(rows, height)
    if rows == 0:
        return np.zeros((0, width), np.uint8)
    if mode == "planar":
        c = a[:rows * bpr].reshape(rows, width // 8, 4)
        return sum(np.unpackbits(c[:, :, i], axis=1).astype(np.uint8) << i for i in range(4))
    if mode == "planes":
        # four whole planes one after another
        plane = len(a) // 4
        rows = min(rows, plane // (width // 8))
        n = rows * width // 8
        out = np.zeros((rows, width), np.uint8)
        for i in range(4):
            p = a[i * plane:i * plane + n].reshape(rows, width // 8)
            out |= np.unpackbits(p, axis=1).astype(np.uint8) << i
        return out
    if mode == "words":
        # resource type 3: a word holds 4 pixels, its four nibbles are the
        # planes (bits 0-3 of pixel i: b0 bit 7-i, b0 bit 3-i, b1 bit 7-i, b1 bit 3-i)
        c = a[:rows * bpr].reshape(-1, 2).astype(np.uint16)
        b0, b1 = c[:, 0], c[:, 1]
        out = np.zeros((len(c), 4), np.uint8)
        for i in range(4):
            out[:, i] = (((b0 >> (7 - i)) & 1) | (((b0 >> (3 - i)) & 1) << 1) |
                         (((b1 >> (7 - i)) & 1) << 2) | (((b1 >> (3 - i)) & 1) << 3))
        return out.reshape(rows, width)
    if mode == "plane2":
        # two bit planes, a byte each per 8 pixels (fonts): colours 0-3
        c = a[:rows * bpr].reshape(rows, width // 8, 2)
        return np.unpackbits(c[:, :, 0], axis=1) | (np.unpackbits(c[:, :, 1], axis=1) << 1)
    if mode == "nibble":
        c = a[:rows * bpr].reshape(rows, bpr)
        out = np.empty((rows, width), np.uint8)
        out[:, 0::2] = c >> 4
        out[:, 1::2] = c & 15
        return out
    if mode == "byte":
        return a[:rows * bpr].reshape(rows, width).copy()
    c = a[:rows * bpr].reshape(rows, bpr)
    return np.unpackbits(c, axis=1) * np.uint8(15)


def palette_for(game, pal, ega=False):
    """pal: 1-based index of an X.EXE palette, 0 = plain EGA/CGA colours."""
    if pal <= 0 or pal > len(game.palettes):
        return CGA16
    p = game.palettes[pal - 1]
    if ega:
        return [CGA16[c] for c in p["ega"]]
    return [tuple(c) for c in p["rgb"]]


def to_png(pixels, colours, zoom=1):
    h, w = pixels.shape if pixels.size else (1, 1)
    if not pixels.size:
        pixels = np.zeros((1, 1), np.uint8)
    im = Image.fromarray(pixels, "P")
    flat = [v for c in colours for v in c]
    im.putpalette(flat + [0] * (768 - len(flat)))
    if zoom > 1:
        im = im.resize((w * zoom, h * zoom), Image.NEAREST)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def encode(px, mode):
    """Inverse of decode() for the game's modes: 2D colour numbers -> bytes."""
    px = np.asarray(px, np.uint8)
    rows, width = px.shape
    if width % 8:
        raise ValueError("width %d" % width)
    if mode == "planar":
        planes = [np.packbits((px >> i) & 1, axis=1) for i in range(4)]
        return np.stack(planes, axis=2).reshape(rows, -1).tobytes()
    if mode == "plane2":
        planes = [np.packbits((px >> i) & 1, axis=1) for i in range(2)]
        return np.stack(planes, axis=2).reshape(rows, -1).tobytes()
    raise ValueError(mode)


def to_indices(im, colours, ncol, transparent=None, bg=SHEET_BG, old=None):
    """A PIL image -> (2D colour numbers, pixels not matching a colour
    exactly). Paletted images whose palette starts with the expected colours
    keep their indices, other images take the nearest of the first ncol
    colours; `bg` becomes colour
    `transparent` when one is given. Where `old` (the colour numbers now)
    already shows the pixel's colour it is kept: palettes repeat colours."""
    if im.mode == "P":
        a = np.asarray(im)
        pal = (im.getpalette() or [])[:3 * ncol]
        want = [v for c in list(colours)[:ncol] for v in c]
        if a.size and a.max() < ncol and pal == want:
            return a.astype(np.uint8), 0
    rgb = np.asarray(im.convert("RGB"), np.int32)
    cols = np.array(list(colours)[:ncol], np.int32)
    d = ((rgb[:, :, None, :] - cols[None, None]) ** 2).sum(3)
    idx = d.argmin(2).astype(np.uint8)
    miss = d.min(2) > 0
    if transparent is not None:
        is_bg = (rgb == np.array(bg, np.int32)).all(2)
        idx[is_bg] = transparent
        miss &= ~is_bg
    if old is not None and old.shape == idx.shape:
        shown = cols[np.minimum(old, ncol - 1)]
        if transparent is not None:
            shown[old == transparent] = bg
        same = (shown == rgb).all(2)
        idx[same] = old[same]
    return idx, int(miss.sum())


def _frame_cols(w, n):
    return max(1, min(n, 16, SHEET_MAX_W // (w + SHEET_GAP)))


def sheet_layout(items):
    """Where sheet() puts each frame. items: (name, offset, mode, width,
    height, frames, pal, pos, src) tuples. The frames of a sprite go in a
    grid, pieces with a screen position and the same name are put together
    as the game draws them, the rest flow left to right.
    -> (width, height, [(item, frame, x, y)])."""
    tiles = []          # (w, h, own row?, [(item, frame, dx, dy)])
    done = set()
    for it in items:
        if it[7]:
            if it[0] in done:
                continue
            done.add(it[0])
            group = [g for g in items if g[0] == it[0] and g[7]]
            x0 = min(g[7][0] for g in group)
            y0 = min(g[7][1] for g in group)
            w = max(g[7][0] + g[3] for g in group) - x0
            h = max(g[7][1] + g[4] for g in group) - y0
            tiles.append((w, h, w > SHEET_MAX_W // 2, [(g, 0, g[7][0] - x0, g[7][1] - y0) for g in group]))
        elif it[5] > 1:
            w, h, n = it[3], it[4], it[5]
            cols = _frame_cols(w, n)
            rows = (n + cols - 1) // cols
            places = [(it, k, (k % cols) * (w + SHEET_GAP), (k // cols) * (h + SHEET_GAP)) for k in range(n)]
            tiles.append((cols * (w + SHEET_GAP) - SHEET_GAP, rows * (h + SHEET_GAP) - SHEET_GAP, True, places))
        else:
            tiles.append((it[3], it[4], False, [(it, 0, 0, 0)]))
    rows, cur, cur_w = [], [], 0
    for t in tiles:
        own = t[2]
        if cur and (own or cur_w + t[0] > SHEET_MAX_W):
            rows.append(cur)
            cur, cur_w = [], 0
        cur.append(t)
        cur_w += t[0] + SHEET_GAP
        if own:
            rows.append(cur)
            cur, cur_w = [], 0
    if cur:
        rows.append(cur)
    width = max([sum(t[0] + SHEET_GAP for t in r) for r in rows] or [1])
    height = sum(max(t[1] for t in r) + SHEET_GAP for r in rows) or 1
    out = []
    y = 0
    for r in rows:
        x = 0
        for w, _h, _own, places in r:
            out += [(it, k, x + dx, y + dy) for it, k, dx, dy in places]
            x += w + SHEET_GAP
        y += max(t[1] for t in r) + SHEET_GAP
    return width, height, out


def _frame_bytes(it):
    return bytes_per_row(it[2], it[3]) * it[4]


def sheet(data_of, items, colours_for, zoom=1, transparent=None):
    """All sprites of a resource on one picture (layout: sheet_layout).
    data_of(item) -> the bytes it is cut from, colours_for(item) -> its
    colours. Pixels of colour `transparent` show the background.
    -> (PNG bytes, width, height)."""
    width, height, places = sheet_layout(items)
    out = Image.new("RGB", (width, height), SHEET_BG)
    for it, k, x, y in places:
        px = decode(data_of(it), it[2], it[3], it[1] + k * _frame_bytes(it), it[4])
        cols = list(colours_for(it))
        if transparent is not None and it[2] != "plane2":
            cols[transparent] = SHEET_BG
        flat = [v for c in cols for v in c]
        im = Image.fromarray(px if px.size else np.zeros((1, it[3]), np.uint8), "P")
        im.putpalette(flat + [0] * (768 - len(flat)))
        out.paste(im.convert("RGB"), (x, y))
    if zoom > 1:
        out = out.resize((width * zoom, height * zoom), Image.NEAREST)
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue(), width, height


def sheet_import(im, items, colours_for, transparent=None, data_of=None):
    """Cut a sheet picture (as sheet() made it, any whole zoom) back into
    the bytes of its frames; data_of(item) gives the bytes now, to keep the
    colour numbers of unchanged pixels. -> ([(item, byte offset, bytes)],
    pixels not matching a colour exactly)."""
    width, height, places = sheet_layout(items)
    im = unzoom(im, width, height)
    out, off = [], 0
    for it, k, x, y in places:
        tile = im.crop((x, y, x + it[3], y + it[4]))
        two = it[2] == "plane2"
        old = decode(data_of(it), it[2], it[3], it[1] + k * _frame_bytes(it), it[4]) if data_of else None
        px, bad = to_indices(tile, colours_for(it), 4 if two else 16, None if two else transparent, old=old)
        off += bad
        out.append((it, it[1] + k * _frame_bytes(it), encode(px, it[2])))
    return out, off


def unzoom(im, width, height):
    """A picture of width x height, or that enlarged a whole number of
    times, at its own size; ValueError when it is neither."""
    if im.size == (width, height):
        return im
    z = im.size[0] // width if width else 0
    if z < 2 or im.size != (width * z, height * z):
        raise ValueError("%dx%d" % im.size)
    return im.resize((width, height), Image.NEAREST)


def hexdump(data, offset=0, length=4096):
    """-> list of [offset, hex string, ascii string], 16 bytes a line."""
    out = []
    end = min(len(data), offset + length)
    for o in range(offset - offset % 16, end, 16):
        row = data[o:min(o + 16, end)]
        out.append([o, " ".join("%02X" % b for b in row),
                    "".join(chr(b) if 32 <= b < 127 else "." for b in row)])
    return out
