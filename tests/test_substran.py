#!/usr/bin/env python3
"""End-to-end tests for the Substran engine. Run: python3 tests/test_substran.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(ROOT, "skills", "substran-studio", "scripts", "substran.py")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_fixture  # noqa: E402

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def run(*args, ok=True):
    res = subprocess.run([sys.executable, CLI] + list(args), capture_output=True, text=True)
    if ok and res.returncode != 0:
        raise AssertionError("substran %s failed:\n%s%s" % (args, res.stdout, res.stderr))
    return res


def out_json(*args):
    return json.loads(run(*args).stdout)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="substran-test-")
        self.mkv = os.path.join(self.tmp, "show.mkv")
        with open(self.mkv, "wb") as fh:
            fh.write(make_fixture.build())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def path(self, name):
        return os.path.join(self.tmp, name)

    def translate(self, job, fn):
        chunk_dir = os.path.join(job, "chunks")
        for name in sorted(os.listdir(chunk_dir)):
            if not name.endswith(".src.json"):
                continue
            with open(os.path.join(chunk_dir, name), encoding="utf-8") as fh:
                data = json.load(fh)
            result = {str(it["id"]): fn(it["t"]) for it in data["items"]}
            with open(os.path.join(chunk_dir, data["write_translation_to"]), "w",
                      encoding="utf-8") as fh:
                json.dump(result, fh, ensure_ascii=False)


class NativeMatroska(Base):
    def test_probe_lists_tracks(self):
        tracks = out_json("probe", self.mkv, "--backend", "native")["tracks"]
        self.assertEqual([t["codec"] for t in tracks],
                         ["S_TEXT/UTF8", "S_TEXT/ASS", "S_HDMV/PGS"])
        self.assertEqual([t["text"] for t in tracks], [True, True, False])
        self.assertEqual(tracks[1]["title"], "日本語")
        self.assertFalse(tracks[1]["default"])

    def test_extract_compressed_srt_and_unknown_size_cluster(self):
        out = self.path("a.srt")
        info = out_json("extract", self.mkv, "--track", "0", "--backend", "native", "-o", out)
        self.assertEqual(info["extracted"][0]["cues"], 4)
        text = open(out, encoding="utf-8").read()
        self.assertIn("00:00:01,000 --> ", text)
        self.assertIn("<i>How are you</i> today?", text)
        self.assertIn("Line one\nLine two", text)
        self.assertIn("00:00:19,000 --> ", text)   # block in the unknown-size cluster

    def test_extract_ass_keeps_styles_and_tags(self):
        out = self.path("a.ass")
        run("extract", self.mkv, "--track", "1", "--backend", "native", "-o", out)
        text = open(out, encoding="utf-8").read()
        self.assertIn("Style: Main,Arial,48", text)
        self.assertIn("Dialogue: 0,0:00:01.10,0:00:02.60,Main,Aki,0,0,0,,"
                      "Good morning, {\\i1}senpai{\\i0}!", text)

    def test_language_pick_and_image_track_error(self):
        info = out_json("extract", self.mkv, "--lang", "ja", "--backend", "native",
                        "-o", self.path("j.ass"))
        self.assertEqual(info["extracted"][0]["track"], 1)
        res = run("extract", self.mkv, "--track", "2", "--backend", "native", ok=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("image-based", res.stderr)

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
    def test_native_matches_ffmpeg(self):
        a, b = self.path("n.srt"), self.path("f.srt")
        run("extract", self.mkv, "--track", "0", "--backend", "native", "-o", a)
        run("extract", self.mkv, "--track", "0", "--backend", "ffmpeg", "-o", b)
        texts = []
        for p in (a, b):
            blocks = open(p, encoding="utf-8").read().strip().split("\n\n")
            texts.append([blk.split("\n", 2)[2] for blk in blocks])
        self.assertEqual(texts[0], texts[1])


class TranslationJob(Base):
    def test_ass_round_trip_preserves_markup(self):
        ass = self.path("ep.ass")
        run("extract", self.mkv, "--track", "1", "--backend", "native", "-o", ass)
        info = out_json("prepare", ass)
        self.assertEqual(info["to_translate"], 3)
        self.assertEqual(info["skipped"], {"drawing": 1})
        with open(info["chunks"][0], encoding="utf-8") as fh:
            items = json.load(fh)["items"]
        self.assertEqual(items[0], {"id": 1, "t": "Good morning, <1>senpai<2>!", "who": "Aki"})
        self.assertEqual(items[1], {"id": 2, "t": "Tokyo Station"})
        self.assertEqual(items[2], {"id": 3, "t": "First line\nSecond line"})
        table = {"Good morning, <1>senpai<2>!": "¡Buen día, <1>senpai<2>!",
                 "Tokyo Station": "Estación de Tokio",
                 "First line\nSecond line": "Primera línea\nSegunda línea"}
        self.translate(info["job"], table.get)
        self.assertEqual(run("check", info["job"]).returncode, 0)
        out = self.path("ep.es.ass")
        run("apply", info["job"], "-o", out)
        text = open(out, encoding="utf-8").read()
        self.assertIn(",Main,Aki,0,0,0,,¡Buen día, {\\i1}senpai{\\i0}!", text)
        self.assertIn(",,{\\an8}Estación de Tokio", text)
        self.assertIn(",,Primera línea\\NSegunda línea", text)
        self.assertIn("{\\p1}m 0 0 l 10 0 10 10{\\p0}", text)   # drawing untouched
        self.assertIn("Style: Main,Arial,48", text)
        self.assertIn("0:00:01.10,0:00:02.60", text)

    def test_check_catches_missing_and_broken_placeholders(self):
        srt = self.path("ep.srt")
        run("extract", self.mkv, "--track", "0", "--backend", "native", "-o", srt)
        info = out_json("prepare", srt, "--chunk", "2")
        self.assertEqual(len(info["chunks"]), 2)
        res = run("check", info["job"], ok=False)
        self.assertEqual(res.returncode, 1)
        self.assertIn("missing file", res.stdout)
        self.translate(info["job"], lambda t: "traducido sin etiquetas")
        res = run("check", info["job"], ok=False)
        self.assertEqual(res.returncode, 1)
        self.assertIn("placeholders must be", res.stdout)
        self.assertNotEqual(run("apply", info["job"], ok=False).returncode, 0)
        self.translate(info["job"], lambda t: t.replace("How are you", "Cómo estás")
                       .replace("Hello there.", "Hola."))
        out = self.path("ep.es.vtt")
        run("apply", info["job"], "-o", out, "--format", "vtt", "--offset", "500")
        text = open(out, encoding="utf-8").read()
        self.assertTrue(text.startswith("WEBVTT"))
        self.assertIn("00:00:01.500 --> ", text)
        self.assertIn("<i>Cómo estás</i> today?", text)

    def test_bilingual_wrap_and_convert(self):
        srt = self.path("long.srt")
        with open(srt, "w", encoding="utf-8") as fh:
            fh.write("1\n00:00:01,000 --> 00:00:06,000\n"
                     "This is quite a long subtitle line that keeps going for a while\n")
        info = out_json("prepare", srt)
        self.translate(info["job"], lambda t: "Esta es una línea de subtítulo bastante "
                       "larga que sigue un buen rato")
        out = self.path("long.es.srt")
        run("apply", info["job"], "-o", out, "--wrap", "42")
        body = open(out, encoding="utf-8").read().strip().split("\n")[2:]
        self.assertEqual(len(body), 2)
        self.assertTrue(all(len(l) <= 42 for l in body))
        run("apply", info["job"], "-o", out, "--bilingual")
        self.assertIn("This is quite a long subtitle line", open(out, encoding="utf-8").read())
        ass = self.path("long.ass")
        run("convert", out, ass)
        self.assertIn("[Events]", open(ass, encoding="utf-8").read())

    def test_glossary_persists_and_is_enforced(self):
        gdir = self.path("gloss")
        run("glossary", "My Show", "--lang", "es-AR", "--glossary-dir", gdir,
            "--add", "Returners=Retornados", "senpai=senpai")
        terms = out_json("glossary", "my show", "--lang", "es-ar",
                         "--glossary-dir", gdir)["terms"]
        self.assertEqual(terms["Returners"], "Retornados")
        srt = self.path("g.srt")
        with open(srt, "w", encoding="utf-8") as fh:
            fh.write("1\n00:00:01,000 --> 00:00:04,000\nThe Returners are here.\n")
        info = out_json("prepare", srt)
        self.translate(info["job"], lambda t: "Los Regresados están acá.")
        res = run("check", info["job"], "--show", "My Show", "--lang", "es-ar",
                  "--glossary-dir", gdir)
        self.assertIn("glossary term 'Returners' should be 'Retornados'", res.stdout)


class QualityChecks(Base):
    def job(self, source_lines):
        srt = self.path("q.srt")
        with open(srt, "w", encoding="utf-8") as fh:
            for i, line in enumerate(source_lines):
                fh.write("%d\n00:00:%02d,000 --> 00:00:%02d,000\n%s\n\n"
                         % (i + 1, i * 5, i * 5 + 4, line))
        return out_json("prepare", srt)["job"]

    def test_flags_what_a_viewer_would_notice(self):
        job = self.job(["We need 250 lanterns.", "♪ Carry the light ♪", "[DOOR SLAMS]",
                        "- Was that you?\n- No.", "Are you sure?",
                        "Stay close.", "Stay close."])
        answers = iter(["Necesitamos faroles.", "Llevá la luz", "PORTAZO",
                        "¿Fuiste vos? No.", "Estás seguro?", "No se alejen.",
                        "Quédense cerca."])
        self.translate(job, lambda t: next(answers))
        out = run("check", job, "--lang", "es-ar").stdout
        for expected in ("id 1: number(s) 250", "id 2: music mark", "id 3: [bracketed]",
                         "id 4: two-speaker dashes lost", "id 5: missing opening ¿",
                         "id 7: same source line as id 6"):
            self.assertIn(expected, out)

    def test_clean_translation_has_no_warnings(self):
        job = self.job(["We need 250 lanterns.", "- Was that you?\n- No."])
        answers = iter(["Necesitamos 250 faroles.", "- ¿Fuiste vos?\n- No."])
        self.translate(job, lambda t: next(answers))
        report = out_json("check", job, "--lang", "es-ar")
        self.assertEqual(report["warnings"], [])
        self.assertTrue(report["ok"])


class SeriesContext(Base):
    def test_reference_track_and_style_hints(self):
        ja, en = self.path("ep.ja.ass"), self.path("ep.en.srt")
        with open(ja, "w", encoding="utf-8") as fh:
            fh.write("[Script Info]\n\n[Events]\nFormat: Layer, Start, End, Style, Name, "
                     "MarginL, MarginR, MarginV, Effect, Text\n"
                     "Dialogue: 0,0:00:01.00,0:00:03.00,Default,灯里,0,0,0,,疲れた。\n"
                     "Dialogue: 0,0:00:04.00,0:00:06.00,Sign,,0,0,0,,灯台島\n")
        with open(en, "w", encoding="utf-8") as fh:
            fh.write("1\n00:00:01,100 --> 00:00:02,900\nI'm tired.\n\n"
                     "2\n00:00:04,000 --> 00:00:06,000\nLighthouse Island\n\n"
                     "3\n00:00:20,000 --> 00:00:22,000\nUnrelated line\n")
        info = out_json("prepare", ja, "--reference", en)
        with open(info["chunks"][0], encoding="utf-8") as fh:
            items = json.load(fh)["items"]
        self.assertEqual(items[0], {"id": 1, "t": "疲れた。", "who": "灯里", "ref": "I'm tired."})
        self.assertEqual(items[1], {"id": 2, "t": "灯台島", "style": "Sign",
                                    "ref": "Lighthouse Island"})
        gdir = self.path("g")
        run("glossary", "Star Route", "--lang", "es", "--glossary-dir", gdir,
            "--add", "灯台島=Isla del Faro")
        answers = iter(["Estoy cansada.", "灯台島"])
        self.translate(info["job"], lambda t: next(answers))
        out = run("check", info["job"], "--show", "Star Route", "--lang", "es",
                  "--glossary-dir", gdir).stdout
        self.assertIn("id 2: Japanese/Chinese/Korean characters left untranslated", out)
        self.assertIn("id 2: glossary term '灯台島' should be 'Isla del Faro'", out)
        self.assertNotIn("id 1:", out)

    def test_show_bible_is_created_and_returned(self):
        gdir = self.path("g")
        first = out_json("show", "Star Route", "--glossary-dir", gdir)
        self.assertFalse(first["lore_exists"])
        made = out_json("show", "Star Route", "--init", "--glossary-dir", gdir)
        self.assertTrue(made["lore_created_from_template"])
        self.assertIn("## Characters", made["lore"])
        with open(made["lore_file"], "a", encoding="utf-8") as fh:
            fh.write("\nAkari is the captain (female).\n")
        again = out_json("show", "Star Route", "--init", "--lang", "es", "--glossary-dir", gdir)
        self.assertFalse(again["lore_created_from_template"])
        self.assertIn("Akari is the captain (female).", again["lore"])


class Transcription(unittest.TestCase):
    def test_words_become_readable_cues(self):
        sys.path.insert(0, os.path.dirname(CLI))
        import substran
        text = ("Hello there, traveler. Have you seen the lighthouse keeper who walks "
                "along the northern shore every evening before the tide comes in? No.")
        words, t = [], 0.0
        for w in text.split():
            words.append((t, t + 0.25, " " + w))
            t += 0.3 if not w.endswith(".") else 1.5
        cues = substran.words_to_cues(words)
        self.assertEqual(cues[0].text, "Hello there, traveler.")
        self.assertEqual(cues[-1].text, "No.")
        for a, b in zip(cues, cues[1:]):
            self.assertLessEqual(a.end, b.start)            # never overlap
        for c in cues:
            self.assertLessEqual(len(c.text.split("\n")), 2)
            self.assertTrue(all(len(l) <= 42 for l in c.text.split("\n")), c.text)
            self.assertGreaterEqual(c.end - c.start, 200)
        self.assertEqual(" ".join(c.text.replace("\n", " ") for c in cues), text)

    def test_missing_speech_library_is_explained(self):
        probe = subprocess.run([sys.executable, "-c", "import faster_whisper"],
                               capture_output=True)
        probe2 = subprocess.run([sys.executable, "-c", "import whisper"], capture_output=True)
        if probe.returncode == 0 or probe2.returncode == 0:
            self.skipTest("a speech library is installed")
        res = run("transcribe", CLI, ok=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("pip install faster-whisper", res.stderr)


class OnScreenSubtitles(Base):
    def test_frames_showing_the_same_text_become_one_segment(self):
        sys.path.insert(0, os.path.dirname(CLI))
        import substran
        blank = bytes(200)
        line_a = bytes([1] * 40 + [0] * 160)
        line_a2 = bytes([1] * 38 + [0] * 162)          # same line, slight jitter
        line_b = bytes([0] * 100 + [1] * 60 + [0] * 40)
        frames = [blank, line_a, line_a2, line_a, blank, line_b, line_b, blank]
        self.assertEqual(substran.ocr_segments(frames, 4), [(1, 3, 1), (5, 6, 5)])

    def test_recognition_debris_is_dropped(self):
        sys.path.insert(0, os.path.dirname(CLI))
        import substran
        self.assertEqual(substran.clean_ocr_text("| Hola, ¿cómo estás?\n"), "Hola, ¿cómo estás?")
        self.assertEqual(substran.clean_ocr_text("a A o E l i\n1 ] ; 7 |\n"), "")
        self.assertEqual(substran.clean_ocr_text("x\nPrimera línea\nSegunda línea"),
                         "Primera línea\nSegunda línea")

    @unittest.skipUnless(HAVE_FFMPEG and shutil.which("tesseract"),
                         "ffmpeg or tesseract not installed")
    def test_reads_burned_in_text(self):
        font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if not os.path.isfile(font):
            self.skipTest("test font not available")
        clip = self.path("hard.mp4")
        draw = ("drawtext=fontfile=%s:text='%s':fontsize=44:fontcolor=white:borderw=3:"
                "bordercolor=black:x=(w-tw)/2:y=h-90:enable='between(t,%s)'")
        vf = ",".join([draw % (font, "The bridge is gone", "1,3"),
                       draw % (font, "Then we go around", "4,6.5")])
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                        "gradients=s=1280x720:r=24:d=8:c0=0x203060:c1=0x905030:speed=0.02", "-vf", vf, "-c:v", "mpeg4",
                        "-q:v", "3", clip], check=True)
        out = self.path("hard.srt")
        info = out_json("ocr", clip, "--lang", "en", "-o", out)
        self.assertTrue(info["beta"])
        text = open(out, encoding="utf-8").read()
        self.assertIn("The bridge is gone", text)
        self.assertIn("Then we go around", text)
        self.assertEqual(info["cues"], 2)
        self.assertRegex(text, r"00:00:0[01],\d{3} --> 00:00:0[23],\d{3}")


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class FfmpegBackend(Base):
    def test_mp4_mov_text_and_mux(self):
        srt = self.path("in.srt")
        with open(srt, "w", encoding="utf-8") as fh:
            fh.write("1\n00:00:00,500 --> 00:00:01,500\nHello from MP4\n")
        mp4 = self.path("clip.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                        "color=c=black:s=64x64:d=2", "-i", srt, "-c:v", "mpeg4",
                        "-c:s", "mov_text", "-metadata:s:s:0", "language=eng", mp4],
                       check=True)
        tracks = out_json("probe", mp4)["tracks"]
        self.assertEqual(tracks[0]["format"], "srt")
        out = self.path("clip.srt")
        run("extract", mp4, "-o", out)
        self.assertIn("Hello from MP4", open(out, encoding="utf-8").read())
        muxed = self.path("clip.es.mkv")
        run("mux", mp4, out, "-o", muxed, "--lang", "spa", "--title", "Español", "--default")
        tracks = out_json("probe", muxed)["tracks"]
        self.assertEqual(len(tracks), 2)
        self.assertEqual(tracks[1]["language"], "spa")
        self.assertTrue(tracks[1]["default"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
