---
name: substran-studio
description: Extracts embedded subtitles from video files (MKV, WebM, MP4) and translates subtitle files (SRT, ASS/SSA, WebVTT) into natural, consistent target-language subtitles while keeping timing, styles and formatting intact. Can also create subtitles from speech when a video has none (beta). Use when the user asks to translate subtitles, extract or rip subtitles from a video, subtitle an anime, series episode or recording in another language, convert between subtitle formats, or add translated subtitles to a video.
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
back into a video. The one exception is the beta `transcribe` command, described
in "Videos without subtitles". In the commands below, `substran` means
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
If there are no subtitle tracks at all, say so and offer the beta speech
transcription described in "Videos without subtitles" below.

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
`.tr.json` and run the check again. Warnings point at lines that read too fast or
run too long, look untranslated, drop a number, a ♪ or a `[sound tag]`, lose the
dashes of a two-speaker line, miss an opening ¿ or ¡, translate the same source
line two different ways, or ignore a glossary term. Fix the ones that are real
problems and run the check until what remains is intentional (a name-only line is
"identical to source" and that is correct). Always pass `--lang`: some checks
depend on the target language.

Then read your translation once from top to bottom as a viewer would, without the
source. Anything that sounds translated gets rewritten.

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

## Videos without subtitles (beta)

Speech-to-subtitles is a beta feature. It is less reliable than everything else
here, and the user must be told so before and after.

```
substran transcribe VIDEO --model small            # writes VIDEO.<lang>.asr.srt
substran transcribe VIDEO --language ja --model medium
```

- It needs the third-party `faster-whisper` package (or `openai-whisper`), and
  the first run downloads a speech model from Hugging Face (`small` is about
  500 MB). Neither is bundled. If it is missing the command says so: ask the user
  before installing anything or downloading the model.
- It runs locally. The audio is not uploaded anywhere.
- Model choice: `small` is a reasonable default on a CPU; `medium` or `large-v3`
  are more accurate and much slower. Pass `--language` when the user knows it.
- Review the transcript before translating. Fix only what is certainly wrong
  (a non-word, a name the user gave you spelled differently). Do not rewrite lines
  to make them sound better: you did not hear the audio.
- Expect mistakes in names, rare words, songs, overlapping speech and noisy
  audio. Short lines can be misheard into something plausible that you cannot
  detect from the text alone.
- Then continue at step 3 with the `.asr.srt` file. Label the result as
  machine-transcribed (beta) when you deliver it, and say the user should spot-check
  it against the video.

## Other tasks

- Format conversion or resync only: `substran convert in.ass out.srt --offset -500`.
- Several episodes: run the workflow per episode, saving glossary terms after
  each one so later episodes reuse them.
- More detail on formats, tag handling and limits: `references/formats.md`.

## Safety and limits

- The script only reads the files it is given and writes next to them, plus the
  glossary folder `~/.substran/glossaries/` (override with `--glossary-dir`).
  It never deletes or overwrites the source video.
- Network: none, except `transcribe`, whose speech library downloads its model on
  first use. Nothing else in this skill connects to the internet.
- Image-based subtitles need OCR, which is not part of this skill. Do not fake it.
- Never present a machine transcription as verified.
- If Python is unavailable, you can still translate a plain `.srt` by hand:
  keep every index and timestamp line byte-for-byte and change only the text.
