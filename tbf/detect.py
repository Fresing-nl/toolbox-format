"""File types: the rules that recognise a file, and which type a file is (FORMAT.md section 5).

``load_types()`` reads the built-in list (types.json); ``detect(path, types)`` names a file's type.
Written to be copied: the same steps in JavaScript give the same answer (section 5.3 says how).
"""
from __future__ import annotations

import os
import re
import struct
import zlib
from pathlib import Path

from .names import EXT, TYPE_ID, JsonError, extension, is_dotted_type, load_json

HEAD = 65536                 # bytes of a file a rule may look at
ZIP_JSON_MAX = 2**20         # a JSON file inside a zip a rule may read
MAX_DEPTH = 4                # all / any / not inside each other
MAX_PATTERN = 200
TYPES_FILE = Path(__file__).resolve().parent.parent / "types.json"
_SPACE = b" \t\r\n"


# ---------------------------------------------------------------- the rules themselves
MAX_COUNT = 4294967294       # the largest number in a count Python's re can hold


def _set_problem(p: str, i: int) -> tuple[int, str | None]:
    """a set [ … ] that starts at p[i]: (index of its closing ], why it is not allowed or None)"""
    i += 1
    if p[i:i + 1] == "^":
        i += 1
    if p[i:i + 1] == "]":
        return i, "has an empty [] group"
    items = []                                   # (text, is a class like \d)
    while i < len(p) and p[i] != "]":
        if p[i] == "[":                          # Python warns that these will mean something else one day (P9)
            return i, "has a [ inside a set (write \\[)"
        if p[i] in "-&|~" and p[i + 1:i + 2] == p[i]:
            return i, f"has {p[i] * 2} inside a set (Python will read it as a set operation one day)"
        if p[i] == "\\":
            nxt = p[i + 1:i + 2]
            if not nxt:
                return i, "ends with a backslash"
            if nxt.isalnum() and nxt not in "sSdDwW":
                return i, f"uses \\{nxt} (only \\s \\S \\d \\D \\w \\W and escaped signs are allowed)"
            items.append((p[i:i + 2], nxt in "sSdDwW"))
            i += 2
        else:
            items.append((p[i], False))
            i += 1
    if i >= len(p):
        return i, "has a [ that is never closed"
    k = 0
    while k < len(items):                        # a - between two items is a range: neither end may be \d, \s, \w …
        if k + 2 < len(items) and items[k + 1] == ("-", False):
            if items[k][1] or items[k + 2][1]:
                return i, "has a range in a set that starts or ends at \\s, \\d or \\w (like [\\d-z])"
            k += 3
        else:
            k += 1
    return i, None


def pattern_problem(p) -> str | None:
    """why a head_matches pattern is not one JavaScript and Python read alike (section 5.2); None when it is"""
    if not isinstance(p, str) or not p:
        return "is empty"
    if len(p) > MAX_PATTERN:
        return f"is longer than {MAX_PATTERN} characters"
    if any(ord(c) < 32 or ord(c) > 126 for c in p):
        return "holds a character outside plain ASCII"
    i, counted = 0, False                        # counted: the last thing was a count (* + ? {n,m})
    while i < len(p):
        c = p[i]
        was, counted = counted, False
        if c == "\\":
            nxt = p[i + 1:i + 2]
            if not nxt:
                return "ends with a backslash"
            if nxt.isalnum() and nxt not in "sSdDwW":
                return f"uses \\{nxt} (only \\s \\S \\d \\D \\w \\W and escaped signs are allowed)"
            i += 2
            continue
        if c == "[":
            i, why = _set_problem(p, i)
            if why:
                return why
        elif c in "^$":
            return f"uses {c} (say where the file starts with starts_with instead)"
        elif c == ".":
            return "uses a bare . (it means different things in JavaScript and Python; write a set like [^\\n])"
        elif c == "(" and p[i + 1:i + 2] == "?":
            return "uses a (?…) group"
        elif c == "{":
            m = re.match(r"\{([0-9]+)(,([0-9]*))?\}", p[i:])
            if not m:
                return "has a { that is not a count like {2}, {2,} or {2,5}"
            if any(n and int(n) > MAX_COUNT for n in (m.group(1), m.group(3))):
                return f"has a count larger than {MAX_COUNT}"
            i += m.end() - 1
            counted = True
        elif c in "*+":
            if was:
                return f"has {c} right after another count"
            counted = True
        elif c == "?":
            counted = not was                   # a ? after a count makes it lazy; it is not a count itself
        i += 1
    try:
        re.compile(p, re.ASCII)
    except (re.error, OverflowError, RecursionError) as e:
        return f"is not a pattern ({e})"
    return None


def rule_problems(rule, where: str, depth: int = 1) -> list[str]:
    """what is wrong with a detect rule (an empty list when nothing is)"""
    if not isinstance(rule, dict) or len(rule) != 1:
        return [f"{where}: a rule is an object with exactly one key"]
    (key, v), = rule.items()
    if key in ("all", "any"):
        if depth >= MAX_DEPTH:
            return [f"{where}: rules are nested deeper than {MAX_DEPTH}"]
        if not isinstance(v, list) or not v:
            return [f"{where}/{key}: needs a list of at least one rule"]
        return [m for i, r in enumerate(v) for m in rule_problems(r, f"{where}/{key}/{i}", depth + 1)]
    if key == "not":
        if depth >= MAX_DEPTH:
            return [f"{where}: rules are nested deeper than {MAX_DEPTH}"]
        return rule_problems(v, f"{where}/not", depth + 1)
    if key == "starts_with":
        ok = isinstance(v, str) and 0 < len(v) <= 64 and all(32 < ord(c) < 127 for c in v)
        return [] if ok else [f"{where}/starts_with: 1 to 64 plain ASCII characters without spaces"]
    if key == "starts_with_hex":
        ok = isinstance(v, str) and re.fullmatch(r"([0-9a-f]{2}){1,64}", v)
        return [] if ok else [f"{where}/starts_with_hex: 1 to 64 bytes as lower-case hex"]
    if key == "head_matches":
        why = pattern_problem(v)
        return [f"{where}/head_matches: the pattern {why}"] if why else []
    if key in ("zip_has", "zip_json"):
        want = {"file"} if key == "zip_has" else {"file", "field", "equals"}
        if not isinstance(v, dict) or set(v) != want or not all(isinstance(x, str) and x for x in v.values()):
            return [f"{where}/{key}: needs exactly {', '.join(sorted(want))} (texts)"]
        f = v["file"]
        if not all(32 <= ord(c) < 127 for c in f):
            return [f"{where}/{key}: the name of a file inside a zip is plain ASCII (5.2)"]
        if f.startswith("/") or "\\" in f or any(part in ("", ".", "..") for part in f.split("/")):
            return [f"{where}/{key}: {f!r} is not a plain path inside a zip"]
        return []
    return [f"{where}: {key!r} is not a rule this version knows"]


def _uses_pattern(rule) -> bool:
    """a valid rule holds a head_matches somewhere (rules are at most 4 deep)"""
    (key, v), = rule.items()
    if key in ("all", "any"):
        return any(_uses_pattern(r) for r in v)
    if key == "not":
        return _uses_pattern(v)
    return key == "head_matches"


def type_problems(t, where: str, own: bool) -> list[str]:
    """what is wrong with one type of a list (types.json, or the types of a tool's manifest when ``own``)"""
    if not isinstance(t, dict):
        return [f"{where}: a type is an object"]
    out = []
    extra = set(t) - {"id", "name", "extensions", "detect", "by_content"}
    if extra:
        out.append(f"{where}: unknown field(s) {', '.join(sorted(extra))}")
    tid = t.get("id")
    if own:
        if not is_dotted_type(tid):
            out.append(f"{where}/id: a tool's own type is named like a tool, with dots (com.example.widget) – "
                       "short names belong to the built-in list")
    elif not (isinstance(tid, str) and TYPE_ID.fullmatch(tid)):
        out.append(f"{where}/id: a built-in type is 1 to 32 of a–z, 0–9 and -")
    if not (isinstance(t.get("name"), str) and 0 < len(t["name"]) <= 60):
        out.append(f"{where}/name: a name of 1 to 60 characters")
    exts = t.get("extensions")
    if not (isinstance(exts, list) and exts and all(isinstance(e, str) and EXT.fullmatch(e) for e in exts)
            and len(set(exts)) == len(exts)):
        out.append(f"{where}/extensions: at least one extension like \".step\" (lower case, with its dot), none twice")
    if "detect" in t:
        problems = rule_problems(t["detect"], f"{where}/detect")
        out += problems
        if own and not problems and _uses_pattern(t["detect"]):
            out.append(f"{where}/detect: a tool's own type may not use head_matches – a careless pattern can take "
                       "minutes and would stall every tool; only the built-in list may (5.1)")
    if "by_content" in t and not isinstance(t["by_content"], bool):
        out.append(f"{where}/by_content: true or false")
    if t.get("by_content") and "detect" not in t:
        out.append(f"{where}: by_content needs a detect rule")
    return out


def load_types(path: Path | str | None = None) -> list[dict]:
    """the built-in types, in the order of the list (raises JsonError / ValueError when the list is broken)"""
    doc = load_json(Path(path or TYPES_FILE).read_bytes())
    problems = [m for i, t in enumerate(doc.get("types") or [{}]) for m in type_problems(t, f"types/{i}", own=False)]
    if problems:
        raise ValueError("; ".join(problems))
    return doc["types"]


# ---------------------------------------------------------------- reading a zip (section 5.2, "A zip is read like this")
ZIP_TAIL = 65557             # an end record and the longest comment
ZIP_DIR_MAX = 64 * 2**20


def _u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def _u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def _u64(b, o):
    return struct.unpack_from("<Q", b, o)[0]


def _read_at(fh, size: int, offset: int, n: int) -> bytes:
    """n bytes from offset, fewer at the end of the file, none past it. The offset comes from the file itself, so it
    is checked before the seek: a seek far past the end is an OSError on some systems, and an OSError here must only
    ever mean "cannot be read right now" (section 2), never "not a zip"."""
    if offset < 0 or offset >= size or n <= 0:
        return b""
    fh.seek(offset)
    return fh.read(min(n, size - offset))


def zip_index(fh, size: int) -> dict[str, dict] | None:
    """The list of a zip: name -> entry, or None when the file is not a zip these steps can read. An OSError is
    passed on: a file another program holds is "cannot be read right now", never "not a zip" (section 2)."""
    try:
        tail_len = min(size, ZIP_TAIL)
        tail = _read_at(fh, size, size - tail_len, tail_len)
        e = tail.rfind(b"PK\x05\x06", 0, max(len(tail) - 22, -1) + 4)
        if e < 0:
            return None
        pos = size - tail_len + e
        count, cd_size, cd_off, shift = _u16(tail, e + 10), _u32(tail, e + 12), _u32(tail, e + 16), 0
        if count == 0xFFFF or cd_size == 0xFFFFFFFF or cd_off == 0xFFFFFFFF:
            loc = e - 20
            if loc < 0 or tail[loc:loc + 4] != b"PK\x06\x07":
                return None
            r = _read_at(fh, size, _u64(tail, loc + 8), 56)
            if len(r) < 56 or r[:4] != b"PK\x06\x06":
                return None
            count, cd_size, cd_off = _u64(r, 32), _u64(r, 40), _u64(r, 48)
        else:
            shift = pos - cd_size - cd_off          # bytes put in front of the zip
            if shift < 0:
                return None
            cd_off += shift
        if cd_off + cd_size > size or cd_size > ZIP_DIR_MAX:
            return None
        cd = _read_at(fh, size, cd_off, cd_size)
        out, p = {}, 0
        for _ in range(count):
            if p + 46 > len(cd) or cd[p:p + 4] != b"PK\x01\x02":
                return None
            flags, name_len, extra_len, comment_len = _u16(cd, p + 8), _u16(cd, p + 28), _u16(cd, p + 30), _u16(cd, p + 32)
            ent = {"flags": flags, "method": _u16(cd, p + 10), "crc": _u32(cd, p + 16), "csize": _u32(cd, p + 20),
                   "usize": _u32(cd, p + 24), "offset": _u32(cd, p + 42) + shift}
            if p + 46 + name_len + extra_len + comment_len > len(cd):
                return None
            raw = cd[p + 46:p + 46 + name_len]
            name = raw.decode("utf-8", "replace") if flags & 0x800 else raw.decode("latin-1")
            x, end = p + 46 + name_len, p + 46 + name_len + extra_len
            while x + 4 <= end:                     # zip64 sizes
                ident, length = _u16(cd, x), _u16(cd, x + 2)
                if ident == 1:
                    q = x + 4
                    if ent["usize"] == 0xFFFFFFFF:
                        ent["usize"] = _u64(cd, q)
                        q += 8
                    if ent["csize"] == 0xFFFFFFFF:
                        ent["csize"] = _u64(cd, q)
                        q += 8
                    if ent["offset"] == 0xFFFFFFFF + shift:
                        ent["offset"] = _u64(cd, q) + shift
                x += 4 + length
            out[name] = ent
            p += 46 + name_len + extra_len + comment_len
        return out
    except (struct.error, OverflowError, ValueError):
        return None


def zip_read(fh, size: int, ent: dict) -> bytes | None:
    """the bytes of one entry (stored or deflated, not encrypted, CRC checked), or None; an OSError is passed on"""
    try:
        if ent["flags"] & 1 or ent["method"] not in (0, 8) or ent["csize"] > ent["usize"] + (ent["usize"] >> 10) + 64:
            return None                         # more packed bytes than deflate ever needs: never read (5.2, step 7)
        h = _read_at(fh, size, ent["offset"], 30)
        if len(h) < 30 or h[:4] != b"PK\x03\x04":
            return None
        start = ent["offset"] + 30 + _u16(h, 26) + _u16(h, 28)
        if start + ent["csize"] > size:
            return None
        packed = _read_at(fh, size, start, ent["csize"])
        if len(packed) != ent["csize"]:
            return None
        if ent["method"] == 0:
            data = packed
        else:
            d = zlib.decompressobj(-15)
            data = d.decompress(packed, ent["usize"] + 1)
            if len(data) > ent["usize"] or not d.eof or d.unused_data or d.unconsumed_tail:
                return None
        return data if len(data) == ent["usize"] and zlib.crc32(data) == ent["crc"] else None
    except (struct.error, OverflowError, ValueError, zlib.error, MemoryError):
        return None


# ---------------------------------------------------------------- looking at a file
class Sniff:
    """what the rules may see of one file: its first bytes, and when it is a zip, its list of names"""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        with open(self.path, "rb") as fh:
            self.head = fh.read(HEAD)
        self._zip: dict | None | bool = False       # False = not looked yet, None = not a zip

    @property
    def text(self) -> str:
        """the head as text for head_matches: every byte of 0x80 and up reads as '?' (section 5.2)"""
        return "".join(chr(b) if b < 0x80 else "?" for b in self.head)

    def starts_with(self, want: bytes, skip: bool) -> bool:
        head = self.head
        if skip:
            if head[:3] == b"\xef\xbb\xbf":
                head = head[3:]
            head = head.lstrip(_SPACE)
        return head.startswith(want)

    def names(self) -> dict | None:
        if self._zip is False:                  # an OSError goes to the caller: cannot be read right now
            with open(self.path, "rb") as fh:
                self._zip = zip_index(fh, os.fstat(fh.fileno()).st_size)
        return self._zip

    def zip_json(self, name: str):
        entries = self.names()
        if not entries or name not in entries or entries[name]["usize"] > ZIP_JSON_MAX:
            return None
        with open(self.path, "rb") as fh:       # an OSError goes to the caller
            data = zip_read(fh, os.fstat(fh.fileno()).st_size, entries[name])
        try:
            return None if data is None else load_json(data, "last")    # a key twice: the last, as in JavaScript
        except JsonError:
            return None


def matches(rule: dict, f: Sniff) -> bool:
    (key, v), = rule.items()
    if key == "all":
        return all(matches(r, f) for r in v)
    if key == "any":
        return any(matches(r, f) for r in v)
    if key == "not":
        return not matches(v, f)
    if key == "starts_with":
        return f.starts_with(v.encode("ascii"), skip=True)
    if key == "starts_with_hex":
        return f.starts_with(bytes.fromhex(v), skip=False)
    if key == "head_matches":
        return re.search(v, f.text, re.ASCII) is not None
    if key == "zip_has":
        return v["file"] in (f.names() or {})
    if key == "zip_json":
        doc = f.zip_json(v["file"])
        return doc is not None and doc.get(v["field"]) == v["equals"]
    return False


def detect(path: Path | str, types: list[dict], name: str | None = None) -> tuple[str, str | None]:
    """(type id, note) of a file – section 5.3. ``types``: the built-in list followed by the tools' own types.
    ``name``: the name to take the extension from, when it is not the path's. The note says when the content
    and the extension do not agree. Raises OSError when the file cannot be read right now (another program holds
    it): that is never a type – look again later (section 2)."""
    f = Sniff(path)
    ext = extension(name if name is not None else f.path.name)
    for t in types:                                             # 1. what the content says
        if t.get("by_content") and matches(t["detect"], f):
            note = None if ext in t["extensions"] else (
                f"its content is {t['name']} ({t['id']}) but its name ends in {ext or 'no extension'}")
            return t["id"], note
    failed = None
    for t in types:                                             # 2. what the extension says
        if ext in t["extensions"]:
            if "detect" not in t or matches(t["detect"], f):
                return t["id"], None
            failed = failed or t
    note = f"its name ends in {ext} but its content is not {failed['name']}" if failed else None
    return "ext:" + ext[1:], note                               # 3. nobody knows it
