// Tests for the in-browser Matroska parser embedded in Substran-Studio.html.
// Run: python3 tests/make_fixture.py /tmp/fixture.mkv && node tests/test_app_parser.mjs /tmp/fixture.mkv
import fs from "node:fs";
import path from "node:path";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const html = fs.readFileSync(path.join(root, "Substran-Studio.html"), "utf8");
const core = html.split("// <mkv-core>")[1].split("// </mkv-core>")[0];
const api = new Function(core + "\nreturn { mkvExtractAll, mkvPickTrack, assToCues, vttToCues };")();

const file = process.argv[2];
const blob = new Blob([fs.readFileSync(file)]);
const { tracks } = await api.mkvExtractAll(blob);

assert.deepEqual(tracks.map(t => t.codec), ["S_TEXT/UTF8", "S_TEXT/ASS", "S_HDMV/PGS"]);
assert.deepEqual(tracks.map(t => t.isText), [true, true, false]);

const srt = tracks[0];                       // zlib-compressed SimpleBlocks
assert.equal(srt.cues.length, 4);
assert.equal(srt.cues[0].text, "Hello there.");
assert.equal(srt.cues[0].start, 1);
assert.equal(srt.cues[1].text, "<i>How are you</i> today?");
assert.equal(srt.cues[2].text, "Line one\nLine two");
assert.equal(srt.cues[3].start, 19);         // lives in the unknown-size cluster

const ass = tracks[1];                       // BlockGroups with durations
assert.equal(ass.name, "日本語");
assert.equal(ass.isDefault, false);
assert.deepEqual(ass.cues.map(c => c.text),
  ["Good morning, senpai!", "Tokyo Station", "First line\nSecond line"]); // drawing dropped
assert.ok(Math.abs(ass.cues[0].start - 1.1) < 1e-9 && Math.abs(ass.cues[0].end - 2.6) < 1e-9);

assert.equal(api.mkvPickTrack(tracks, "en"), srt);
assert.equal(api.mkvPickTrack(tracks, "ja"), ass);

// A tiny read window forces constant window reloads: results must not change.
const tiny = await api.mkvExtractAll(blob, null, 64);
assert.deepEqual(tiny.tracks.map(t => t.cues), tracks.map(t => t.cues));

const assFile = `[Script Info]\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n` +
  `Dialogue: 0,0:00:05.00,0:00:07.50,Default,,0,0,0,,{\\an8}Hi, there\\Nfriend\n` +
  `Dialogue: 1,0:00:05.00,0:00:07.50,Default,,0,0,0,,{\\blur2}Hi, there\\Nfriend\n` +
  `Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,{\\p1}m 0 0 l 1 1{\\p0}\n`;
assert.deepEqual(api.assToCues(assFile), [{ start: 5, end: 7.5, text: "Hi, there\nfriend" }]);

const vtt = "WEBVTT\n\nNOTE x\n\n1\n00:01.000 --> 00:02.500 line:5%\n<v Ana>Hola <i>che</i>\n";
assert.deepEqual(api.vttToCues(vtt), [{ start: 1, end: 2.5, text: "Hola <i>che</i>" }]);

console.log("app parser: all assertions passed");
