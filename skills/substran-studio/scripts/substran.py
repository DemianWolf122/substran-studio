#!/usr/bin/env python3
"""Substran Studio engine: extract, prepare, check and rebuild subtitles.

Standard library only (Python 3.8+) and no network access for everything except
`transcribe`. Optional: ffmpeg/ffprobe on PATH widen container support (MP4, MOV,
TS...) and enable `mux`. `transcribe` (beta) needs the third-party faster-whisper
package, which downloads its speech model on first use.

Commands:
  probe     list subtitle tracks inside a video
  extract   pull a text subtitle track out of a video (.srt / .ass / .vtt)
  prepare   split a subtitle file into numbered translation chunks (a "job")
  check     quality-control the translated chunks of a job
  apply     rebuild the translated subtitle file from a job
  convert   convert between srt / ass / vtt, optionally shifting timing
  show      per-show series bible (lore) plus glossary
  glossary  per-show term glossary that persists between episodes
  transcribe  BETA: speech to subtitles when a video has no subtitle track
  ocr       BETA: read subtitles that are burned into the picture
  mux       add a subtitle file to a video as a new track (needs ffmpeg)
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zlib

VERSION = "3.3.0"

# ───────────────────────────── utilities ─────────────────────────────

def die(msg, code=2):
    print("error: " + msg, file=sys.stderr)
    sys.exit(code)


def read_text(path):
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def write_text(path, text):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def slug(name):
    s = re.sub(r"[^\w]+", "-", name.strip().lower(), flags=re.UNICODE).strip("-")
    return s or "show"


# ───────────────────────────── cue model ─────────────────────────────

class Cue:
    __slots__ = ("start", "end", "text", "fields", "settings", "ident", "order")

    def __init__(self, start, end, text, fields=None, settings="", ident="", order=0):
        self.start = int(start)      # milliseconds
        self.end = int(end)
        self.text = text             # raw text in the document's own format
        self.fields = fields         # ASS: dict of the non-text Dialogue fields
        self.settings = settings     # VTT cue settings
        self.ident = ident           # VTT cue identifier
        self.order = order


class Doc:
    def __init__(self, fmt, cues, lines=None):
        self.fmt = fmt               # "srt" | "ass" | "vtt"
        self.cues = cues
        self.lines = lines           # ASS only: verbatim lines, Cue objects in place


# ───────────────────────────── SRT ─────────────────────────────

SRT_TIME = re.compile(
    r"(\d+):(\d+):(\d+)[,.](\d{1,3})\s*-->\s*(\d+):(\d+):(\d+)[,.](\d{1,3})")


def _ms(h, m, s, frac):
    return (int(h) * 3600 + int(m) * 60 + int(s)) * 1000 + int(frac.ljust(3, "0")[:3])


def parse_srt(text):
    cues = []
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    for block in re.split(r"\n[ \t]*\n", text.strip()):
        lines = block.split("\n")
        ti = next((i for i, l in enumerate(lines) if "-->" in l), -1)
        if ti < 0:
            continue
        m = SRT_TIME.search(lines[ti])
        if not m:
            continue
        body = "\n".join(lines[ti + 1:]).strip()
        if body:
            cues.append(Cue(_ms(*m.group(1, 2, 3, 4)), _ms(*m.group(5, 6, 7, 8)), body))
    return Doc("srt", cues)


def srt_ts(ms, sep=","):
    ms = max(0, int(ms))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, frac = divmod(rem, 1000)
    return "%02d:%02d:%02d%s%03d" % (h, m, s, sep, frac)


def dump_srt(cues):
    out = []
    for i, c in enumerate(cues, 1):
        out.append("%d\n%s --> %s\n%s\n" % (i, srt_ts(c.start), srt_ts(c.end), c.text))
    return "\n".join(out)


# ───────────────────────────── WebVTT ─────────────────────────────

VTT_TIME = re.compile(
    r"(?:(\d+):)?(\d+):(\d+)\.(\d{1,3})\s*-->\s*(?:(\d+):)?(\d+):(\d+)\.(\d{1,3})(.*)")


def parse_vtt(text):
    cues = []
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    for block in re.split(r"\n[ \t]*\n", text.strip()):
        lines = block.split("\n")
        head = lines[0].strip()
        if head.startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue
        ti = next((i for i, l in enumerate(lines) if "-->" in l), -1)
        if ti < 0:
            continue
        m = VTT_TIME.search(lines[ti])
        if not m:
            continue
        body = "\n".join(lines[ti + 1:]).strip()
        if not body:
            continue
        start = _ms(m.group(1) or 0, m.group(2), m.group(3), m.group(4))
        end = _ms(m.group(5) or 0, m.group(6), m.group(7), m.group(8))
        ident = lines[0].strip() if ti > 0 else ""
        cues.append(Cue(start, end, body, settings=m.group(9).strip(), ident=ident))
    return Doc("vtt", cues)


def dump_vtt(cues):
    out = ["WEBVTT\n"]
    for c in cues:
        head = (c.ident + "\n") if c.ident else ""
        timing = "%s --> %s" % (srt_ts(c.start, "."), srt_ts(c.end, "."))
        if c.settings:
            timing += " " + c.settings
        out.append("%s%s\n%s\n" % (head, timing, c.text))
    return "\n".join(out)


# ───────────────────────────── ASS / SSA ─────────────────────────────

ASS_DEFAULT_FORMAT = ["Layer", "Start", "End", "Style", "Name", "MarginL",
                      "MarginR", "MarginV", "Effect", "Text"]

ASS_DEFAULT_HEADER = """[Script Info]
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
PlayResX: 1920
PlayResY: 1080

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,60,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,3,1,2,60,60,50,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def ass_time_to_ms(t):
    m = re.match(r"\s*(\d+):(\d+):(\d+)[.:](\d+)", t)
    if not m:
        return 0
    frac = m.group(4)
    return (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))) * 1000 \
        + int(frac.ljust(3, "0")[:3])


def ass_ts(ms):
    cs = max(0, int(round(ms / 10.0)))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return "%d:%02d:%02d.%02d" % (h, m, s, c)


def parse_ass(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    lines, cues = [], []
    section, fmt = "", list(ASS_DEFAULT_FORMAT)
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped.lower()
            lines.append(line)
            continue
        if section == "[events]" and stripped.lower().startswith("format:"):
            fmt = [f.strip() for f in stripped.split(":", 1)[1].split(",")]
            lines.append(line)
            continue
        if section == "[events]" and stripped.startswith("Dialogue:"):
            parts = stripped.split(":", 1)[1].lstrip().split(",", len(fmt) - 1)
            if len(parts) == len(fmt):
                fields = dict(zip(fmt, parts))
                raw = fields.pop(fmt[-1])
                cue = Cue(ass_time_to_ms(fields.get("Start", "")),
                          ass_time_to_ms(fields.get("End", "")), raw,
                          fields=fields, order=len(cues))
                cue.fields["_fmt"] = fmt
                cues.append(cue)
                lines.append(cue)
                continue
        lines.append(line)
    while lines and isinstance(lines[-1], str) and not lines[-1].strip():
        lines.pop()
    return Doc("ass", cues, lines)


def dump_ass(doc):
    out = []
    for item in doc.lines:
        if isinstance(item, Cue):
            fmt = item.fields["_fmt"]
            vals = []
            for name in fmt[:-1]:
                if name == "Start":
                    vals.append(ass_ts(item.start))
                elif name == "End":
                    vals.append(ass_ts(item.end))
                else:
                    vals.append(item.fields.get(name, ""))
            vals.append(item.text)
            out.append("Dialogue: " + ",".join(vals))
        else:
            out.append(item)
    return "\n".join(out) + "\n"


def cues_to_ass_doc(cues):
    """Build an ASS document from plain cues (text already ASS-escaped)."""
    lines = ASS_DEFAULT_HEADER.rstrip("\n").split("\n")
    new = []
    for c in cues:
        fields = {"Layer": "0", "Style": "Default", "Name": "", "MarginL": "0",
                  "MarginR": "0", "MarginV": "0", "Effect": "",
                  "_fmt": ASS_DEFAULT_FORMAT}
        cue = Cue(c.start, c.end, c.text, fields=fields)
        new.append(cue)
        lines.append(cue)
    return Doc("ass", new, lines)


# ───────────────────────────── load / save ─────────────────────────────

def detect_format(path, text):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".ass", ".ssa"):
        return "ass"
    if ext == ".vtt":
        return "vtt"
    if ext == ".srt":
        return "srt"
    head = text.lstrip("\ufeff \t\r\n")[:200]
    if head.startswith("WEBVTT"):
        return "vtt"
    if "[Script Info]" in text[:4000] or "[Events]" in text:
        return "ass"
    return "srt"


def load_doc(path):
    if not os.path.isfile(path):
        die("file not found: %s" % path)
    text = read_text(path)
    fmt = detect_format(path, text)
    doc = {"ass": parse_ass, "vtt": parse_vtt, "srt": parse_srt}[fmt](text)
    if not doc.cues:
        die("no subtitle cues found in %s" % path)
    return doc


# ───────────────────────────── tag protection ─────────────────────────────

TAG_RE = {
    "ass": re.compile(r"\{[^}]*\}"),
    "srt": re.compile(r"\{\\[^}]*\}|</?[A-Za-z][^>]*>"),
    "vtt": re.compile(r"</?[A-Za-z0-9][^>]*>"),
}
PLACEHOLDER = re.compile(r"<(\d+)>")
KARAOKE = re.compile(r"\\[kK][fo]?\d")
DRAWING = re.compile(r"\\p[1-9]")


def protect(raw, fmt):
    """Split raw cue text into translatable plain text + protected markup.

    Returns dict(plain, prefix, suffix, tags, skip). Inner markup becomes
    numbered placeholders <1>, <2>... that the translator must keep.
    """
    text = raw
    if fmt == "ass":
        text = text.replace("\\N", "\n").replace("\\n", " ").replace("\\h", " ")
    skip = ""
    if fmt == "ass" and DRAWING.search(raw):
        skip = "drawing"
    elif fmt == "ass" and KARAOKE.search(raw):
        skip = "karaoke"
    parts, pos = [], 0
    for m in TAG_RE[fmt].finditer(text):
        if m.start() > pos:
            parts.append(("t", text[pos:m.start()]))
        parts.append(("g", m.group(0)))
        pos = m.end()
    if pos < len(text):
        parts.append(("t", text[pos:]))
    prefix = ""
    while parts and (parts[0][0] == "g" or not parts[0][1].strip()):
        prefix += parts.pop(0)[1]
    suffix = ""
    while parts and (parts[-1][0] == "g" or not parts[-1][1].strip()):
        suffix = parts.pop()[1] + suffix
    tags, plain = [], ""
    for kind, val in parts:
        if kind == "g":
            tags.append(val)
            plain += "<%d>" % len(tags)
        else:
            plain += val
    plain = "\n".join(l.strip() for l in plain.split("\n")).strip()
    if not plain and not skip:
        skip = "empty"
    return {"plain": plain, "prefix": prefix.strip("\n"), "suffix": suffix.strip("\n"),
            "tags": tags, "skip": skip}


def strip_placeholders(text):
    return PLACEHOLDER.sub("", text)


def restore(translated, info, fmt, force=False):
    """Rebuild raw cue text from a translation. Returns (text, problems)."""
    problems = []
    tags = info["tags"]
    seen = [int(n) for n in PLACEHOLDER.findall(translated)]
    expected = list(range(1, len(tags) + 1))
    if sorted(seen) != expected:
        problems.append("placeholders expected %s, got %s" % (expected, seen))
        if force:
            translated = strip_placeholders(translated)
            tags = []
    body = PLACEHOLDER.sub(
        lambda m: tags[int(m.group(1)) - 1] if 0 < int(m.group(1)) <= len(tags) else "",
        translated)
    body = body.strip()
    if fmt == "ass":
        body = body.replace("\n", "\\N")
    return info["prefix"] + body + info["suffix"], problems


def plain_for(fmt_from, raw):
    """Readable text of a cue with every tag removed (used for conversions)."""
    info = protect(raw, fmt_from)
    return strip_placeholders(info["plain"]), info


# ───────────────────────────── conversion ─────────────────────────────

def wrap_text(text, width):
    """Rebalance into at most two lines when a line exceeds width."""
    if width <= 0:
        return text
    lines = text.split("\n")
    if all(len(strip_tags_any(l)) <= width for l in lines):
        return text
    words = " ".join(lines).split()
    if len(words) < 2:
        return text
    total = len(" ".join(words))
    best, best_cost = None, None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        cost = abs(len(a) - len(b)) + (1000 if max(len(a), len(b)) > width else 0)
        if a.endswith((",", ".", ";", ":", "?", "!", "…")):
            cost -= 3
        if best_cost is None or cost < best_cost:
            best, best_cost = (a, b), cost
    if total <= width:
        return " ".join(words)
    return best[0] + "\n" + best[1]


def strip_tags_any(text):
    return re.sub(r"\{[^}]*\}|<[^>]+>", "", text)


def convert_doc(doc, target, wrap=0):
    """Return text of `doc` serialised as `target` format."""
    if target == doc.fmt:
        if doc.fmt == "ass":
            return dump_ass(doc)
        cues = doc.cues
        if wrap:
            for c in cues:
                c.text = wrap_text(c.text, wrap)
        return dump_srt(cues) if doc.fmt == "srt" else dump_vtt(cues)
    if {doc.fmt, target} == {"srt", "vtt"}:      # same inline tag syntax
        cues = []
        for c in doc.cues:
            top = "\\an8" in c.text
            body = re.sub(r"\{\\[^}]*\}", "", c.text) if target == "vtt" else c.text
            if top and target == "vtt" and "line:" not in c.settings:
                c.settings = (c.settings + " line:5%").strip()
            cues.append(Cue(c.start, c.end, wrap_text(body, wrap), settings=c.settings))
        return dump_srt(cues) if target == "srt" else dump_vtt(cues)
    out, seen = [], set()
    for c in sorted(doc.cues, key=lambda c: (c.start, c.order)):
        info = protect(c.text, doc.fmt)
        if not info["plain"] or info["skip"] == "drawing":
            continue
        raw = info["prefix"] + info["plain"]
        for n, tag in enumerate(info["tags"], 1):
            raw = raw.replace("<%d>" % n, tag, 1)
        raw += info["suffix"]
        top = bool(re.search(r"\\an[789]", raw))
        if doc.fmt == "ass":                     # ASS overrides → <i> tags
            def to_html(m):
                on = re.findall(r"\\i([01])(?![0-9a-z])", m.group(0))
                return {"1": "<i>", "0": "</i>"}[on[-1]] if on else ""
            body = re.sub(r"\{[^}]*\}", to_html, raw)
            body = re.sub(r"<i>(\s*)</i>", r"\1", body)
            if body.count("<i>") > body.count("</i>"):
                body += "</i>"
            body = wrap_text(body.strip(), wrap)
            if top and target == "srt":
                body = "{\\an8}" + body
        else:                                    # <i> tags → ASS overrides
            body = re.sub(r"\{\\[^}]*\}", "", raw)
            body = re.sub(r"<i>", r"{\\i1}", body, flags=re.I)
            body = re.sub(r"</i>", r"{\\i0}", body, flags=re.I)
            body = re.sub(r"</?[A-Za-z0-9][^>]*>", "", body).strip().replace("\n", "\\N")
            if top:
                body = "{\\an8}" + body
        key = (c.start, c.end, body)
        if not strip_tags_any(body).strip() or key in seen:
            continue                             # layered duplicates collapse
        seen.add(key)
        out.append(Cue(c.start, c.end, body,
                       settings=("line:5%" if top and target == "vtt" else "")))
    if target == "ass":
        return dump_ass(cues_to_ass_doc(out))
    return dump_srt(out) if target == "srt" else dump_vtt(out)


# ───────────────────────────── Matroska (native) ─────────────────────────────

ID_EBML, ID_SEGMENT = 0x1A45DFA3, 0x18538067
ID_INFO, ID_TRACKS, ID_CLUSTER = 0x1549A966, 0x1654AE6B, 0x1F43B675
ID_TS_SCALE, ID_TRACK_ENTRY = 0x2AD7B1, 0xAE
ID_TRACK_NUM, ID_TRACK_TYPE, ID_CODEC = 0xD7, 0x83, 0x86
ID_LANG, ID_LANG_BCP47, ID_NAME, ID_CODEC_PRIVATE = 0x22B59C, 0x22B59D, 0x536E, 0x63A2
ID_FLAG_DEFAULT, ID_FLAG_FORCED = 0x88, 0x55AA
ID_ENCODINGS, ID_ENCODING, ID_COMPRESSION = 0x6D80, 0x6240, 0x5034
ID_COMP_ALGO, ID_COMP_SETTINGS = 0x4254, 0x4255
ID_CLUSTER_TS, ID_SIMPLE_BLOCK, ID_BLOCK_GROUP = 0xE7, 0xA3, 0xA0
ID_BLOCK, ID_BLOCK_DURATION = 0xA1, 0x9B
LEVEL1 = {ID_INFO, ID_TRACKS, ID_CLUSTER, 0x114D9B74, 0x1C53BB6B, 0x1254C367,
          0x1941A469, 0x1043A770}
UNKNOWN = -1
TEXT_CODECS = {"S_TEXT/UTF8": "srt", "S_TEXT/ASCII": "srt", "S_TEXT/ASS": "ass",
               "S_TEXT/SSA": "ass", "S_ASS": "ass", "S_SSA": "ass",
               "S_TEXT/WEBVTT": "vtt", "D_WEBVTT/SUBTITLES": "vtt",
               "D_WEBVTT/CAPTIONS": "vtt"}


class MkvReader:
    def __init__(self, path):
        self.fh = open(path, "rb")
        self.size = os.path.getsize(path)

    def close(self):
        self.fh.close()

    def header(self, pos):
        """Read element header at pos → (id, data_size|UNKNOWN, data_offset) or None."""
        if pos >= self.size:
            return None
        self.fh.seek(pos)
        buf = self.fh.read(12)
        if len(buf) < 2 or buf[0] == 0:
            return None
        id_len = 1
        while id_len <= 4 and not buf[0] & (0x80 >> (id_len - 1)):
            id_len += 1
        if id_len > 4 or len(buf) < id_len + 1:
            return None
        eid = int.from_bytes(buf[:id_len], "big")
        first = buf[id_len]
        if first == 0:
            return None
        size_len = 1
        while not first & (0x80 >> (size_len - 1)):
            size_len += 1
        if len(buf) < id_len + size_len:
            return None
        raw = buf[id_len:id_len + size_len]
        value = int.from_bytes(raw, "big") & ((1 << (7 * size_len)) - 1)
        if value == (1 << (7 * size_len)) - 1:
            value = UNKNOWN
        return eid, value, pos + id_len + size_len

    def read(self, pos, n):
        self.fh.seek(pos)
        return self.fh.read(n)

    def children(self, start, size, stop_ids=()):
        """Yield (id, size, data_offset) for children of a master element."""
        end = self.size if size == UNKNOWN else min(self.size, start + size)
        pos = start
        while pos < end:
            h = self.header(pos)
            if not h:
                return
            eid, esize, off = h
            if size == UNKNOWN and eid in stop_ids:
                return
            yield eid, esize, off
            if esize == UNKNOWN:
                return
            pos = off + esize


def _vint(buf, pos=0):
    first = buf[pos]
    length = 1
    while length <= 8 and not first & (0x80 >> (length - 1)):
        length += 1
    value = first & ((1 << (8 - length)) - 1)
    for i in range(1, length):
        value = (value << 8) | buf[pos + i]
    return value, length


def mkv_tracks(reader):
    """Return (segment_offset, segment_size, timestamp_scale, tracks)."""
    h = reader.header(0)
    if not h or h[0] != ID_EBML:
        raise ValueError("not a Matroska/WebM file")
    pos = h[2] + h[1]
    seg = reader.header(pos)
    if not seg or seg[0] != ID_SEGMENT:
        raise ValueError("Matroska Segment not found")
    seg_off, seg_size = seg[2], seg[1]
    scale, tracks, found = 1000000, [], False
    for eid, esize, off in reader.children(seg_off, seg_size):
        if eid == ID_INFO:
            for cid, csize, coff in reader.children(off, esize):
                if cid == ID_TS_SCALE:
                    scale = int.from_bytes(reader.read(coff, csize), "big")
        elif eid == ID_TRACKS:
            found = True
            for cid, csize, coff in reader.children(off, esize):
                if cid == ID_TRACK_ENTRY:
                    tracks.append(_track_entry(reader, coff, csize))
        elif eid == ID_CLUSTER and found:
            break
    return seg_off, seg_size, scale, tracks


def _track_entry(reader, off, size):
    t = {"number": 0, "type": 0, "codec": "", "language": "", "title": "",
         "default": True, "forced": False, "private": b"", "comp": None}
    for cid, csize, coff in reader.children(off, size):
        if cid == ID_TRACK_NUM:
            t["number"] = int.from_bytes(reader.read(coff, csize), "big")
        elif cid == ID_TRACK_TYPE:
            t["type"] = int.from_bytes(reader.read(coff, csize), "big")
        elif cid == ID_CODEC:
            t["codec"] = reader.read(coff, csize).rstrip(b"\0").decode("ascii", "replace")
        elif cid == ID_LANG and not t["language"]:
            t["language"] = reader.read(coff, csize).rstrip(b"\0").decode("ascii", "replace")
        elif cid == ID_LANG_BCP47:
            t["language"] = reader.read(coff, csize).rstrip(b"\0").decode("ascii", "replace")
        elif cid == ID_NAME:
            t["title"] = reader.read(coff, csize).rstrip(b"\0").decode("utf-8", "replace")
        elif cid == ID_FLAG_DEFAULT:
            t["default"] = bool(int.from_bytes(reader.read(coff, csize), "big"))
        elif cid == ID_FLAG_FORCED:
            t["forced"] = bool(int.from_bytes(reader.read(coff, csize), "big"))
        elif cid == ID_CODEC_PRIVATE:
            t["private"] = reader.read(coff, csize)
        elif cid == ID_ENCODINGS:
            for e_id, e_size, e_off in reader.children(coff, csize):
                if e_id != ID_ENCODING:
                    continue
                for c_id, c_size, c_off in reader.children(e_off, e_size):
                    if c_id != ID_COMPRESSION:
                        continue
                    algo, settings = 0, b""
                    for k_id, k_size, k_off in reader.children(c_off, c_size):
                        if k_id == ID_COMP_ALGO:
                            algo = int.from_bytes(reader.read(k_off, k_size), "big")
                        elif k_id == ID_COMP_SETTINGS:
                            settings = reader.read(k_off, k_size)
                    t["comp"] = (algo, settings)
    if not t["language"]:
        t["language"] = "eng"  # Matroska default when the element is absent
    return t


def _decode_payload(track, data):
    comp = track["comp"]
    if comp:
        algo, settings = comp
        if algo == 0:
            data = zlib.decompress(data)
        elif algo == 3:
            data = settings + data
        else:
            raise ValueError("unsupported track compression (algo %d)" % algo)
    return data.decode("utf-8", "replace")


def mkv_blocks(reader, seg_off, seg_size, wanted):
    """Scan clusters and collect (track, start_tick, duration_tick|None, bytes)."""
    out = []

    def handle_block(data_off, data_size, duration):
        head = reader.read(data_off, min(data_size, 12))
        if len(head) < 4:
            return
        number, vlen = _vint(head)
        if number not in wanted:
            return
        rel = int.from_bytes(head[vlen:vlen + 2], "big", signed=True)
        payload = reader.read(data_off + vlen + 3, data_size - vlen - 3)
        out.append((number, cluster_ts + rel, duration, payload))

    for eid, esize, off in _iter_level1(reader, seg_off, seg_size):
        if eid != ID_CLUSTER:
            continue
        cluster_ts = 0
        for cid, csize, coff in reader.children(off, esize, stop_ids=LEVEL1):
            if cid == ID_CLUSTER_TS:
                cluster_ts = int.from_bytes(reader.read(coff, csize), "big")
            elif cid == ID_SIMPLE_BLOCK:
                handle_block(coff, csize, None)
            elif cid == ID_BLOCK_GROUP:
                block, duration = None, None
                for gid, gsize, goff in reader.children(coff, csize):
                    if gid == ID_BLOCK:
                        block = (goff, gsize)
                    elif gid == ID_BLOCK_DURATION:
                        duration = int.from_bytes(reader.read(goff, gsize), "big")
                if block:
                    handle_block(block[0], block[1], duration)
    return out


def _iter_level1(reader, seg_off, seg_size):
    """Iterate level-1 elements, coping with unknown-size clusters."""
    end = reader.size if seg_size == UNKNOWN else min(reader.size, seg_off + seg_size)
    pos = seg_off
    while pos < end:
        h = reader.header(pos)
        if not h:
            return
        eid, esize, off = h
        yield eid, esize, off
        if esize != UNKNOWN:
            pos = off + esize
            continue
        pos = off
        while pos < end:  # walk children until the next level-1 element
            c = reader.header(pos)
            if not c or c[0] in LEVEL1:
                break
            if c[1] == UNKNOWN:
                return
            pos = c[2] + c[1]
        if pos >= end or not reader.header(pos):
            return


def native_probe(path):
    reader = MkvReader(path)
    try:
        _, _, _, tracks = mkv_tracks(reader)
    finally:
        reader.close()
    subs = [t for t in tracks if t["type"] == 17]
    return [{"index": i, "codec": t["codec"], "format": TEXT_CODECS.get(t["codec"]),
             "language": t["language"], "title": t["title"], "default": t["default"],
             "forced": t["forced"], "text": t["codec"] in TEXT_CODECS}
            for i, t in enumerate(subs)]


def native_extract(path, index):
    """Return (format, text) for subtitle track `index` (0-based among subtitles)."""
    reader = MkvReader(path)
    try:
        seg_off, seg_size, scale, tracks = mkv_tracks(reader)
        subs = [t for t in tracks if t["type"] == 17]
        if index >= len(subs):
            raise ValueError("subtitle track %d not found" % index)
        track = subs[index]
        fmt = TEXT_CODECS.get(track["codec"])
        if not fmt:
            raise ValueError("track %d is %s: image-based subtitles cannot be "
                             "extracted as text" % (index, track["codec"]))
        blocks = mkv_blocks(reader, seg_off, seg_size, {track["number"]})
    finally:
        reader.close()
    if not blocks:
        raise ValueError("subtitle track %d has no data" % index)
    blocks.sort(key=lambda b: b[1])
    to_ms = lambda tick: int(round(tick * scale / 1000000.0))
    cues = []
    for i, (_, tick, dur, payload) in enumerate(blocks):
        start = to_ms(tick)
        if dur is not None:
            end = to_ms(tick + dur)
        elif i + 1 < len(blocks):
            end = max(start + 300, min(start + 5000, to_ms(blocks[i + 1][1]) - 40))
        else:
            end = start + 5000
        cues.append((start, end, _decode_payload(track, payload)))
    if fmt == "ass":
        header = track["private"].decode("utf-8", "replace").lstrip("\ufeff")
        header = header.replace("\r\n", "\n").rstrip("\n\0 ")
        if "[events]" not in header.lower():
            header += "\n\n[Events]\nFormat: " + ", ".join(ASS_DEFAULT_FORMAT)
        rows = []
        for start, end, text in cues:
            parts = text.rstrip("\r\n\0").split(",", 8)
            if len(parts) < 9:
                continue
            order = int(parts[0]) if parts[0].strip().isdigit() else 0
            rows.append((start, order, "Dialogue: %s,%s,%s,%s" % (
                parts[1], ass_ts(start), ass_ts(end), ",".join(parts[2:]))))
        rows.sort(key=lambda r: (r[0], r[1]))
        return "ass", header + "\n" + "\n".join(r[2] for r in rows) + "\n"
    out = []
    for start, end, text in cues:
        text = text.replace("\r\n", "\n").strip("\n\0 ")
        settings = ""
        if track["codec"].startswith("D_WEBVTT"):
            pieces = text.split("\n", 2)
            if len(pieces) == 3:
                settings, text = pieces[1], pieces[2]
        if text.strip():
            out.append(Cue(start, end, text, settings=settings))
    return fmt, (dump_srt(out) if fmt == "srt" else dump_vtt(out))


# ───────────────────────────── ffmpeg backend ─────────────────────────────

FF_TEXT = {"subrip": "srt", "srt": "srt", "ass": "ass", "ssa": "ass", "webvtt": "vtt",
           "mov_text": "srt", "text": "srt"}


def have(tool):
    return shutil.which(tool) is not None


def ff_probe(path):
    cmd = ["ffprobe", "-v", "error", "-select_streams", "s", "-show_entries",
           "stream=index,codec_name:stream_tags=language,title:"
           "stream_disposition=default,forced", "-of", "json", path]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise ValueError(res.stderr.strip() or "ffprobe failed")
    out = []
    for i, s in enumerate(json.loads(res.stdout or "{}").get("streams", [])):
        tags, disp = s.get("tags", {}), s.get("disposition", {})
        codec = s.get("codec_name", "")
        out.append({"index": i, "codec": codec, "format": FF_TEXT.get(codec),
                    "language": tags.get("language", ""), "title": tags.get("title", ""),
                    "default": bool(disp.get("default")), "forced": bool(disp.get("forced")),
                    "text": codec in FF_TEXT})
    return out


def ff_extract(path, index, fmt, out_path, src_fmt=None):
    codec = "copy" if (fmt == "ass" and src_fmt == "ass") else \
        {"srt": "srt", "ass": "ass", "vtt": "webvtt"}[fmt]
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", path, "-map", "0:s:%d" % index,
           "-c:s", codec, out_path]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise ValueError(res.stderr.strip() or "ffmpeg failed")


def is_matroska(path):
    try:
        with open(path, "rb") as fh:
            return fh.read(4) == b"\x1a\x45\xdf\xa3"
    except OSError:
        return False


def probe_any(path, backend):
    if not os.path.isfile(path):
        die("file not found: %s" % path)
    ffmpeg_ok = have("ffprobe") and have("ffmpeg")
    if backend == "ffmpeg":
        if not ffmpeg_ok:
            die("ffmpeg/ffprobe not found on PATH")
        return "ffmpeg", ff_probe(path)
    if is_matroska(path):
        # The built-in parser reads MKV/WebM timestamps exactly as stored and
        # needs nothing installed; ffmpeg is only the fallback for odd files.
        try:
            return "native", native_probe(path)
        except (ValueError, OSError, zlib.error) as exc:
            if backend == "native" or not ffmpeg_ok:
                die("could not parse the Matroska file: %s" % exc)
            return "ffmpeg", ff_probe(path)
    if backend == "native" or not ffmpeg_ok:
        die("only MKV/WebM can be read without ffmpeg; install ffmpeg to read %s files"
            % (os.path.splitext(path)[1] or "these"))
    return "ffmpeg", ff_probe(path)


LANG3 = {"eng": "en", "jpn": "ja", "spa": "es", "fre": "fr", "fra": "fr", "ger": "de",
         "deu": "de", "por": "pt", "ita": "it", "kor": "ko", "chi": "zh", "zho": "zh",
         "rus": "ru", "ara": "ar", "dut": "nl", "nld": "nl", "pol": "pl", "tur": "tr",
         "swe": "sv", "hin": "hi", "tha": "th", "vie": "vi", "ind": "id", "heb": "he",
         "ukr": "uk", "cat": "ca", "gre": "el", "ell": "el", "cze": "cs", "ces": "cs",
         "rum": "ro", "ron": "ro", "hun": "hu", "fin": "fi", "dan": "da", "nor": "no"}


def lang2(code):
    base = re.split(r"[-_]", (code or "").strip().lower())[0]
    return LANG3.get(base, base[:2])


def pick_track(tracks, index=None, lang=None):
    text = [t for t in tracks if t["text"]]
    if index is not None:
        match = [t for t in tracks if t["index"] == index]
        if not match:
            die("no subtitle track with index %d" % index)
        if not match[0]["text"]:
            die("track %d is %s (image-based); it cannot be extracted as text"
                % (index, match[0]["codec"]))
        return match[0]
    if not text:
        if tracks:
            die("the file only has image-based subtitle tracks (%s); text "
                "extraction is not possible" % ", ".join(t["codec"] for t in tracks))
        die("the file has no embedded subtitle tracks")
    pool = text
    if lang:
        pool = [t for t in text if lang2(t["language"]) == lang2(lang)]
        if not pool:
            die("no text subtitle track in language '%s'; available: %s" % (
                lang, ", ".join("%d:%s" % (t["index"], t["language"]) for t in text)))

    def score(t):
        title = t["title"].lower()
        partial = any(w in title for w in ("sign", "song", "forced", "karaoke"))
        return (t["forced"] or partial, not t["default"], t["index"])
    return sorted(pool, key=score)[0]


# ───────────────────────────── commands ─────────────────────────────

def cmd_probe(args):
    backend, tracks = probe_any(args.video, args.backend)
    print(json.dumps({"file": args.video, "backend": backend, "tracks": tracks},
                     ensure_ascii=False, indent=2))


def cmd_extract(args):
    backend, tracks = probe_any(args.video, args.backend)
    chosen = [t for t in tracks if t["text"]] if args.all else \
        [pick_track(tracks, args.track, args.lang)]
    if not chosen:
        die("no text subtitle tracks to extract")
    stem = os.path.splitext(args.video)[0]
    results = []
    for t in chosen:
        fmt = t["format"] if args.format == "keep" else args.format
        if args.output and not args.all:
            out = args.output
        else:
            out = "%s.%s%s.%s" % (stem, t["language"] or "und",
                                  (".%d" % t["index"]) if args.all else "", fmt)
        if backend == "ffmpeg":
            ff_extract(args.video, t["index"], fmt, out, t["format"])
        else:
            try:
                src_fmt, text = native_extract(args.video, t["index"])
            except zlib.error as exc:
                raise ValueError("corrupt compressed subtitle data: %s" % exc)
            if src_fmt != fmt:
                doc = {"ass": parse_ass, "vtt": parse_vtt, "srt": parse_srt}[src_fmt](text)
                text = convert_doc(doc, fmt)
            write_text(out, text)
        cues = len(load_doc(out).cues)
        results.append({"track": t["index"], "language": t["language"],
                        "title": t["title"], "format": fmt, "cues": cues, "output": out})
    print(json.dumps({"backend": backend, "extracted": results},
                     ensure_ascii=False, indent=2))


PLAIN_STYLES = {"default", "main", "dialogue", "dialog", "normal", "regular", "text",
                "subtitle", "subs"}


def reference_text(reference, start, end):
    """Text of the reference-track cues that overlap [start, end] in time."""
    out = []
    for r_start, r_end, text in reference:
        if r_start >= end:
            break
        overlap = min(end, r_end) - max(start, r_start)
        shorter = max(1, min(end - start, r_end - r_start))
        if overlap > 0 and overlap >= 0.4 * shorter and text not in out:
            out.append(text)
    return " / ".join(out)


def job_paths(job):
    return os.path.join(job, "job.json"), os.path.join(job, "chunks")


def cmd_prepare(args):
    doc = load_doc(args.subs)
    job = args.job or (os.path.splitext(args.subs)[0] + ".substran")
    meta_path, chunk_dir = job_paths(job)
    if os.path.isdir(chunk_dir):
        shutil.rmtree(chunk_dir)
    os.makedirs(chunk_dir)
    items, entries, seen, skipped = [], [], {}, {}
    reference = None
    if args.reference:
        ref_doc = load_doc(args.reference)
        reference = sorted(((c.start, c.end, strip_placeholders(
            protect(c.text, ref_doc.fmt)["plain"]).replace("\n", " "))
            for c in ref_doc.cues), key=lambda r: r[0])
        reference = [r for r in reference if r[2]]
    for i, cue in enumerate(doc.cues):
        info = protect(cue.text, doc.fmt)
        if info["skip"] == "karaoke" and args.translate_karaoke:
            info["plain"] = strip_placeholders(info["plain"]).strip()
            info["tags"], info["skip"] = [], ("" if info["plain"] else "empty")
        entry = {"cue": i, "skip": info["skip"], "prefix": info["prefix"],
                 "suffix": info["suffix"], "tags": info["tags"], "id": None}
        if info["skip"]:
            skipped[info["skip"]] = skipped.get(info["skip"], 0) + 1
        else:
            key = (cue.start, cue.end, info["plain"])
            if key in seen:            # layered duplicates (typeset signs)
                entry["id"] = seen[key]
            else:
                entry["id"] = len(items) + 1
                seen[key] = entry["id"]
                item = {"id": entry["id"], "t": info["plain"],
                        "start": cue.start, "end": cue.end}
                fields = cue.fields or {}
                who = (fields.get("Name") or fields.get("Actor") or "").strip()
                style = (fields.get("Style") or "").strip()
                if who:
                    item["who"] = who
                if style and style.lower().lstrip("*") not in PLAIN_STYLES:
                    item["style"] = style
                if reference:
                    ref = reference_text(reference, cue.start, cue.end)
                    if ref:
                        item["ref"] = ref
                items.append(item)
        entries.append(entry)
    if not items:
        die("nothing to translate in %s" % args.subs)
    size = max(1, args.chunk)
    chunks = [items[i:i + size] for i in range(0, len(items), size)]
    names = []
    for n, chunk in enumerate(chunks, 1):
        before = [it["t"] for it in (chunks[n - 2][-args.context:] if n > 1 else [])]
        after = [it["t"] for it in (chunks[n][:3] if n < len(chunks) else [])]
        name = "chunk-%03d" % n
        names.append(name)
        payload = {"chunk": n, "of": len(chunks),
                   "write_translation_to": name + ".tr.json",
                   "context_before": before, "context_after": after,
                   "items": [{k: it[k] for k in ("id", "t", "who", "style", "ref")
                              if k in it} for it in chunk]}
        write_text(os.path.join(chunk_dir, name + ".src.json"),
                   json.dumps(payload, ensure_ascii=False, indent=1))
    meta = {"version": VERSION, "source": os.path.abspath(args.subs), "format": doc.fmt,
            "cues": len(doc.cues), "items": items, "entries": entries, "chunks": names}
    write_text(meta_path, json.dumps(meta, ensure_ascii=False))
    print(json.dumps({
        "job": job, "format": doc.fmt, "cues": len(doc.cues),
        "to_translate": len(items), "duplicates_merged": len(doc.cues) - len(items)
        - sum(skipped.values()), "skipped": skipped,
        "characters": sum(len(it["t"]) for it in items),
        "chunks": [os.path.join(chunk_dir, n + ".src.json") for n in names]},
        ensure_ascii=False, indent=2))


def load_job(job):
    meta_path, chunk_dir = job_paths(job)
    if not os.path.isfile(meta_path):
        die("not a job folder (job.json missing): %s" % job)
    with open(meta_path, encoding="utf-8") as fh:
        meta = json.load(fh)
    translations, problems = {}, []
    for name in meta["chunks"]:
        path = os.path.join(chunk_dir, name + ".tr.json")
        if not os.path.isfile(path):
            problems.append("missing file %s.tr.json" % name)
            continue
        try:
            data = json.loads(read_text(path))
        except ValueError as exc:
            problems.append("%s.tr.json is not valid JSON: %s" % (name, exc))
            continue
        if isinstance(data, dict) and "items" in data:
            data = data["items"]
        pairs = []
        if isinstance(data, dict):
            pairs = list(data.items())
        elif isinstance(data, list):
            for row in data:
                if isinstance(row, dict) and "id" in row:
                    pairs.append((row["id"], row.get("t", "")))
                elif isinstance(row, (list, tuple)) and len(row) == 2:
                    pairs.append((row[0], row[1]))
        for key, value in pairs:
            try:
                translations[int(key)] = str(value)
            except (TypeError, ValueError):
                problems.append("%s.tr.json: bad id %r" % (name, key))
    return meta, translations, problems


def load_glossary_terms(args):
    if not getattr(args, "show", None):
        return {}
    data = glossary_load(glossary_path(args.show, args.glossary_dir))
    return data.get("langs", {}).get((args.lang or "").lower(), {})


def run_checks(meta, translations, file_problems, args):
    errors, warnings = list(file_problems), []
    terms = load_glossary_terms(args)
    tags_by_id = {}
    for e in meta["entries"]:
        if e["id"] is not None and e["id"] not in tags_by_id:
            tags_by_id[e["id"]] = len(e["tags"])
    untranslated = 0
    renderings = {}
    lang = (getattr(args, "lang", None) or "").lower()
    spanish = lang.startswith("es")
    cjk_target = lang[:2] in ("ja", "zh", "ko") or not lang
    for it in meta["items"]:
        i, src = it["id"], it["t"]
        if i not in translations:
            errors.append("id %d: missing translation" % i)
            continue
        tr = translations[i]
        clean = strip_placeholders(tr).strip()
        if not clean:
            errors.append("id %d: empty translation" % i)
            continue
        want = list(range(1, tags_by_id.get(i, 0) + 1))
        got = sorted(int(n) for n in PLACEHOLDER.findall(tr))
        if got != want:
            errors.append("id %d: placeholders must be %s, found %s"
                          % (i, ["<%d>" % n for n in want], ["<%d>" % n for n in got]))
        src_clean = strip_placeholders(src)
        if clean == src_clean.strip() and len(re.findall(r"[^\W\d_]{2,}", clean)) >= 3:
            untranslated += 1
            warnings.append("id %d: identical to source (untranslated?)" % i)
        # CJK scripts pack far more into each character than alphabets do
        dense = bool(CJK.search(src_clean)) and not CJK.search(clean)
        if len(clean) > max(30, (6.0 if dense else 2.6) * len(src_clean)):
            warnings.append("id %d: much longer than the source (%d vs %d chars)"
                            % (i, len(clean), len(src_clean)))
        dur = (it["end"] - it["start"]) / 1000.0
        chars = len(clean.replace("\n", ""))
        if dur > 0.2 and chars / dur > args.max_cps and chars > 12:
            warnings.append("id %d: %.0f chars/sec in %.1fs — shorten" % (i, chars / dur, dur))
        if meta["format"] != "ass":
            lines = clean.split("\n")
            if len(lines) > 2:
                warnings.append("id %d: %d lines (max 2)" % (i, len(lines)))
        if meta["format"] != "ass":
            longest = max(len(l) for l in clean.split("\n"))
            if longest > args.max_line:
                warnings.append("id %d: line of %d chars (max %d) — re-break or shorten"
                                % (i, longest, args.max_line))
        nums_src = set(re.findall(r"\d{2,}", src_clean))
        nums_tr = set(re.findall(r"\d{2,}", clean))
        if nums_src - nums_tr:
            warnings.append("id %d: number(s) %s from the source are missing"
                            % (i, ", ".join(sorted(nums_src - nums_tr))))
        for mark in ("♪", "♫"):
            if (mark in src_clean) != (mark in clean):
                warnings.append("id %d: music mark %s must match the source" % (i, mark))
        if len(re.findall(r"\[[^\]]+\]", src_clean)) != len(re.findall(r"\[[^\]]+\]", clean)):
            warnings.append("id %d: [bracketed] sound tags differ from the source" % i)
        dash = lambda t: sum(1 for l in t.split("\n") if re.match(r"\s*[-–—]\s*\S", l))
        if dash(src_clean) >= 2 and dash(clean) != dash(src_clean):
            warnings.append("id %d: two-speaker dashes lost (source has %d, translation %d)"
                            % (i, dash(src_clean), dash(clean)))
        if spanish:
            for close, opener in (("?", "¿"), ("!", "¡")):
                if clean.count(close) > clean.count(opener):
                    warnings.append("id %d: missing opening %s" % (i, opener))
                    break
        key = re.sub(r"\s+", " ", src_clean.lower()).strip()
        if len(key.split()) >= 2:
            first = renderings.setdefault(key, (i, re.sub(r"\s+", " ", clean)))
            if first[1] != re.sub(r"\s+", " ", clean):
                warnings.append("id %d: same source line as id %d but translated differently"
                                % (i, first[0]))
        if not cjk_target and CJK.search(clean):
            warnings.append("id %d: Japanese/Chinese/Korean characters left untranslated" % i)
        low_src, low_tr = src_clean.lower(), clean.lower()
        for term, target in terms.items():
            pattern = re.escape(term.lower())
            if not CJK.search(term):
                pattern = r"(?<!\w)%s(?!\w)" % pattern
            if re.search(pattern, low_src) and target.lower() not in low_tr:
                warnings.append("id %d: glossary term '%s' should be '%s'" % (i, term, target))
    extra = sorted(set(translations) - {it["id"] for it in meta["items"]})
    if extra:
        warnings.append("ignored unknown ids: %s" % extra[:10])
    return {"items": len(meta["items"]), "translated": len(
        [i for i in meta["items"] if i["id"] in translations]),
        "untranslated_suspects": untranslated, "errors": errors, "warnings": warnings}


def print_report(report, limit):
    shown = dict(report)
    for key in ("errors", "warnings"):
        if len(report[key]) > limit:
            shown[key] = report[key][:limit] + ["… %d more" % (len(report[key]) - limit)]
    shown["ok"] = not report["errors"]
    print(json.dumps(shown, ensure_ascii=False, indent=2))


def cmd_check(args):
    meta, translations, problems = load_job(args.job)
    report = run_checks(meta, translations, problems, args)
    print_report(report, args.limit)
    sys.exit(1 if report["errors"] else 0)


def cmd_apply(args):
    meta, translations, problems = load_job(args.job)
    report = run_checks(meta, translations, problems, args)
    if report["errors"] and not args.force:
        print_report(report, args.limit)
        die("translation has errors; fix the chunks listed above (or pass --force "
            "to keep the source text for broken cues)", 1)
    doc = load_doc(meta["source"])
    if len(doc.cues) != meta["cues"]:
        die("the source file changed since `prepare`; run prepare again")
    src_plain = {it["id"]: it["t"] for it in meta["items"]}
    for entry in meta["entries"]:
        cue = doc.cues[entry["cue"]]
        cue.start += args.offset
        cue.end += args.offset
        if entry["id"] is None or entry["id"] not in translations:
            continue
        tr = translations[entry["id"]]
        if not strip_placeholders(tr).strip():
            continue
        tr = "\n".join(re.sub(r"[ \t]{2,}", " ", l).strip() for l in tr.split("\n")).strip()
        if doc.fmt != "ass" and args.wrap and not entry["tags"]:
            tr = wrap_text(tr, args.wrap)
        text, _ = restore(tr, entry, doc.fmt, force=True)
        if args.bilingual:
            orig = strip_placeholders(src_plain[entry["id"]])
            if doc.fmt == "ass":
                text += "\\N{\\fscx75\\fscy75}" + orig.replace("\n", " ")
            else:
                text += "\n" + orig.replace("\n", " ")
        cue.text = text
    target = args.format if args.format != "keep" else doc.fmt
    out = args.output or re.sub(r"\.substran/?$", "", args.job.rstrip("/\\")) + \
        ".%s.%s" % (args.lang or "translated", target)
    write_text(out, convert_doc(doc, target, wrap=args.wrap if target != "ass" else 0))
    print(json.dumps({"output": out, "format": target, "cues": len(doc.cues),
                      "translated": report["translated"],
                      "warnings": len(report["warnings"]),
                      "errors_ignored": len(report["errors"])},
                     ensure_ascii=False, indent=2))


def cmd_convert(args):
    doc = load_doc(args.input)
    for c in doc.cues:
        c.start += args.offset
        c.end += args.offset
    target = os.path.splitext(args.output)[1].lower().lstrip(".")
    target = {"ssa": "ass"}.get(target, target)
    if target not in ("srt", "ass", "vtt"):
        die("output must end in .srt, .ass or .vtt")
    write_text(args.output, convert_doc(doc, target, wrap=args.wrap))
    print(json.dumps({"output": args.output, "format": target, "cues": len(doc.cues)}))


# ───────────────────────────── glossary ─────────────────────────────

def glossary_path(show, folder=None):
    folder = folder or os.environ.get("SUBSTRAN_HOME") or \
        os.path.join(os.path.expanduser("~"), ".substran", "glossaries")
    return os.path.join(folder, slug(show) + ".json")


def glossary_load(path):
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        except ValueError:
            pass
    return {"langs": {}}


LORE_TEMPLATE = """# {show}: series bible

Keep this short and factual. It is read before every episode.

## Premise and world
<!-- 3-6 lines: setting, what the story is about, tone. -->

## Characters
<!-- One line each. Gender and relationships decide grammar in many target
languages, so never leave them to guesswork. -->
| Name (source script) | Name in translation | Gender | Role | How they speak | How they address others |
|---|---|---|---|---|---|

## Translation policy
- Honorifics: <!-- kept (-san, senpai) or adapted -->
- Name order: <!-- family-given or given-family -->
- Formality: <!-- who uses formal / informal address with whom -->
- Attack names, spells, titles: <!-- translated or kept -->

## Story so far
<!-- 2-3 lines per episode, newest last. -->

## Open questions
<!-- Readings, genders or terms you could not confirm. -->
"""


def lore_path(show, folder=None):
    return glossary_path(show, folder)[:-len(".json")] + ".lore.md"


def cmd_show(args):
    gpath = glossary_path(args.show, args.glossary_dir)
    lpath = lore_path(args.show, args.glossary_dir)
    data = glossary_load(gpath)
    created = False
    if not os.path.isfile(lpath) and args.init:
        write_text(lpath, LORE_TEMPLATE.format(show=args.show))
        created = True
    lore = read_text(lpath) if os.path.isfile(lpath) else None
    langs = data.get("langs", {})
    print(json.dumps({
        "show": args.show, "lore_file": lpath, "lore_exists": lore is not None,
        "lore_created_from_template": created, "glossary_file": gpath,
        "terms": langs.get(args.lang.lower(), {}) if args.lang else langs,
        "lore": lore}, ensure_ascii=False, indent=2))


def cmd_glossary(args):
    path = glossary_path(args.show, args.glossary_dir)
    data = glossary_load(path)
    data["show"] = args.show
    lang = args.lang.lower()
    terms = data.setdefault("langs", {}).setdefault(lang, {})
    changed = False
    for pair in args.add or []:
        if "=" not in pair:
            die("glossary pairs look like 'Source term=Target term'")
        src, tgt = (p.strip() for p in pair.split("=", 1))
        if src and tgt:
            terms[src] = tgt
            changed = True
    for src in args.remove or []:
        changed = terms.pop(src, None) is not None or changed
    if changed:
        write_text(path, json.dumps(data, ensure_ascii=False, indent=2))
    print(json.dumps({"show": args.show, "lang": lang, "file": path, "terms": terms},
                     ensure_ascii=False, indent=2))


# ───────────────────────────── transcribe (beta) ─────────────────────────────

CJK = re.compile("[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")
SENTENCE_END = (".", "?", "!", "…", "。", "？", "！")
CLAUSE_END = (",", ";", ":", "、", "，")
CONNECTORS = set("and but or so because that which who when while if before after "
                 "with for from along until than y o pero porque que cuando si con "
                 "para como et ou mais que und oder aber e ma".split())


def words_to_cues(words, max_chars=84, max_dur=6.0, gap=0.6, min_dur=0.8):
    """Group (start_sec, end_sec, text) words into subtitle-sized cues.

    Breaks on sentence ends, pauses and recogniser segment boundaries (a word
    with empty text), never mid-word, and keeps each cue within two
    42-character lines and `max_dur` seconds.
    """
    cues, cur = [], []

    def flush(upto=None):
        part = cur if upto is None else cur[:upto]
        if not part:
            return
        text = re.sub(r"\s+", " ", "".join(w[2] for w in part)).strip()
        if text:
            cues.append([part[0][0], part[-1][1], text])
        del cur[:len(part)]

    def overflow():
        """Cue is full: cut at the last natural break in its second half."""
        total = len("".join(x[2] for x in cur))
        seen, best = 0, None
        for j, x in enumerate(cur[:-1]):
            seen += len(x[2])
            if seen < total * 0.45:
                continue
            if x[2].strip().endswith(CLAUSE_END):
                best = j + 1
            elif cur[j + 1][2].strip().lower() in CONNECTORS and best is None:
                best = j + 1
        if best is None:              # no punctuation at all: cut at the longest pause
            pauses = [(cur[j + 1][0] - cur[j][1], j + 1) for j in range(len(cur) - 1)]
            longest = max(pauses) if pauses else (0, None)
            if longest[0] >= 0.2:
                best = longest[1]
        flush(best)

    for w in words:
        start, end, text = w
        if text == "":                # recogniser segment boundary
            if len("".join(x[2] for x in cur).strip()) >= 4:
                flush()
            continue
        if not text.strip():
            continue
        if cur:
            length = len("".join(x[2] for x in cur)) + len(text)
            pause = start - cur[-1][1]
            if pause >= gap:
                flush()
            elif length > max_chars or end - cur[0][0] > max_dur:
                overflow()
        cur.append((start, end, text))
        length = len("".join(x[2] for x in cur))
        stripped = text.strip()
        if stripped.endswith(SENTENCE_END) and length >= 12:
            flush()
        elif stripped.endswith(CLAUSE_END) and length >= max_chars * 0.6:
            flush()
    flush()
    out = []
    for i, (start, end, text) in enumerate(cues):
        nxt = cues[i + 1][0] if i + 1 < len(cues) else None
        if end - start < min_dur:                 # readable minimum
            end = start + min_dur
        if nxt is not None and end > nxt - 0.04:
            end = max(start + 0.2, nxt - 0.04)
        out.append(Cue(int(round(start * 1000)), int(round(end * 1000)),
                       wrap_text(text, 42)))
    return out


def _decode_audio(path):
    """16 kHz mono float32 samples via ffmpeg, or the path itself without ffmpeg."""
    if not have("ffmpeg"):
        return path
    import numpy as np
    res = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-vn", "-ac", "1",
                          "-ar", "16000", "-f", "s16le", "-"], capture_output=True)
    if res.returncode != 0 or not res.stdout:
        raise ValueError("could not read an audio track from %s: %s" % (
            path, res.stderr.decode("utf-8", "replace").strip()[:200] or "no audio"))
    return np.frombuffer(res.stdout, np.int16).astype(np.float32) / 32768.0


def asr_prompt(args):
    """Names and terms that help the recogniser spell this show's vocabulary."""
    words = []
    if args.show:
        data = glossary_load(glossary_path(args.show, args.glossary_dir))
        for terms in data.get("langs", {}).values():
            words += [t for t in terms if t not in words]
    if args.prompt:
        words.append(args.prompt)
    if not words:
        return None
    # Written as a punctuated sentence: a bare word list makes Whisper drop
    # punctuation, and the cue builder needs sentence ends.
    if any(CJK.search(w) for w in words):
        return "、".join(words) + "。"
    return ", ".join(words) + "."


def _asr_faster_whisper(args):
    from faster_whisper import WhisperModel
    model = WhisperModel(args.model, device=args.device,
                         compute_type="int8" if args.device in ("cpu", "auto") else "float16")
    options = dict(language=args.language, task=args.task, word_timestamps=True,
                   vad_filter=True, beam_size=5, condition_on_previous_text=False)
    prompt = asr_prompt(args)
    audio = _decode_audio(args.media)
    if prompt:
        try:   # hotwords reach every 30 s window; initial_prompt only the first
            segments, info = model.transcribe(audio, hotwords=prompt, **options)
        except TypeError:
            segments, info = model.transcribe(audio, initial_prompt=prompt, **options)
    else:
        segments, info = model.transcribe(audio, **options)
    words = []
    for seg in segments:
        if seg.words:
            words += [(w.start, w.end, w.word) for w in seg.words]
        else:
            words.append((seg.start, seg.end, " " + seg.text.strip()))
        words.append((seg.end, seg.end, ""))        # segment boundary marker
    return words, info.language, float(info.language_probability)


def _asr_openai_whisper(args):
    import whisper
    model = whisper.load_model(args.model)
    res = model.transcribe(_decode_audio(args.media), language=args.language, task=args.task,
                           word_timestamps=True, condition_on_previous_text=False,
                           initial_prompt=asr_prompt(args))
    words = []
    for seg in res.get("segments", []):
        if seg.get("words"):
            words += [(w["start"], w["end"], w["word"]) for w in seg["words"]]
        else:
            words.append((seg["start"], seg["end"], " " + seg["text"].strip()))
        words.append((seg["end"], seg["end"], ""))  # segment boundary marker
    return words, res.get("language", ""), 0.0


def cmd_transcribe(args):
    if not os.path.isfile(args.media):
        die("file not found: %s" % args.media)
    backend = None
    for name, module, fn in (("faster-whisper", "faster_whisper", _asr_faster_whisper),
                             ("openai-whisper", "whisper", _asr_openai_whisper)):
        try:
            __import__(module)
            backend = (name, fn)
            break
        except ImportError:
            continue
    if not backend:
        die("transcription (beta) needs a speech-recognition package that is not "
            "installed. Ask the user before installing: `pip install faster-whisper` "
            "(the first run also downloads the '%s' model from Hugging Face)." % args.model)
    try:
        words, language, prob = backend[1](args)
    except Exception as exc:  # third-party failure: report it, never crash silently
        die("transcription failed (%s): %s" % (backend[0], exc))
    cues = words_to_cues(words)
    if not cues:
        die("no speech was recognised in %s" % args.media)
    out = args.output or "%s.%s.asr.srt" % (
        os.path.splitext(args.media)[0], "en" if args.task == "translate" else (language or "und"))
    write_text(out, dump_srt(cues))
    print(json.dumps({
        "beta": True, "output": out, "backend": backend[0], "model": args.model,
        "language": language, "language_probability": round(prob, 3),
        "task": args.task, "vocabulary_hint": asr_prompt(args), "cues": len(cues),
        "duration_sec": round(cues[-1].end / 1000.0, 1),
        "note": "Machine transcription: names, rare words, songs and overlapping "
                "speech are often wrong. Review before translating and tell the user."},
        ensure_ascii=False, indent=2))


# ───────────────────────────── on-screen subtitles (beta) ─────────────────────────────

TESS_LANG = {"en": "eng", "es": "spa", "pt": "por", "fr": "fra", "de": "deu", "it": "ita",
             "ja": "jpn", "ko": "kor", "zh": "chi_sim", "ru": "rus", "ar": "ara",
             "nl": "nld", "pl": "pol", "tr": "tur", "id": "ind", "vi": "vie",
             "th": "tha", "hi": "hin", "he": "heb"}


def _read_pgm(path):
    with open(path, "rb") as fh:
        data = fh.read()
    parts, pos = [], 0
    while len(parts) < 4:                      # P5, width, height, maxval
        while data[pos:pos + 1].isspace():
            pos += 1
        end = pos
        while not data[end:end + 1].isspace():
            end += 1
        parts.append(data[pos:end])
        pos = end
    return data[pos + 1:]


def ocr_segments(signatures, fps, min_ink=12, max_change=0.35):
    """Group consecutive frames that show the same text. Returns
    [(first_frame, last_frame, best_frame)], best = the frame with most ink."""
    segments, cur = [], None
    for i, sig in enumerate(signatures):
        ink = sum(sig)
        same = False
        if cur is not None and ink >= min_ink:
            diff = sum(1 for a, b in zip(sig, cur["sig"]) if a != b)
            union = sum(1 for a, b in zip(sig, cur["sig"]) if a or b)
            same = diff <= max_change * max(1, union)
        if same:
            cur["last"] = i
            if ink > cur["ink"]:
                cur["ink"], cur["best"] = ink, i
        else:
            if cur is not None:
                segments.append((cur["first"], cur["last"], cur["best"]))
            cur = {"first": i, "last": i, "best": i, "ink": ink, "sig": sig} \
                if ink >= min_ink else None
    if cur is not None:
        segments.append((cur["first"], cur["last"], cur["best"]))
    return segments


def clean_ocr_text(raw):
    """Keep the lines that look like language, drop recognition debris."""
    lines = []
    for line in raw.splitlines():
        line = re.sub(r"\s+", " ", line).strip(" |_~`^*<>{}[]\\/")
        if len(line) < 2:
            continue
        letters = sum(ch.isalpha() for ch in line)
        if letters < 2 or letters < 0.6 * len(line.replace(" ", "")):
            continue
        words = re.findall(r"[^\W\d_]+", line)
        if not CJK.search(line) and max(len(w) for w in words) < 3 and len(words) > 2:
            continue                             # "a A o E l" style debris
        lines.append(line)
    return "\n".join(lines[-2:])


def cmd_ocr(args):
    import difflib
    import tempfile
    if not have("ffmpeg") or not have("tesseract"):
        die("reading on-screen subtitles (beta) needs ffmpeg and tesseract on PATH. "
            "Ask the user before installing them.")
    if not os.path.isfile(args.video):
        die("file not found: %s" % args.video)
    lang = TESS_LANG.get(lang2(args.lang), args.lang)
    listed = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True)
    available = (listed.stdout + listed.stderr).split()
    if lang not in available:
        die("tesseract has no data for '%s'. Installed: %s" % (
            lang, ", ".join(a for a in available if a.isalpha() or "_" in a)[:300]))
    height = min(0.6, max(0.1, args.height))
    y = "0" if args.region == "top" else "ih*%.3f" % (1 - height)
    work = tempfile.mkdtemp(prefix="substran-ocr-")
    try:
        graph = (
            "[0:v]fps=%g,crop=iw:ih*%.3f:0:%s,scale=960:-2,format=gray,split[a][b];"
            "[a]lut=y='if(gt(val,%d),255,0)'[w];"
            "[b]lut=y='if(lt(val,70),255,0)',dilation,dilation,dilation,dilation[d];"
            "[w][d]blend=all_mode=multiply,negate,split[m][n];"
            "[n]scale=96:-2:flags=area[t]" % (args.fps, height, y, args.brightness))
        res = subprocess.run(
            ["ffmpeg", "-v", "error", "-nostdin", "-i", args.video, "-an",
             "-filter_complex", graph,
             "-map", "[m]", "-fps_mode", "passthrough", os.path.join(work, "m_%06d.png"),
             "-map", "[t]", "-fps_mode", "passthrough", os.path.join(work, "t_%06d.pgm")],
            capture_output=True, text=True)
        tiny = sorted(f for f in os.listdir(work) if f.endswith(".pgm"))
        if res.returncode != 0 or not tiny:
            die("could not read the video frames: %s" % (res.stderr.strip()[-300:] or "no frames"))
        signatures = [bytes(1 if b < 232 else 0 for b in _read_pgm(os.path.join(work, f)))
                      for f in tiny]
        cues = []
        for first, last, best in ocr_segments(signatures, args.fps):
            if last - first + 1 < 2:               # one frame: flash or noise
                continue
            image = os.path.join(work, "m_%06d.png" % (best + 1))
            out = subprocess.run(["tesseract", image, "-", "-l", lang, "--psm", "6"],
                                 capture_output=True, text=True).stdout
            text = clean_ocr_text(out)
            if not text:
                continue
            start, end = first / args.fps, (last + 1) / args.fps
            if cues:
                prev = cues[-1]
                alike = difflib.SequenceMatcher(None, prev.text.lower(), text.lower()).ratio()
                if start * 1000 - prev.end < 800 and alike >= 0.75:
                    prev.end = int(end * 1000)     # same line, re-read with jitter
                    if len(text) > len(prev.text):
                        prev.text = text
                    continue
            cues.append(Cue(int(start * 1000), int(end * 1000), text))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if not cues:
        die("no on-screen subtitles were found in the %s %d%% of the picture. Try "
            "--region top, a different --height, or a lower --brightness for "
            "coloured text." % (args.region, round(height * 100)))
    out_path = args.output or "%s.%s.ocr.srt" % (os.path.splitext(args.video)[0], lang)
    write_text(out_path, dump_srt(cues))
    print(json.dumps({
        "beta": True, "output": out_path, "language": lang, "cues": len(cues),
        "frames": len(signatures), "timing_precision_sec": round(1.0 / args.fps, 2),
        "note": "Read from the picture: expect missing accents and swapped letters "
                "(l/I/1, rn/m). Fix obvious misreadings before translating. Timing is "
                "approximate. Works for light text with a dark outline."},
        ensure_ascii=False, indent=2))


# ───────────────────────────── mux ─────────────────────────────

def cmd_mux(args):
    if not have("ffmpeg") or not have("ffprobe"):
        die("mux needs ffmpeg and ffprobe on PATH")
    for p in (args.video, args.subs):
        if not os.path.isfile(p):
            die("file not found: %s" % p)
    if os.path.abspath(args.output) == os.path.abspath(args.video):
        die("the output must be a new file; the original video is never overwritten")
    existing = ff_probe(args.video)
    n = len(existing)
    mp4 = os.path.splitext(args.output)[1].lower() in (".mp4", ".m4v", ".mov")
    cmd = ["ffmpeg", "-v", "error", "-y" if args.overwrite else "-n", "-i", args.video,
           "-i", args.subs, "-map", "0", "-map", "1:0", "-c", "copy"]
    if mp4:                                  # MP4 only stores timed text
        cmd += ["-c:s", "mov_text"]
    else:
        for t in existing:                   # MP4 timed text cannot be copied to MKV
            if t["codec"] == "mov_text":
                cmd += ["-c:s:%d" % t["index"], "srt"]
    cmd += ["-metadata:s:s:%d" % n, "language=%s" % args.lang]
    if args.title:
        cmd += ["-metadata:s:s:%d" % n, "title=%s" % args.title]
    if args.default:
        for i in range(n):
            cmd += ["-disposition:s:%d" % i, "0"]
        cmd += ["-disposition:s:%d" % n, "default"]
    cmd.append(args.output)
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        die(res.stderr.strip() or "ffmpeg failed")
    print(json.dumps({"output": args.output, "subtitle_track": n, "language": args.lang}))


# ───────────────────────────── CLI ─────────────────────────────

def build_parser():
    p = argparse.ArgumentParser(prog="substran", description=__doc__.split("\n\n")[0])
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="command", required=True)

    def qc(sp):
        sp.add_argument("--show", help="show name: enforce its glossary")
        sp.add_argument("--lang", help="target language code, e.g. es-ar")
        sp.add_argument("--glossary-dir", help="glossary folder (default ~/.substran/glossaries)")
        sp.add_argument("--max-cps", type=float, default=21, help="reading-speed warning threshold")
        sp.add_argument("--max-line", type=int, default=42, help="line-length warning threshold")
        sp.add_argument("--limit", type=int, default=40, help="max problems printed per kind")

    s = sub.add_parser("probe", help="list subtitle tracks in a video")
    s.add_argument("video")
    s.add_argument("--backend", choices=["auto", "ffmpeg", "native"], default="auto")
    s.set_defaults(fn=cmd_probe)

    s = sub.add_parser("extract", help="extract a text subtitle track")
    s.add_argument("video")
    s.add_argument("--track", type=int, help="subtitle track index from `probe`")
    s.add_argument("--lang", help="pick the best track in this language (e.g. eng, ja)")
    s.add_argument("--all", action="store_true", help="extract every text track")
    s.add_argument("--format", choices=["keep", "srt", "ass", "vtt"], default="keep")
    s.add_argument("-o", "--output")
    s.add_argument("--backend", choices=["auto", "ffmpeg", "native"], default="auto")
    s.set_defaults(fn=cmd_extract)

    s = sub.add_parser("prepare", help="create translation chunks from a subtitle file")
    s.add_argument("subs")
    s.add_argument("--job", help="job folder (default <subs>.substran)")
    s.add_argument("--chunk", type=int, default=250, help="cues per chunk")
    s.add_argument("--context", type=int, default=8, help="previous lines shown as context")
    s.add_argument("--reference", metavar="SUBS",
                   help="second subtitle file of the same video (e.g. the Japanese "
                        "track); its overlapping lines are attached as 'ref'")
    s.add_argument("--translate-karaoke", action="store_true",
                   help="also translate karaoke-timed lines (timing effects are dropped)")
    s.set_defaults(fn=cmd_prepare)

    s = sub.add_parser("check", help="validate translated chunks")
    s.add_argument("job")
    qc(s)
    s.set_defaults(fn=cmd_check)

    s = sub.add_parser("apply", help="build the translated subtitle file")
    s.add_argument("job")
    s.add_argument("-o", "--output")
    s.add_argument("--format", choices=["keep", "srt", "ass", "vtt"], default="keep")
    s.add_argument("--bilingual", action="store_true", help="keep the original under each line")
    s.add_argument("--wrap", type=int, default=0, help="rebalance lines longer than N chars")
    s.add_argument("--offset", type=int, default=0, help="shift all timing by N milliseconds")
    s.add_argument("--force", action="store_true", help="write even with errors")
    qc(s)
    s.set_defaults(fn=cmd_apply)

    s = sub.add_parser("convert", help="convert srt/ass/vtt, optional time shift")
    s.add_argument("input")
    s.add_argument("output")
    s.add_argument("--offset", type=int, default=0)
    s.add_argument("--wrap", type=int, default=0)
    s.set_defaults(fn=cmd_convert)

    s = sub.add_parser("show", help="print a show's series bible (lore) and glossary")
    s.add_argument("show")
    s.add_argument("--lang", help="only this target language's terms")
    s.add_argument("--init", action="store_true", help="create the lore file from a template")
    s.add_argument("--glossary-dir")
    s.set_defaults(fn=cmd_show)

    s = sub.add_parser("glossary", help="show or edit a per-show glossary")
    s.add_argument("show")
    s.add_argument("--lang", required=True)
    s.add_argument("--add", nargs="+", metavar="SRC=TGT")
    s.add_argument("--remove", nargs="+", metavar="SRC")
    s.add_argument("--glossary-dir")
    s.set_defaults(fn=cmd_glossary)

    s = sub.add_parser("transcribe", help="BETA: speech to subtitles (needs faster-whisper)")
    s.add_argument("media", help="video or audio file")
    s.add_argument("-o", "--output")
    s.add_argument("--model", default="large-v3-turbo",
                   help="large-v3-turbo (default), large-v3, medium, small, base, tiny; "
                        "smaller models are faster and noticeably less accurate")
    s.add_argument("--language", help="spoken language code (auto-detected if omitted)")
    s.add_argument("--task", choices=["transcribe", "translate"], default="transcribe",
                   help="'translate' makes Whisper output English directly")
    s.add_argument("--device", default="cpu", help="cpu, cuda or auto")
    s.add_argument("--show", help="show name: its glossary terms guide name recognition")
    s.add_argument("--prompt", help="extra names or terms expected in the audio")
    s.add_argument("--glossary-dir")
    s.set_defaults(fn=cmd_transcribe)

    s = sub.add_parser("ocr", help="BETA: read subtitles burned into the picture "
                                   "(needs ffmpeg and tesseract)")
    s.add_argument("video")
    s.add_argument("--lang", required=True, help="language of the on-screen text, e.g. es, en")
    s.add_argument("-o", "--output")
    s.add_argument("--region", choices=["bottom", "top"], default="bottom")
    s.add_argument("--height", type=float, default=0.27,
                   help="fraction of the picture to scan (default 0.27)")
    s.add_argument("--fps", type=float, default=4, help="frames examined per second")
    s.add_argument("--brightness", type=int, default=215,
                   help="minimum brightness of subtitle text, 0-255 (default 215)")
    s.set_defaults(fn=cmd_ocr)

    s = sub.add_parser("mux", help="add subtitles to a video as a new track (ffmpeg)")
    s.add_argument("video")
    s.add_argument("subs")
    s.add_argument("-o", "--output", required=True)
    s.add_argument("--lang", default="und", help="ISO 639-2 code, e.g. spa")
    s.add_argument("--title")
    s.add_argument("--default", action="store_true", help="make it the default track")
    s.add_argument("--overwrite", action="store_true")
    s.set_defaults(fn=cmd_mux)
    return p


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    try:
        args.fn(args)
    except ValueError as exc:
        die(str(exc))


if __name__ == "__main__":
    main()
