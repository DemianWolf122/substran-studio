---
name: substran-studio
description: Extracts embedded subtitles from video files (MKV, WebM, MP4) and translates subtitle files (SRT, ASS/SSA, WebVTT) into natural, consistent target-language subtitles while keeping timing, styles and formatting intact. Use when the user asks to translate subtitles, extract or rip subtitles from a video, subtitle an anime or series episode in another language, convert between subtitle formats, or add translated subtitles to a video.
when_to_use: Trigger on "translate these subtitles", "translate this .srt/.ass", "extract the subs from this mkv", "subtitle this episode in Spanish", "make bilingual subtitles", "convert ass to srt", "mux the subtitles into the video".
argument-hint: "<video-or-subtitle-file> [target language] [show name]"
---

# Substran Studio

Turn a video or subtitle file into a finished, translated subtitle file. You do the
translation yourself; the bundled script does everything mechanical so that timing,
styles and tags are never retyped by hand.

`scripts/substran.py` lives next to this file. It needs Python 3.8+ and nothing else:
no packages, no network access, no API keys. It reads MKV/WebM with a built-in
parser. If `ffmpeg` is installed it also reads MP4/MOV/TS and can mux subtitles
back into a video. In the commands below, `substran` means
`python3 <this-skill-folder>/scripts/substran.py`.

## Workflow

### 1. Find out what you have

Ask only for what is missing: the file, the target language (and variant, e.g.
Latin American vs. Rioplatense vs. Peninsular Spanish), and the show name.

- Subtitle file (`.srt`, `.ass`, `.ssa`, `.vtt`): go to step 3.
- Video file: `substran probe VIDEO` lists the subtitle tracks as JSON.

Read the track list before choosing. Prefer a full dialogue track in the language
you translate best from (usually English), not a "Signs & Songs" or forced track.
Tracks with `"text": false` are image subtitles (PGS, VobSub, DVB): they cannot be
extracted as text. Say so plainly and ask for a text track or an external file.
If there are no subtitle tracks at all, say so; this skill does not transcribe audio.

### 2. Extract

```
substran extract VIDEO --track N -o episode.eng.ass
substran extract VIDEO --lang en            # best track in that language
substran extract VIDEO --all                # every text track
```

The native format is kept by default, so ASS tracks keep their styles,
positioning and typesetting. Add `--format srt` only if the user wants plain SRT.

### 3. Load the show's glossary

```
substran glossary "Show Name" --lang es-ar
```

This prints the terms already decided for this show and language (character names,
invented terms, honorific policy). Use them exactly. An empty result means this is
the first episode. If web search is available and the show is a published work,
you may look up the official localized names of characters and terms before
translating, and tell the user you did. Never guess an "official" name.

### 4. Prepare the job

```
substran prepare episode.eng.ass
```

This writes `episode.eng.substran/chunks/chunk-001.src.json`, `chunk-002...`. Each
chunk holds numbered lines plus a little context from the neighbouring chunks:

```json
{"chunk": 1, "of": 3, "write_translation_to": "chunk-001.tr.json",
 "context_before": [], "context_after": ["..."],
 "items": [[1, "Good morning, <1>senpai<2>!"], [2, "Tokyo Station"]]}
```

The summary reports what was skipped on purpose: vector drawings, empty lines and
karaoke-timed song lines (add `--translate-karaoke` if the user wants songs
translated; the per-syllable timing effect is then dropped). Layered duplicates of
the same sign are merged into one item.

### 5. Translate, chunk by chunk, in order

Read `references/translation-guide.md` once before the first chunk. Then for each
chunk read the `.src.json` and write the `.tr.json` next to it, mapping every id to
its translation:

```json
{"1": "¡Buen día, <1>senpai<2>!", "2": "Estación de Tokio"}
```

Hard rules:

- Every id in, every id out. Never merge, split, reorder or drop lines.
- Keep each placeholder (`<1>`, `<2>`...) exactly once, around the equivalent words.
  They stand for italics, colours and other markup.
- Line breaks inside an item are `\n`. You may move or remove them to suit the
  translation, two lines at most.
- `context_before` and `context_after` are for understanding only. Do not translate them.
- Keep terms consistent with the glossary and with your earlier chunks.

Translate whole chunks yourself. Do not write a script that calls a translation
API, and do not leave lines in the source language unless they are names, songs
kept on purpose, or untranslatable sound effects.

### 6. Check

```
substran check episode.eng.substran --show "Show Name" --lang es-ar
```

Errors (missing ids, empty lines, broken placeholders) must be fixed: edit the
`.tr.json` and run the check again. Warnings point at lines that read too fast,
run too long, look untranslated or ignore a glossary term. Fix the ones that are
real problems, and leave the ones that are fine (a name-only line is "identical to
source" and that is correct).

### 7. Build and deliver

```
substran apply episode.eng.substran -o episode.es.ass
```

Useful options: `--format srt|ass|vtt`, `--bilingual` (original under each line),
`--wrap 42` (rebalance long SRT/VTT lines into two), `--offset 250` (shift timing
in milliseconds).

Then save the terms you settled on so the next episode matches:

```
substran glossary "Show Name" --lang es-ar --add "Returners=Retornados" "Guild=Gremio"
```

Tell the user where the file is, how many lines were translated, what was left
untranslated on purpose, and any judgment calls (honorifics kept, a pun adapted).

Optional, only if the user asks and ffmpeg is installed:

```
substran mux VIDEO episode.es.ass -o "Episode.es.mkv" --lang spa --title "Español" --default
```

This writes a new video with the extra subtitle track. The original file is never
modified.

## Other tasks

- Format conversion or resync only: `substran convert in.ass out.srt --offset -500`.
- Several episodes: run the workflow per episode, saving glossary terms after
  each one so later episodes reuse them.
- More detail on formats, tag handling and limits: `references/formats.md`.

## Safety and limits

- The script only reads the files it is given and writes next to them, plus the
  glossary folder `~/.substran/glossaries/` (override with `--glossary-dir`).
  It makes no network calls and never deletes or overwrites the source video.
- Image-based subtitles need OCR and audio needs speech recognition. Neither is
  part of this skill. Do not fake either.
- If Python is unavailable, you can still translate a plain `.srt` by hand:
  keep every index and timestamp line byte-for-byte and change only the text.
