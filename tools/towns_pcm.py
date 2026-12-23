# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""Extract the PCM sound effects of the FM Towns F29 Retaliator (Imagineer, 1993).

python -I towns_pcm.py TOWNSDIR OUTDIR

TOWNSDIR holds RT.EXP and RT00.DAT (files from the game CD).

How the game plays them (RT.EXP, 16-bit sound code around file offset 0xEF77):
- RT.EXP has a table of (offset, length) pairs for RT00.DAT. Sound uses its last
  three entries: block X (10351 bytes, loaded on demand to wave address 0),
  bank A (65532 bytes, loaded on demand, three long voices) and bank B (65532
  bytes, the resident effects). Banks are full images of the RF5C68 wave RAM.
- A voice table of 4-byte entries (ST byte, 0, LS word) is followed by the
  driver variables: channel mask 0xFF, then envelope 0x3F and pitch 0x0192.
  ST is the high byte of the start address, LS the loop address. The chip plays
  from ST*256 to the 0xFF stop byte, then jumps to LS; an LS that points at a
  0xFF byte means one-shot.
- Sample bytes are sign-magnitude: bit 7 set = positive, bits 0-6 = magnitude.
- Pitch register FD: output rate = 20833 Hz * FD / 2048 (8 MHz / 384 chip rate).
  The default FD is 0x0192 (4089 Hz); bank A voices use 0x0420 (10742 Hz).
  Some effects use other FD values (see docs/ANALIZA.md); WAVs use the default
  or, for voices that are only played at one other FD, that value (FD_ONLY).
"""
import os
import struct
import sys
import wave

BANK = 0xFFFC
CHIP_RATE = 20833
FD_DEFAULT = 0x0192
FD_BANK_A = 0x0420
VARS = b"\xff\x00\x00\x00\x00\x3f\x92\x01"
# Voices the game only ever plays with a non-default FD (read from RT.EXP code:
# explosion procs 0xF13E-0xF16F use 0x01C0, proc 0xF1CE uses 0x01E0).
FD_ONLY = {8: 0x01C0, 6: 0x01E0}


def find_dat_table(exp):
    """Return the (offset, length) list of the RT00.DAT table in RT.EXP."""
    for i in range(len(exp) - 16):
        a0, l0, a1, l1 = struct.unpack_from("<4I", exp, i)
        if l0 == BANK and l1 == BANK and a1 == a0 + l0:
            p = i
            while p >= 8:
                a, l = struct.unpack_from("<II", exp, p - 8)
                if a + l != struct.unpack_from("<I", exp, p)[0] or l > 0x100000:
                    break
                p -= 8
            out = []
            while True:
                a, l = struct.unpack_from("<II", exp, p)
                if out and a != out[-1][0] + out[-1][1]:
                    break
                out.append((a, l))
                p += 8
            return out
    raise ValueError("RT00.DAT table not found in RT.EXP")


def find_voice_table(exp):
    """Return [(st, ls)] of the voice table (block X entry first)."""
    end = exp.find(VARS)
    if end < 0:
        raise ValueError("voice table not found in RT.EXP")
    p = end - 4
    while p >= 0 and exp[p + 1] == 0:
        p -= 4
    p += 4
    return [(exp[q], struct.unpack_from("<H", exp, q + 2)[0]) for q in range(p, end, 4)]


def to_unsigned(b):
    """Sign-magnitude RF5C68 byte -> unsigned 8-bit PCM byte."""
    m = b & 0x7F
    return 128 + m if b & 0x80 else 128 - m


def render(ram, st, ls, loops=3):
    """Bytes the chip plays: start..stop, then the loop part `loops` times."""
    s = st << 8
    e = ram.find(b"\xff", s)
    out = ram[s:e]
    le = ram.find(b"\xff", ls)
    looped = ls != e and le > ls
    if looped:
        out += ram[ls:le] * loops
    return out, looped


def write_wav(path, pcm, rate):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(1)
        w.setframerate(rate)
        w.writeframes(bytes(to_unsigned(b) for b in pcm))


def main():
    src, out = sys.argv[1], sys.argv[2]
    exp = open(os.path.join(src, "RT.EXP"), "rb").read()
    dat = open(os.path.join(src, "RT00.DAT"), "rb").read()
    table = find_dat_table(exp)
    k = [i for i, (a, l) in enumerate(table) if l == BANK][0]
    (xo, xl), (ao, al), (bo, bl) = table[k - 1], table[k], table[k + 1]
    bank_b = dat[bo:bo + bl] + b"\0\0\0\0"
    bank_a = dat[ao:ao + al] + b"\0\0\0\0"
    with_x = dat[xo:xo + xl] + bank_b[xl:]
    voices = find_voice_table(exp)
    first_a = max(i for i in range(1, len(voices)) if voices[i][0] < voices[i - 1][0])
    os.makedirs(out, exist_ok=True)
    for i, (st, ls) in enumerate(voices):
        if i == 0:
            ram, fd, name = with_x, FD_DEFAULT, "x"
        elif i < first_a:
            ram, fd, name = bank_b, FD_ONLY.get(i, FD_DEFAULT), "b"
        else:
            ram, fd, name = bank_a, FD_BANK_A, "a"
        pcm, looped = render(ram, st, ls)
        rate = CHIP_RATE * fd // 2048
        fn = "towns_v%02d_%s%02x%s.wav" % (i, name, st, "_loop" if looped else "")
        write_wav(os.path.join(out, fn), pcm, rate)
        print("%-24s ST %02x LS %04x  %6d bytes  %5d Hz  %.2f s" % (
            fn, st, ls, len(pcm), rate, len(pcm) / rate))


if __name__ == "__main__":
    main()
