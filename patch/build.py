# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""Builds the Sound Blaster patch from the user's own game files.

    python -I patch/build.py GAMEDIR TOWNS OUTDIR
    python -I patch/build.py --copy GAMEDIR TOWNS WORKDIR [--cycles N]
    python -I patch/build.py asm          (re-assemble patch/f29sb*.bin, needs NASM)

GAMEDIR  - F29 Retaliator for DOS (X.EXE of 19.03.1991 or 05.04.1991,
           RETAL.00, RETAL.01); with --copy also a folder above it
TOWNS    - the FM Towns CD image (.img/.bin/.iso or its .cue/.ccd), or a
           directory with RT.EXP and RT00.DAT copied from it (sound samples),
           or a directory with the image in it
OUTDIR   - receives the patched X.EXE and RETAL.00 and the new F29U.SND
           (other files unchanged)
WORKDIR  - --copy: a whole patched copy of the game in WORKDIR/RETAL and
           DOSBox Staging configs for it (f29u_dosbox.conf, f29u_speaker_dosbox.conf)

What changes:
- RETAL.00 resource 15 (the sound overlay, the last resource) gets the
  driver (f29sb.bin) and the samples appended; its dispatch entry for
  AH=06h points at the driver, which hooks the rest only if a card is found.
- F29U.SND (new, next to X.EXE): the three end-of-mission samples (effects
  28-30), which do not fit in the overlay's 64 KB segment. The driver reads
  it at start into the paragraphs after the overlay; without it those
  effects play the PC speaker tune through the card, as before.
- X.EXE: the RETAL.00 index sentinel (new file size) and the overlay's
  block size in the segment size table (overlay + F29U.SND). Nothing else.
"""
import hashlib
import math
import os
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
import iso9660  # noqa: E402
import retal_archive as ra  # noqa: E402
import towns_pcm as tp  # noqa: E402

ASM = os.path.join(HERE, "f29sb.asm")
BIN = os.path.join(HERE, "f29sb.bin")
BIN2 = os.path.join(HERE, "f29sb2.bin")

# What the driver expects of the original overlay, per game version.
# v1: X.EXE of 19.03.1991 (360K floppies; also sold on Steam/GOG)
V1 = {
    "name": "v1 (19.03.1991)",
    "ver": 1,
    "bin": BIN,
    "overlay_len": 7839,
    "base": 0x1EA0,
    "table": 0x0C5E,
    "entries": {0x06: 0x040C, 0x0D: 0x0C8C, 0x0E: 0x0D0A, 0x0F: 0x0C92, 0x10: 0x0C92,
                0x11: 0x0E16, 0x12: 0x0E16},
    "code": {0x0D30: "e4610c03e661b0b6e643",          # speaker gate on
             0x0D88: "8b7516fe4d14",                  # channel step
             0x0E16: "8ada d0e3 8bbf5c0e 8a4502".replace(" ", "")},
    "sizes": 0xFC16,                                  # 9 words, last = overlay
    "overlay_para": 0x1EA,
}
# v2: X.EXE of 05.04.1991 (720K floppy, Ocean CD); 15 renumbered functions,
# the effect tick is part of AH=04h, AdLib can play the effects on OPL2
V2 = {
    "name": "v2 (05.04.1991)",
    "ver": 2,
    "bin": BIN2,
    "overlay_len": 7957,
    "base": 0x1F20,
    "table": 0x0B5C,
    "entries": {0x04: 0x00D2, 0x05: 0x0C3B, 0x06: 0x0324, 0x08: 0x0B7A, 0x09: 0x0DC7,
                0x0A: 0x0DC7},
    "code": {0x00D2: "e8bc0b",                        # call effect tick (0C91h)
             0x0C86: "e4610c03e661b0b6e643",
             0x0D39: "8b7518fe4d16",
             0x0DC7: "8ada d0e3 8bbf110e 8a4502".replace(" ", ""),
             0x0359: "88166a01"},                     # device flags (016Ah)
    "sizes": 0xFD72,
    "overlay_para": 0x1F2,
}
VERSIONS = (V1, V2)
TOWNS_FD = 0x0192
ENG = 2
HOLD = 1
# PC effect -> (Towns voice, FD, envelope, flags); read from the Towns
# driver's jump table (RT.EXP 0xF0B9) and effect procedures 0xF0F5-0xF255.
TOWNS_FX = {
    1: (0, 0x192, 0x3F, ENG), 2: (16, 0x192, 0x4F, ENG), 3: (16, 0x192, 0x3F, ENG),
    4: (2, 0x192, 0x3F, 0), 5: (3, 0x192, 0x3F, 0),
    6: (8, 0x1C0, 0x20, 0), 7: (8, 0x1C0, 0x26, 0), 8: (8, 0x1C0, 0x2C, 0), 9: (8, 0x1C0, 0x32, 0),
    10: (8, 0x1C0, 0x38, 0), 11: (8, 0x1C0, 0x3E, 0), 12: (8, 0x1C0, 0x44, 0), 13: (8, 0x1C0, 0x3F, 0),
    14: (5, 0x1D0, 0x3F, 0), 15: (4, 0x192, 0x3F, 0), 16: (4, 0x1D0, 0x3F, 0), 17: (4, 0x170, 0x3F, 0),
    18: (5, 0x192, 0x3F, 0), 19: (6, 0x1E0, 0x1F, 0), 20: (7, 0x192, 0x3F, 0), 21: (12, 0x192, 0x3F, 0),
    22: (9, 0x192, 0x4F, 0), 23: (10, 0x192, 0x4F, 0), 24: (11, 0x192, 0x4F, 0), 25: (13, 0x192, 0x4F, 0),
    26: (14, 0x192, 0x3F, 0), 27: (15, 0x192, 0x4F, 0),
    # 28-30: end of mission, Towns bank A (FD 0x420 = 10742 Hz), kept at half
    # the rate (0x210) in F29U.SND; the game waits for them to end (0xF7E6).
    28: (17, 0x210, 0x3F, HOLD), 29: (18, 0x210, 0x3F, HOLD), 30: (19, 0x210, 0x3F, HOLD),
}
BANK_A = (17, 18, 19)    # voices in F29U.SND
# On the CD, bank A voices 17 and 18 are encoded wrongly (zero is both 0x80
# and 0x40, so the chip plays them full of clicks); voice 19 is plain
# sign-magnitude like bank B.
BANK_A_BROKEN = (17, 18)
SND_NAME = "F29U.SND"
SND_MAGIC = b"F29USND1"
TOWNS_EXP_MD5 = "1c3fcfcba9d09b319a5fa27344d07262"
ENV_FULL = 0x4F          # loudest envelope the game uses -> volume 127


class BuildError(RuntimeError):
    pass


def find_nasm():
    for c in (os.environ.get("NASM"), shutil.which("nasm"),
              os.path.join(os.environ.get("LOCALAPPDATA", ""), "bin", "NASM", "nasm.exe"),
              r"C:\Program Files\NASM\nasm.exe"):
        if c and os.path.isfile(c):
            return c
    return None


def assemble(ver=V1, out=None):
    nasm = find_nasm()
    if not nasm:
        raise BuildError("NASM not found (set NASM or put nasm in PATH)")
    out = out or ver["bin"]
    r = subprocess.run([nasm, "-f", "bin", "-DVER=%d" % ver["ver"], "-DBASE=0x%X" % ver["base"],
                        "-o", out, ASM],
                       capture_output=True, text=True)
    if r.returncode:
        raise BuildError("NASM:\n" + r.stdout + r.stderr)
    return open(out, "rb").read()


def parse_header(code, base):
    if code[:4] != b"F29U":
        raise BuildError("f29sb.bin: bad header")
    w = struct.unpack_from("<12H", code, 4)
    ver, on_dev, fx_map, nfx, fsz, smp_tab, nsmp, ssz, data_end, rate, bank = w[:11]
    if ver != 2:
        raise BuildError("f29sb.bin: header version %d" % ver)
    return dict(on_dev=on_dev, fx_map=fx_map - base, nfx=nfx, fsz=fsz, smp_tab=smp_tab - base,
                nsmp=nsmp, ssz=ssz, data_end=data_end, rate=rate, bank=bank - base)


def check_overlay(ov, ver):
    if len(ov) != ver["overlay_len"]:
        raise BuildError("sound overlay: %d bytes, expected %d" % (len(ov), ver["overlay_len"]))
    for ah, addr in ver["entries"].items():
        got = struct.unpack_from("<H", ov, ver["table"] + 2 * ah)[0]
        if got != addr:
            raise BuildError("sound overlay: AH=%02Xh -> %04X, expected %04X" % (ah, got, addr))
    for addr, hexs in ver["code"].items():
        if ov[addr:addr + len(hexs) // 2] != bytes.fromhex(hexs):
            raise BuildError("sound overlay: unexpected code at %04X" % addr)


def towns_files(towns):
    """RT.EXP and RT00.DAT from a directory or a CD image."""
    if os.path.isdir(towns):
        return [open(os.path.join(towns, n), "rb").read() for n in ("RT.EXP", "RT00.DAT")]
    try:
        iso = iso9660.open_image(towns)
        try:
            return [iso.get(n) for n in ("RT.EXP", "RT00.DAT")]
        finally:
            iso.close()
    except (OSError, iso9660.IsoError) as e:
        raise BuildError("FM Towns CD: %s" % e) from e


IMAGE_EXT = (".cue", ".ccd", ".iso", ".img", ".bin")


def find_towns(path):
    """A directory with RT.EXP / RT00.DAT, or the CD image in a directory -> path for towns_files()."""
    if not os.path.isdir(path):
        return path
    names = os.listdir(path)
    upper = {n.upper() for n in names}
    if {"RT.EXP", "RT00.DAT"} <= upper:
        return path
    for ext in IMAGE_EXT:
        for n in sorted(names):
            if n.lower().endswith(ext):
                return os.path.join(path, n)
    raise BuildError("no FM Towns CD image (%s) in %s" % (", ".join(IMAGE_EXT), path))


def find_game(path):
    """The folder with X.EXE and RETAL.00: PATH itself or a folder below it (RETAL, OCEAN/F29 ...)."""
    def has(d):
        names = {n.upper() for n in os.listdir(d)}
        return {"X.EXE", "RETAL.00", "RETAL.01"} <= names
    if not os.path.isdir(path):
        raise BuildError("game folder not found: %s" % path)
    found = []
    for d, dirs, _ in os.walk(path):
        dirs.sort()
        if d[len(path):].count(os.sep) > 3:
            dirs[:] = []
        if has(d):
            found.append(d)
    if not found:
        raise BuildError("no F29 Retaliator files (X.EXE, RETAL.00, RETAL.01) in %s" % path)
    if len(found) > 1:
        raise BuildError("more than one copy of the game in %s:\n  %s" % (path, "\n  ".join(found)))
    return found[0]


DOSBOX_CONF = """# F-29 Retaliator Ultimate - DOSBox Staging config (made by patch/build.py --copy)
# Start DOSBox in the folder of this file: dosbox -conf {name}
[dosbox]
machine = svga_s3
[cpu]
core = normal
cycles = fixed {cycles}
[speaker]
pcspeaker = true
[sblaster]
sbtype = {sbtype}
sbbase = 220
irq = 7
dma = 1
oplmode = opl2
[midi]
mpu401 = none
[autoexec]
mount c "."
c:
cd \\RETAL
X.EXE
exit
"""


def make_copy(game_dir, towns, work_dir, cycles=10000):
    """Patched copy of the whole game in WORK_DIR/RETAL plus DOSBox configs; the game folder is only read."""
    top = os.path.abspath(game_dir)
    src = find_game(top)
    dst = os.path.join(os.path.abspath(work_dir), "RETAL")
    nested = False
    for a in (top, src):
        try:
            nested = nested or os.path.commonpath([a, dst]) in (a, dst)
        except ValueError:                       # different drives
            pass
    if nested:
        raise BuildError("the copy must not be inside the game folder (or the other way round)")
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("README.txt"))     # our note in game/
    for n in os.listdir(dst):                    # files from a CD or a floppy are often read-only
        os.chmod(os.path.join(dst, n), 0o666)
    info = patch_game(src, find_towns(towns), dst)
    for name, sbtype in (("f29u_dosbox.conf", "sb2"), ("f29u_speaker_dosbox.conf", "none")):
        with open(os.path.join(work_dir, name), "w", encoding="ascii", newline="\n") as f:
            f.write(DOSBOX_CONF.format(name=name, cycles=cycles, sbtype=sbtype))
    info.update(game=src, copy=dst)
    return info


def towns_voices(towns):
    """-> {voice: (signed bytes, loop offset or None)} for every voice used;
    bank A voices (BANK_A) are repaired, filtered and at half their rate."""
    exp, dat = towns_files(towns)
    if hashlib.md5(exp).hexdigest() != TOWNS_EXP_MD5:
        raise BuildError("RT.EXP is not the one from the F29 Retaliator FM Towns CD")
    table = tp.find_dat_table(exp)
    k = [i for i, (a, n) in enumerate(table) if n == tp.BANK][0]
    (xo, xl), (ao, al), (bo, bl) = table[k - 1], table[k], table[k + 1]
    bank_b = dat[bo:bo + bl] + b"\0\0\0\0"
    bank_a = dat[ao:ao + al] + b"\0\0\0\0"
    with_x = dat[xo:xo + xl] + bank_b[xl:]
    vt = tp.find_voice_table(exp)
    out = {}
    for v in sorted({e[0] for e in TOWNS_FX.values()}):
        ram = with_x if v == 0 else bank_a if v in BANK_A else bank_b
        st, ls = vt[v]
        s = st << 8
        e = ram.find(b"\xff", s)
        if e < 0 or e - s > 0x8000:
            raise BuildError("Towns voice %d: no end marker" % v)
        if v in BANK_A:
            out[v] = (bank_a_pcm(ram[s:e], v in BANK_A_BROKEN), None)
            continue
        pcm = bytes(((b & 0x7F) if b & 0x80 else (-(b & 0x7F)) & 0xFF) for b in ram[s:e])
        loop = ls - s if s <= ls < e else None
        out[v] = (pcm, loop)
    return out


def bank_a_value(b):
    """Byte of the wrongly encoded bank A voices -> sample value."""
    if 0x80 <= b < 0xC0:
        return b - 0x80
    if 0x40 <= b < 0x80:
        return 0x40 - b
    if b < 0x20:
        return 63 - b
    if b < 0x40:
        return -b
    return b - 0xC0 + 64


def _biquad(kind, fc, q, fs):
    """RBJ biquad (a Butterworth section with this Q) -> (b0, b1, b2, a1, a2)."""
    w = 2 * math.pi * fc / fs
    al = math.sin(w) / (2 * q)
    c = math.cos(w)
    if kind == "lp":
        b = ((1 - c) / 2, 1 - c, (1 - c) / 2)
    else:
        b = ((1 + c) / 2, -(1 + c), (1 + c) / 2)
    a0 = 1 + al
    return (b[0] / a0, b[1] / a0, b[2] / a0, -2 * c / a0, (1 - al) / a0)


def _filter(x, sec):
    b0, b1, b2, a1, a2 = sec
    x1 = x2 = y1 = y2 = 0.0
    out = []
    for v in x:
        y = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, v, y1, y
        out.append(y)
    return out


def _filtfilt(x, secs, pad=1000):
    """Zero-phase filtering (forward, then backward) with odd extension at both ends."""
    pad = min(pad, len(x) - 1)
    y = ([2 * x[0] - v for v in x[pad:0:-1]] + list(x)
         + [2 * x[-1] - v for v in x[-2:-pad - 2:-1]])
    for sec in secs:
        y = _filter(y, sec)
    y.reverse()
    for sec in secs:
        y = _filter(y, sec)
    y.reverse()
    return y[pad:pad + len(x)]


BANK_A_FS = tp.CHIP_RATE * 0x420 / 2048
BANK_A_SECS = (_biquad("hp", 40, 1 / math.sqrt(2), BANK_A_FS),
               _biquad("lp", 2500, 1 / (2 * math.cos(math.pi / 8)), BANK_A_FS),
               _biquad("lp", 2500, 1 / (2 * math.cos(3 * math.pi / 8)), BANK_A_FS))


def bank_a_pcm(raw, broken):
    """Bank A voice -> signed bytes at half its rate: decoded (repaired if
    broken), DC removed, low-passed at 2.5 kHz (also the anti-alias filter),
    every second sample kept; repaired voices are scaled to a peak of 110."""
    if broken:
        x = [float(bank_a_value(b)) for b in raw]
    else:
        x = [float((b & 0x7F) if b & 0x80 else -(b & 0x7F)) for b in raw]
    y = _filtfilt(x, BANK_A_SECS)[::2]
    k = 110 / max(1.0, max(abs(v) for v in y)) if broken else 1.0
    return bytes(max(-127, min(127, round(v * k))) & 0xFF for v in y)


def step88(rate, mix_rate):
    return max(1, min(0xFFFF, round(rate * 256 / mix_rate)))


def build_overlay(ov, code, voices, ver):
    """Original overlay + driver + samples, tables filled in -> (overlay, F29U.SND)."""
    base = ver["base"]
    h = parse_header(code, base)
    img = bytearray(ov) + bytes(base - len(ov)) + bytearray(code)
    assert len(img) == h["data_end"]
    smp_no = {}
    tab = h["smp_tab"] + base
    in_ov = [v for v in sorted(voices) if v not in BANK_A]
    in_snd = [v for v in sorted(voices) if v in BANK_A]
    if len(voices) > h["nsmp"]:
        raise BuildError("too many samples")
    for n, v in enumerate(in_ov, 1):
        pcm, loop = voices[v]
        start = len(img)
        img += pcm
        struct.pack_into("<4H", img, tab + (n - 1) * h["ssz"], start, len(img),
                         0 if loop is None else start + loop, 0)
        smp_no[v] = n
    if len(img) > 0xFFF0:
        raise BuildError("overlay too big: %d bytes" % len(img))
    para = (len(img) + 15) // 16
    snd = bytearray(SND_MAGIC)
    for n, v in enumerate(in_snd, len(in_ov) + 1):
        pcm, loop = voices[v]
        start = len(snd)
        snd += pcm
        struct.pack_into("<4H", img, tab + (n - 1) * h["ssz"], start, len(snd),
                         0 if loop is None else start + loop, para)
        smp_no[v] = n
    if len(snd) > 0xFFF0:
        raise BuildError("%s too big: %d bytes" % (SND_NAME, len(snd)))
    struct.pack_into("<3H", img, h["bank"] + base, len(snd), para, sum(snd) & 0xFFFF)
    kmul = round(tp.CHIP_RATE / 2048 * 256 / h["rate"] * 256)
    fx = h["fx_map"] + base
    for e, (v, fd, env, flags) in TOWNS_FX.items():
        vol = min(127, round(env * 127 / ENV_FULL))
        rate = tp.CHIP_RATE * fd / 2048
        struct.pack_into("<4BH", img, fx + e * h["fsz"], smp_no[v], vol, flags, kmul,
                         step88(rate, h["rate"]))
    struct.pack_into("<H", img, ver["table"] + 2 * 6, h["on_dev"])
    return bytes(img), bytes(snd)


def game_version(img):
    """-> V1 or V2 from the segment size table of X.EXE."""
    for ver in VERSIONS:
        if len(img) < ver["sizes"] + 18:
            continue
        sizes = struct.unpack_from("<9H", img, ver["sizes"])
        if sizes[:4] != (0, 0x1000, 0x1000, 0x1000):
            continue
        if sizes[8] == ver["overlay_para"]:
            return ver
        raise BuildError("X.EXE %s is already patched" % ver["name"])
    raise BuildError("X.EXE is not a known F29 Retaliator version")


def patch_game(game_dir, towns_dir, out_dir, code=None):
    exe = bytearray(open(os.path.join(game_dir, "X.EXE"), "rb").read())
    hdr = struct.unpack_from("<H", exe, 8)[0] * 16
    img = exe[hdr:]
    ver = game_version(img)
    r00 = open(os.path.join(game_dir, "RETAL.00"), "rb").read()
    ptr, idx = ra.read_index(img, 0, len(r00))
    last = len(idx) - 2
    off15 = idx[last][0]
    ov = ra.unrle(r00[off15:])
    check_overlay(ov, ver)
    if code is None:
        code = open(ver["bin"], "rb").read()
    new_ov, snd = build_overlay(ov, code, towns_voices(towns_dir), ver)
    packed = ra.rle(new_ov)
    if len(packed) >= 0x10000:
        raise BuildError("packed overlay too big: %d bytes" % len(packed))
    new_r00 = r00[:off15] + packed
    sent = ptr + 4 * (len(idx) - 1)
    exe[hdr + sent:hdr + sent + 3] = len(new_r00).to_bytes(3, "little")
    block = (len(new_ov) + 15) // 16 + (len(snd) + 15) // 16
    struct.pack_into("<H", exe, hdr + ver["sizes"] + 16, block)
    os.makedirs(out_dir, exist_ok=True)
    open(os.path.join(out_dir, "X.EXE"), "wb").write(exe)
    open(os.path.join(out_dir, "RETAL.00"), "wb").write(new_r00)
    open(os.path.join(out_dir, SND_NAME), "wb").write(snd)
    return dict(version=ver["name"], overlay=len(new_ov), packed=len(packed), retal00=len(new_r00),
                snd=len(snd), extra_kb=(block - ver["overlay_para"]) * 16 / 1024,
                md5=hashlib.md5(new_r00).hexdigest())


def main():
    if sys.argv[1:] == ["asm"]:
        for ver in VERSIONS:
            code = assemble(ver)
            print("%s: %d bytes" % (os.path.basename(ver["bin"]), len(code)))
        return
    args = sys.argv[1:]
    copy = args[:1] == ["--copy"]
    cycles = 10000
    if copy:
        args = args[1:]
        if len(args) == 5 and args[3] == "--cycles" and args[4].isdigit():
            cycles = int(args[4])
            args = args[:3]
    if len(args) != 3:
        print(__doc__)
        sys.exit(2)
    try:
        if copy:
            info = make_copy(*args, cycles=cycles)
            print("game:  %(game)s\ncopy:  %(copy)s" % info)
        else:
            info = patch_game(args[0], find_towns(args[1]), args[2])
    except BuildError as e:
        print("error: %s" % e)
        sys.exit(1)
    except OSError as e:
        print("error: %s" % e)
        sys.exit(1)
    print("X.EXE %(version)s: overlay %(overlay)d bytes (packed %(packed)d), RETAL.00 %(retal00)d bytes, "
          "F29U.SND %(snd)d bytes, needs %(extra_kb).1f KB more memory" % info)


if __name__ == "__main__":
    main()
