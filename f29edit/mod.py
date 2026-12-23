# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""Mod copies of the game: the editor writes only here, never to the game
the mod was made from.

A mod is a directory with the game files and MARK (F29MOD.TXT, which names
the source directory). Edits replace resources of RETAL.00 / RETAL.01 with
data of the same unpacked size (the game loads them at fixed offsets; the
placements may change size, RESIZABLE) and
patch bytes of X.EXE (palettes, colour tables). An edited resource is
packed again with the game's RLE; the others keep their packed bytes, and
the archive index in X.EXE gets the new offsets.

Loader limits (X.EXE v1 0xD20F, docs/ANALIZA.md): a packed resource is
under 64 KiB (16-bit length); it is read to the top of the 64 KiB load
buffer and unpacked from there. Resources loaded with ES = 0 (0xD209:
title and story screens, theatre pictures, victory pictures) are unpacked
into that same buffer from offset 0, so the output must never overtake the
packed bytes still to be read - check_in_place() simulates that. It cannot
happen for output up to 32 KiB (at worst RLE doubles a byte, so the packed
tail stays ahead), and all of these are 32000 B or less: the check guards
against a future change of that list, not against today's data.
"""
import os
import shutil
import struct

import f29edit  # noqa: F401  (puts tools/ on sys.path)
import retal_archive as ra
from f29edit import placement
from f29edit.game import GameError

# Resources that may change their size: the placement of each theatre is read to SS:EA20 and nothing
# else lives above it in that segment (placement.py), so it may grow to the end of the segment.
RESIZABLE = {(1, 12 + t): placement.SIZE_MAX for t in range(4)}
# The object libraries are read one after the other into [FC1A] (v1 0xECF1-0xED83, placement.budget()):
# a new model may make them longer as long as every theatre still has room (checked before this).
RESIZABLE.update({(1, k): placement.LIB_END - placement.LIB_BASE for k in (8, 9, 10, 11)})

MARK = "F29MOD.TXT"
ARCHIVES = ("RETAL.00", "RETAL.01")
MAX_PACKED = 0xFFFF
SEGMENT = 0x10000
# resources unpacked in place in the load buffer (0xD209 callers: 0x00AD,
# 0xE43D for 0/1 0/2 0/4 0/5 0/6 and 1/4-7, 0x931A for 1/16-18)
IN_PLACE = {(0, 0), (0, 1), (0, 2), (0, 4), (0, 5), (0, 6), (1, 4), (1, 5), (1, 6), (1, 7),
            (1, 16), (1, 17), (1, 18)}


def is_mod(path):
    return os.path.isfile(os.path.join(path, MARK))


def source_of(path):
    """The directory a mod was made from, or None."""
    try:
        for line in open(os.path.join(path, MARK), encoding="utf-8"):
            if line.startswith("source="):
                return line[7:].strip()
    except OSError:
        pass
    return None


def create(src, dst):
    """Copy the game files of src to a new mod directory dst."""
    src, dst = os.path.abspath(src), os.path.abspath(dst)
    if not os.path.isfile(os.path.join(src, "X.EXE")):
        raise GameError("no_exe", src)
    if os.path.normcase(src) == os.path.normcase(dst):
        raise GameError("mod_is_source", dst)
    if is_mod(dst):
        raise GameError("mod_exists", dst)          # its edits would be lost
    if os.path.exists(dst) and os.listdir(dst):
        raise GameError("mod_not_empty", dst)
    os.makedirs(dst, exist_ok=True)
    for name in os.listdir(src):
        p = os.path.join(src, name)
        if os.path.isfile(p) and name.upper() != MARK:
            shutil.copy2(p, os.path.join(dst, name))
    with open(os.path.join(dst, MARK), "w", encoding="utf-8", newline="\r\n") as f:
        f.write("F-29 Retaliator mod made by the F-29 Editor\n")
        f.write("source=%s\n" % src)
    return dst


def check_in_place(packed, start=0, segment=SEGMENT):
    """True when unpacking `packed` from the top of a segment to offset
    `start` of the same segment never writes over packed bytes not read yet."""
    base = segment - len(packed)
    out = start
    i = 0
    n = len(packed)
    while i < n:
        b = packed[i]
        if b != 0x26:
            i += 1
            run = 1
        else:
            c = packed[i + 1]
            if c == 0:
                i += 2
                run = 1
            elif c & 0x80:
                i += 2
                run = (c & 0x7F) + 2
            else:
                i += 3
                run = c + 2
        out += run
        if i < n and out > base + i:
            return False
    return True


def _write(path, data):
    tmp = path + ".new"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def apply(path, resources=None, exe_patches=None):
    """Write edits into the mod at path. resources: {(arc, idx): raw bytes};
    exe_patches: [(image offset, bytes)]. -> {(arc, idx): packed size}."""
    if not is_mod(path):
        raise GameError("not_mod", path)
    resources = resources or {}
    exe_path = os.path.join(path, "X.EXE")
    exe = bytearray(open(exe_path, "rb").read())
    hdr = struct.unpack_from("<H", exe, 8)[0] * 16
    img = bytes(exe[hdr:])
    archives = {}
    sizes = {}
    for arc, name in enumerate(ARCHIVES):
        if not any(k[0] == arc for k in resources):
            continue
        data = open(os.path.join(path, name), "rb").read()
        ptr, idx = ra.read_index(img, arc, len(data))
        out = bytearray()
        offs = []
        for i in range(len(idx) - 1):
            packed = data[idx[i][0]:idx[i + 1][0]]
            raw = resources.get((arc, i))
            if raw is not None:
                old = ra.unrle(packed)
                if (arc, i) in RESIZABLE:
                    if len(raw) > RESIZABLE[(arc, i)]:
                        raise GameError("placement_too_big", len(raw), RESIZABLE[(arc, i)])
                elif len(raw) != len(old):
                    raise GameError("bad_size", "%d/%d" % (arc, i), len(raw), len(old))
                if raw != old:
                    packed = ra.rle(raw)
                    if ra.unrle(packed) != raw:
                        raise GameError("pack_failed", "%d/%d" % (arc, i))
                    if len(packed) > MAX_PACKED:
                        raise GameError("packed_too_big", "%d/%d" % (arc, i), len(packed))
                    if (arc, i) in IN_PLACE and not check_in_place(packed):
                        raise GameError("packed_overlap", "%d/%d" % (arc, i))
                sizes[(arc, i)] = len(packed)
            offs.append(len(out))
            out += packed
        offs.append(len(out))
        if len(out) >= 1 << 24:
            raise GameError("packed_too_big", name, len(out))
        for i, off in enumerate(offs):
            exe[hdr + ptr + 4 * i:hdr + ptr + 4 * i + 3] = off.to_bytes(3, "little")
        archives[name] = bytes(out)
    for off, data in exe_patches or []:
        if off < 0 or hdr + off + len(data) > len(exe):
            raise GameError("bad_patch", off)
        exe[hdr + off:hdr + off + len(data)] = data
    for name, data in archives.items():
        _write(os.path.join(path, name), data)
    if archives or exe_patches:
        _write(exe_path, bytes(exe))
    return sizes
