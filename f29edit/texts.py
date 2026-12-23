# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""Texts of X.EXE. They are drawn by one interpreter (v1 0x5B6E): a byte
with bit 7 ends the string (the bit sits on its last character or on the
opcode of its last control code), 0x20-0x67 are characters, 0x68-0x7F
words from a dictionary (a table of pointers, words may hold words), and
bytes below 0x20 control codes:

  04 new line          03 n  line height      06 a b  colours
  07 n  colour         08 y x/2  position     09 x/2  column
  0A-1F  move right by (code - 9) pixels

Strings are found from the code that prints them, not by their look:
  - inline strings follow a call to the wrappers before the interpreter
    (a position word first for most entries), code goes on after them;
  - lists: SI = an address (mov si,imm or a table of pointers) and AL =
    the number of strings to skip (v1 0x5CEE counts bytes with bit 7).
Lists end where the strings stop looking like text, so the editor never
offers bytes it did not read as text.

Edits keep each string's length: characters and words may change, the
other control codes stay as they are and in the same order. A shorter
text spells words out or ends with 0A codes (one pixel each)."""
import re
import struct

from f29edit.game import GameError

PRINT_SIG = re.compile(rb"\xac\x50\xe8..\x58\xd0\xe0\x73\xf6\xc3", re.S)
SKIP_SIG = bytes.fromhex("5132ed8ac8e307acd0e073fbe2f959c3")
WRAP_SIG = re.compile(rb"\x5e\xe8..\xe8..\xff\xe6\x5e\xe8..\xff\xe6", re.S)
TOKEN_SIG = re.compile(rb"\x8b\xb4(..)\xe8", re.S)     # mov si,[si+table] / call print
ARGS = {3: 1, 4: 0, 6: 2, 7: 1, 8: 2, 9: 1}
FIRST_TOKEN, LAST_TOKEN = 0x68, 0x7C     # 7D-7F point at buffers and code
PAD = 0x0A
SEG = 0x10000                            # texts and the code live in DS = image start
MAX_LIST = 64
# writes to a fixed address (mov [m],al/ax; mov [m],reg; mov [m],imm;
# inc/dec byte [m]): strings the code changes at run time are left alone.
WRITE_SIG = re.compile(rb"[\xa2\xa3](..)|[\x88\x89\xc6\xc7\xfe][\x06\x0e\x16\x1e\x26\x2e\x36\x3e](..)", re.S)


# ---- the format ------------------------------------------------------------

def parse(img, a, limit=600):
    """String at a -> ([(kind, bytes)], end) with kind 'c' character, 't'
    word, 'k' control code (opcode without bit 7, then its arguments).
    None for bytes the interpreter would not read as a string."""
    out, i = [], a
    while i < len(img) and i - a < limit:
        b = img[i]
        c = b & 0x7F
        if c < 0x20:
            if c not in ARGS and c < 0x0A:
                return None
            n = ARGS.get(c, 0)
            out.append(("k", bytes([c]) + img[i + 1:i + 1 + n]))
            i += 1 + n
        else:
            out.append(("t" if c >= FIRST_TOKEN else "c", bytes([c])))
            i += 1
        if b & 0x80:
            return out, i
    return None


def _trim(els):
    """Without the 0A codes at the end: padding, not part of the text."""
    n = len(els)
    while n > 1 and els[n - 1] == ("k", bytes([PAD])):
        n -= 1
    return els[:n]


def _hex(b):
    return "{" + b.hex().upper() + "}"


class Texts:
    def __init__(self, img):
        self.img = img
        self.ok = False
        m = PRINT_SIG.search(img, 0, SEG)
        if not m:
            return
        self.print_at = m.start()
        t = TOKEN_SIG.search(img, self.print_at, self.print_at + 0x40)
        self.skip_at = img.find(SKIP_SIG, 0, SEG)
        w = WRAP_SIG.search(img, 0, SEG)
        if not t or self.skip_at < 0 or not w:
            return
        self.token_table = struct.unpack("<H", t.group(1))[0]
        self.tokens = {}
        for c in range(FIRST_TOKEN, LAST_TOKEN + 1):
            p = struct.unpack_from("<H", img, self.token_table + 2 * c)[0]
            if parse(img, p):
                self.tokens[c] = p
        self.wrap = w.start()
        self.writes = {}                         # address -> sites that may write it
        for m in WRITE_SIG.finditer(img, 0, SEG):
            a = struct.unpack("<H", m.group(1) or m.group(2))[0]
            for x in (a, a + 1):
                self.writes.setdefault(x, []).append(m.start())
        self.data = []                           # inline strings: data inside code
        self.ok = True

    def _is_code(self, s):
        """Does an instruction start at s? A linear sweep from many points
        before it falls into step with the real instructions; a match that
        sits inside another instruction's bytes (or in data) is not hit."""
        from capstone import Cs, CS_ARCH_X86, CS_MODE_16
        if any(a <= s < b for a, b in self.data):
            return False
        md, hit = Cs(CS_ARCH_X86, CS_MODE_16), 0
        for k in range(8, 40):
            for i in md.disasm(self.img[s - k:s + 6], s - k):
                if i.address >= s:
                    hit += i.address == s
                    break
        return hit >= 16

    def written(self, a, end):
        return any(self._is_code(s) for x in range(a, end) for s in self.writes.get(x, ()))

    # ---- text <-> elements ----

    def expand(self, c, depth=0):
        """Plain text of word c."""
        if depth > 4 or c not in self.tokens:
            return _hex(bytes([c]))
        return self.text(parse(self.img, self.tokens[c])[0], depth + 1)

    def text(self, els, depth=0):
        out = []
        for kind, b in els:
            if kind == "c":
                out.append(chr(b[0]) if b[0] < 0x60 else _hex(b))
            elif kind == "t":
                out.append(self.expand(b[0], depth))
            elif b == b"\x04":
                out.append("|")
            else:
                out.append(_hex(b))
        return "".join(out)

    def _units(self, text):
        """Text -> [(kind, bytes)] without words: '|' new line, {..} raw."""
        out, i = [], 0
        text = text.upper()
        while i < len(text):
            ch = text[i]
            if ch == "|":
                out.append(("k", b"\x04"))
                i += 1
            elif ch == "{":
                j = text.find("}", i)
                try:
                    b = bytes.fromhex(text[i + 1:j]) if j > i else b""
                except ValueError:
                    b = b""
                if len(b) == 1 and 0x60 <= b[0] < FIRST_TOKEN:
                    out.append(("c", b))                # special glyph
                elif len(b) == 1 and FIRST_TOKEN <= b[0] < 0x80 and b[0] not in self.tokens:
                    out.append(("t", b))                # a word filled in by the game
                elif b and (b[0] in ARGS or 0x0A <= b[0] < 0x20) and len(b) == 1 + ARGS.get(b[0], 0):
                    out.append(("k", b))
                else:
                    raise GameError("bad_text", text[i:j + 1 if j > i else i + 8])
                i = j + 1
            elif 0x20 <= ord(ch) < 0x60:
                out.append(("c", ch.encode("ascii")))
                i += 1
            else:
                raise GameError("bad_char", ch)
        return out

    def encode(self, text, size, words=None):
        """Text -> exactly size bytes, or GameError. Words (all by default)
        are used where they fit; leftover bytes become 0A codes."""
        units = self._units(text)
        if not units:
            raise GameError("bad_text", text)
        words = self.tokens if words is None else words
        plain = {c: self._units(self.expand(c)) for c in words}
        n = len(units)
        # reach[i] = set of byte lengths that can encode units[i:]
        reach = [set() for _ in range(n + 1)]
        reach[n].add(0)
        moves = [[] for _ in range(n)]
        for i in range(n - 1, -1, -1):
            moves[i].append((1, len(units[i][1]), None))
            for c, u in plain.items():
                if u and units[i:i + len(u)] == u:
                    moves[i].append((len(u), 1, c))
            for step, cost, _c in moves[i]:
                reach[i].update(x + cost for x in reach[i + step] if x + cost <= size)
        if not reach[0]:
            raise GameError("text_too_long", self._shortest(moves, n), size)
        best = size if size in reach[0] else max(reach[0])
        els, i, left = [], 0, best
        while i < n:
            for step, cost, c in moves[i]:
                if left - cost in reach[i + step]:
                    els += units[i:i + step] if c is None else [("t", bytes([c]))]
                    i, left = i + step, left - cost
                    break
        els += [("k", bytes([PAD]))] * (size - best)
        out = bytearray(b"".join(b for _k, b in els))
        last = len(out) - len(els[-1][1])
        out[last] |= 0x80
        return bytes(out)

    @staticmethod
    def _shortest(moves, n):
        best = [0] * (n + 1)
        for i in range(n - 1, -1, -1):
            best[i] = min(cost + best[i + step] for step, cost, _c in moves[i])
        return best[0]

    # ---- finding the strings ----

    def _callers(self, target):
        img, out = self.img, []
        for m in re.finditer(rb"\xe8", img[:SEG]):
            a = m.start()
            if a + 3 <= SEG and (a + 3 + struct.unpack_from("<h", img, a + 1)[0]) & 0xFFFF == target:
                out.append(a)
        return out

    def _si_before(self, call):
        """mov si,imm16 or mov si,[reg+table] shortly before a call, as
        (kind, value) with the code between them decoding to the call."""
        from capstone import Cs, CS_ARCH_X86, CS_MODE_16
        md = Cs(CS_ARCH_X86, CS_MODE_16)
        for k in range(3, 24):
            a = call - k
            b = self.img[a:a + 4]
            if b[:1] == b"\xbe":
                kind, v = "imm", struct.unpack_from("<H", b, 1)[0]
            elif b[:1] == b"\x8b" and b[1] in (0xB4, 0xB7):
                kind, v = "table", struct.unpack_from("<H", b, 2)[0]
            else:
                continue
            ends = [i.address + i.size for i in md.disasm(self.img[a:call], a)]
            if ends and ends[-1] == call and all(e <= call for e in ends):
                return kind, v
        return None

    def plausible(self, a):
        p = parse(self.img, a) if 0 <= a < SEG else None
        if not p:
            return None
        els, end = p
        t = self.text(_trim(els))
        letters = sum(ch.isalpha() for ch in t)
        good = sum(ch.isalnum() or ch in " .,:;!?'-|()/\"&+=" for ch in t)
        if letters < 2 or good < 0.8 * len(t):
            return None
        return els, end

    def scan(self, layout=None):
        """[{at, size, kind, group, text, uses (+ used_by for words)}] in
        address order. layout: such a list from the game a mod was made
        from - its strings are where they were, while an edited text may
        no longer look like one (a list would end at it)."""
        if not self.ok:
            return []
        found = {}
        if layout is not None:
            for s in layout:
                p = parse(self.img, s["at"])
                if p and p[1] == s["at"] + s["size"]:
                    found[s["at"]] = dict(at=s["at"], size=s["size"], kind=s["kind"], group=s["group"], els=p[0])
            return self._finish(found)

        def add(a, kind, group, single=False):
            # a string the code changes at run time is skipped (a list goes
            # on after it); one on top of another ends the list
            n = 0
            while n < (1 if single else MAX_LIST):
                p = self.plausible(a)
                if not p or a in found or any(a < s["at"] + s["size"] and s["at"] < p[1] for s in found.values()):
                    return
                if not self.written(a, p[1]):
                    found[a] = dict(at=a, size=p[1] - a, kind=kind, group=group, els=p[0])
                a, n = p[1], n + 1

        w = self.wrap
        inline = []
        for entry, pos in ((w - 13, 2), (w - 8, 2), (w - 3, 2), (w, 2), (w + 9, 0)):
            for c in self._callers(entry):
                p = parse(self.img, c + 3 + pos)
                if p:
                    inline.append((c, c + 3 + pos))
                    self.data.append((c + 3, p[1]))
        for c, a in inline:
            add(a, "inline", c, single=True)
        for entry, single in ((self.print_at, True), (self.print_at - 6, True),
                              (self.skip_at, False), (self.skip_at + 16, False)):
            for c in self._callers(entry):
                s = self._si_before(c)
                if not s:
                    continue
                kind, v = s
                if kind == "imm":
                    add(v, "list" if not single else "single", v, single)
                elif v != self.token_table:
                    # a table of pointers; its length is not known: it ends
                    # at two pointers in a row that do not lead to text, or
                    # where it runs into a string. A pointer must land just
                    # after the end of a string (bit 7) or of the table.
                    miss = 0
                    for k in range(8):
                        e = v + 2 * k
                        if any(x["at"] <= e + 1 and e < x["at"] + x["size"] for x in found.values()):
                            break
                        p = struct.unpack_from("<H", self.img, e)[0]
                        if self.plausible(p) and (self.img[p - 1] & 0x80 or v <= p - 1 < v + 16):
                            add(p, "list", v, single)
                            miss = 0
                        else:
                            miss += 1
                            if miss == 2:
                                break
        for c, a in self.tokens.items():
            if a not in found:
                p = parse(self.img, a)
                found[a] = dict(at=a, size=p[1] - a, kind="word", group=c, els=p[0])
            else:
                found[a].update(kind="word", group=c)
        return self._finish(found)

    def _finish(self, found):
        out = []
        for a in sorted(found):
            s = found.pop(a)
            els = s.pop("els")
            s["text"] = self.text(_trim(els))
            s["uses"] = sorted({b[0] for k, b in els if k == "t" and b[0] in self.tokens})
            out.append(s)
        for s in out:
            if s["kind"] == "word":
                s["used_by"] = sum(s["group"] in x["uses"] for x in out)
        return out

    def words_for(self, s):
        """Words a string may use: a word only lower ones (no loops)."""
        if s["kind"] == "word":
            return {c: a for c, a in self.tokens.items() if c < s["group"]}
        return self.tokens

    def patch(self, s, text):
        """New bytes for string s (from scan) -> [(offset, bytes)]."""
        old = self.img[s["at"]:s["at"] + s["size"]]
        if text == s["text"]:
            return []
        units = self._units(text)
        fixed = lambda els: [b for k, b in els if (k == "k" and b != b"\x04") or (k == "t" and b[0] not in self.tokens)]
        keep = fixed(_trim(self._flat(parse(self.img, s["at"])[0])))
        if fixed(units) != keep:
            raise GameError("text_codes", " ".join(_hex(b) for b in keep))
        new = self.encode(text, s["size"], self.words_for(s))
        if sum(b >> 7 for b in new) != sum(b >> 7 for b in old):
            raise GameError("text_codes", " ".join(_hex(b) for b in keep))
        return [(s["at"], new)]

    def _flat(self, els, depth=0):
        """Elements with words opened (what the player sees)."""
        out = []
        for k, b in els:
            if k == "t" and b[0] in self.tokens and depth < 4:
                out += self._flat(parse(self.img, self.tokens[b[0]])[0], depth + 1)
            else:
                out.append((k, b))
        return out
