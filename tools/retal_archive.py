# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""RETAL.00 / RETAL.01 archive reader for the DOS version of F29 Retaliator.

The archives have no header. Their index lives in X.EXE: a word array
right after the "RETAL.00" name string points to one index per archive. Each index entry is
4 bytes: 24-bit little-endian file offset + resource type byte; the entry
after the last resource holds the archive size (sentinel). Every resource
is RLE-packed with escape byte 0x26 (run length + 2).

Usage: python retal_archive.py GAMEDIR [OUTDIR]
"""
import os
import struct
import sys



def index_ptrs(img):
    """The two index pointers follow the "RETAL.00" name string (0xD3A5 in
    the 19.03.1991 build, 0xD4CA in the 05.04.1991 build)."""
    i = img.find(b"RETAL.00\0")
    if i < 0:
        raise ValueError("RETAL.00 name not found in X.EXE")
    return i + 9


def exe_image(gamedir):
    with open(os.path.join(gamedir, "X.EXE"), "rb") as f:
        d = f.read()
    hdr = struct.unpack_from("<H", d, 8)[0] * 16
    return d[hdr:]


def read_index(img, arc, arc_size):
    ptr = struct.unpack_from("<H", img, index_ptrs(img) + 2 * arc)[0]
    out = []
    o = ptr
    while True:
        off = img[o] | (img[o + 1] << 8) | (img[o + 2] << 16)
        typ = img[o + 3]
        out.append((off, typ))
        if off >= arc_size:
            break
        o += 4
    return ptr, out


def unrle(src):
    out = bytearray()
    last = 0
    i = 0
    n = len(src)
    while i < n:
        b = src[i]
        i += 1
        if b != 0x26:
            out.append(b)
            continue
        c = src[i]
        i += 1
        if c == 0:
            out.append(0x26)
        elif c & 0x80:
            out += bytes([last]) * ((c & 0x7F) + 2)
        else:
            last = src[i]
            i += 1
            out += bytes([last]) * (c + 2)
    return bytes(out)


def rle(raw):
    """Pack with the game's RLE (inverse of unrle). Runs of 3+ bytes become
    26 n v (or 26 n|80 when v repeats the last run value); 0x26 is escaped."""
    out = bytearray()
    last = 0
    i = 0
    n = len(raw)
    while i < n:
        v = raw[i]
        j = i + 1
        while j < n and raw[j] == v and j - i < 129:
            j += 1
        run = j - i
        if run >= 3:
            if v == last:
                out += bytes([0x26, (run - 2) | 0x80])
            else:
                out += bytes([0x26, run - 2, v])
                last = v
            i = j
        elif v == 0x26:
            out += b"\x26\x00"
            i += 1
        else:
            out.append(v)
            i += 1
    return bytes(out)


def resources(gamedir):
    img = exe_image(gamedir)
    for arc in (0, 1):
        path = os.path.join(gamedir, "RETAL.%02d" % arc)
        with open(path, "rb") as f:
            data = f.read()
        ptr, idx = read_index(img, arc, len(data))
        for i in range(len(idx) - 1):
            off, typ = idx[i]
            packed = data[off:idx[i + 1][0]]
            yield arc, i, typ, off, packed


def main():
    gamedir = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else None
    for arc, i, typ, off, packed in resources(gamedir):
        raw = unrle(packed)
        print("RETAL.%02d #%2d type %d  off %6d  packed %6d  unpacked %6d" % (arc, i, typ, off, len(packed), len(raw)))
        if out:
            os.makedirs(out, exist_ok=True)
            with open(os.path.join(out, "r%d_%02d_t%d.bin" % (arc, i, typ)), "wb") as f:
                f.write(raw)


if __name__ == "__main__":
    main()
