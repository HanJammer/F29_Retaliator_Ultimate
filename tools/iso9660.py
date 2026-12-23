# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""Minimal read-only ISO 9660 reader for CD images (.iso with 2048-byte
sectors, or raw .img/.bin with 2352-byte Mode 1 sectors, as in CloneCD or
BIN/CUE dumps). Enough to pull a few files out of the FM Towns CD.

    python -I iso9660.py IMAGE            (list files)
    python -I iso9660.py IMAGE NAME OUT   (extract one file)
"""
import os
import struct
import sys


class IsoError(ValueError):
    pass


class Iso:
    def __init__(self, path):
        self.f = open(path, "rb")
        for size, skip in ((2048, 0), (2352, 16)):
            self.f.seek(16 * size + skip)
            pvd = self.f.read(2048)
            if pvd[1:6] == b"CD001" and pvd[0] == 1:
                self.size, self.skip = size, skip
                break
        else:
            raise IsoError("not an ISO 9660 image: %s" % path)
        self.root = pvd[156:156 + 34]

    def close(self):
        self.f.close()

    def read(self, lba, length):
        out = bytearray()
        while len(out) < length:
            self.f.seek(lba * self.size + self.skip)
            out += self.f.read(2048)
            lba += 1
        return bytes(out[:length])

    def _dir(self, rec):
        lba, length = struct.unpack_from("<I", rec, 2)[0], struct.unpack_from("<I", rec, 10)[0]
        data = self.read(lba, length)
        p = 0
        while p < len(data):
            n = data[p]
            if n == 0:
                p = (p // 2048 + 1) * 2048
                continue
            r = data[p:p + n]
            name = r[33:33 + r[32]]
            if name not in (b"\0", b"\1"):
                yield name.decode("latin1").split(";")[0], r
            p += n

    def walk(self, rec=None, prefix=""):
        for name, r in self._dir(rec or self.root):
            if r[25] & 2:
                yield from self.walk(r, prefix + name + "/")
            else:
                yield prefix + name, struct.unpack_from("<I", r, 2)[0], struct.unpack_from("<I", r, 10)[0]

    def get(self, name):
        """File by name (any directory, case-insensitive) -> bytes."""
        for path, lba, length in self.walk():
            if path.split("/")[-1].upper() == name.upper():
                return self.read(lba, length)
        raise IsoError("%s not found on the CD image" % name)


def open_image(path):
    """Accepts the image or its .cue/.ccd; returns an Iso."""
    base, ext = os.path.splitext(path)
    if ext.lower() in (".cue", ".ccd"):
        for e in (".img", ".bin", ".iso"):
            if os.path.isfile(base + e):
                return Iso(base + e)
        raise IsoError("no .img/.bin/.iso next to %s" % path)
    return Iso(path)


def main():
    iso = open_image(sys.argv[1])
    if len(sys.argv) == 2:
        for path, lba, length in iso.walk():
            print("%8d %8d %s" % (lba, length, path))
    else:
        with open(sys.argv[3], "wb") as f:
            f.write(iso.get(sys.argv[2]))


if __name__ == "__main__":
    main()
