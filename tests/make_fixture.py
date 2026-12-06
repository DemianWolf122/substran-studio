#!/usr/bin/env python3
"""Build a tiny hand-made Matroska file for parser tests (no ffmpeg needed).

Track 1: fake video (skipped). Track 2: S_TEXT/UTF8, zlib-compressed, SimpleBlocks.
Track 3: S_TEXT/ASS in BlockGroups with durations. Track 4: S_HDMV/PGS (image).
The last cluster has an unknown size, as live-muxed files do.
"""
import sys
import zlib


def vint(n):
    for length in range(1, 9):
        if n < (1 << (7 * length)) - 1:
            return ((1 << (7 * length)) | n).to_bytes(length, "big")
    raise ValueError(n)


def el(eid, payload):
    return eid.to_bytes((eid.bit_length() + 7) // 8, "big") + vint(len(payload)) + payload


def uint(eid, n):
    return el(eid, n.to_bytes(max(1, (n.bit_length() + 7) // 8), "big"))


def block(track, rel, data):
    return vint(track) + rel.to_bytes(2, "big", signed=True) + b"\x00" + data


ASS_HEADER = (b"[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\n\n"
              b"[V4+ Styles]\nFormat: Name, Fontname, Fontsize\nStyle: Main,Arial,48\n\n"
              b"[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
              b"MarginV, Effect, Text\n")

SRT_LINES = ["Hello there.", "<i>How are you</i> today?", "Line one\nLine two", "Bye!"]
ASS_LINES = ["0,0,Main,Aki,0,0,0,,Good morning, {\\i1}senpai{\\i0}!",
             "1,0,Main,,0,0,0,,{\\an8}Tokyo Station",
             "2,0,Main,,0,0,0,,First line\\NSecond line",
             "3,1,Main,,0,0,0,,{\\p1}m 0 0 l 10 0 10 10{\\p0}"]


def build():
    def track(num, ttype, codec, lang, extra=b""):
        return el(0xAE, uint(0xD7, num) + uint(0x83, ttype) + el(0x86, codec)
                  + el(0x22B59C, lang) + extra)
    comp = el(0x6D80, el(0x6240, el(0x5034, uint(0x4254, 0))))
    tracks = el(0x1654AE6B,
                track(1, 1, b"V_FAKE", b"und")
                + track(2, 17, b"S_TEXT/UTF8", b"eng", el(0x536E, b"English") + comp)
                + track(3, 17, b"S_TEXT/ASS", b"jpn",
                        el(0x536E, "日本語".encode()) + el(0x63A2, ASS_HEADER)
                        + uint(0x88, 0))
                + track(4, 17, b"S_HDMV/PGS", b"spa"))
    info = el(0x1549A966, uint(0x2AD7B1, 1000000))
    video = b"\x00" * 5000
    c1 = uint(0xE7, 1000)
    c1 += el(0xA3, block(1, 0, video))
    c1 += el(0xA3, block(2, 0, zlib.compress(SRT_LINES[0].encode())))
    c1 += el(0xA0, el(0xA1, block(3, 100, ASS_LINES[0].encode())) + uint(0x9B, 1500))
    c1 += el(0xA3, block(1, 40, video))
    c1 += el(0xA3, block(2, 2000, zlib.compress(SRT_LINES[1].encode())))
    c1 += el(0xA0, el(0xA1, block(3, 2500, ASS_LINES[1].encode())) + uint(0x9B, 3000))
    c2 = uint(0xE7, 10000)
    c2 += el(0xA3, block(2, 0, zlib.compress(SRT_LINES[2].encode())))
    c2 += el(0xA3, block(1, 0, video))
    c2 += el(0xA0, el(0xA1, block(3, 500, ASS_LINES[2].encode())) + uint(0x9B, 2000))
    c2 += el(0xA0, el(0xA1, block(3, 600, ASS_LINES[3].encode())) + uint(0x9B, 2000))
    c2 += el(0xA3, block(2, 9000, zlib.compress(SRT_LINES[3].encode())))
    cluster1 = el(0x1F43B675, c1)
    cluster2 = b"\x1f\x43\xb6\x75" + b"\x01\xff\xff\xff\xff\xff\xff\xff" + c2
    segment = info + el(0xEC, b"\x00" * 30) + tracks + cluster1 + cluster2
    ebml = el(0x1A45DFA3, el(0x4282, b"matroska"))
    return ebml + b"\x18\x53\x80\x67" + b"\x01\xff\xff\xff\xff\xff\xff\xff" + segment


if __name__ == "__main__":
    with open(sys.argv[1], "wb") as fh:
        fh.write(build())
