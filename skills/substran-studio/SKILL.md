---
name: substran-studio
description: Extracts embedded subtitles from video files (MKV, WebM, MP4) and translates subtitle files (SRT, ASS/SSA, WebVTT) into natural, consistent target-language subtitles while keeping timing, styles and formatting intact. Can also read subtitles burned into the picture and create subtitles from speech when a video has none (both beta). Use when the user asks to translate subtitles, extract or rip subtitles from a video, subtitle an anime, series episode or recording in another language, convert between subtitle formats, or add translated subtitles to a video.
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
If there are no subtitle tracks at all, say so and ask whether the video shows
subtitles on screen. Sources, from most to least faithful:

1. a text subtitle track or an external subtitle file;
2. subtitles burned into the picture, read with `ocr` (beta);
3. the audio, with `transcribe` (beta).

Use the best one available and say which one you used. Both beta routes are
described in "Videos without subtitles" below.

### 2. Extract

```
substran extract VIDEO --track N -o episode.eng.ass
substran extract VIDEO --lang en            # best track in that language
substran extract VIDEO --all                # every text track
```

The native format is kept by default, so ASS tracks keep their styles,
positioning and typesetting. Add `--format srt` only if the user wants plain SRT.

### 3. Know the show before you translate

A line is only right if it fits the story. Japanese, Korean and Chinese leave out
what many target languages must state (who is speaking, their gender, how formal
they are with each other), so a translator without context guesses, and guesses
wrong. Every show therefore has a series bible and a glossary that persist
between episodes.

```
substran show "Show Name" --lang es --init
```

This prints the bible (`lore`), the glossary terms for that language and the path
of the bible file, creating it from a template on first use.

- **First episode of a show:** fill in the bible before translating a line. If
  it is a published work and web search is available, look up the premise, the
  character list with genders and relationships, and the official localized names
  and terms for the target language; tell the user what you looked up. If you
  cannot confirm something, write it under "Open questions" and ask the user
  rather than guess. For an unpublished or unknown work, read the whole episode
  first and build the bible from what the dialogue shows.
- **Later episodes:** read the bible, use it, and add two or three lines to
  "Story so far" when you finish.
- Edit the bible file directly. Keep it under a page: characters (gender, role,
  how they speak, how they address each other), translation policy (honorifics,
  name order, formal or informal address), and terminology decisions.
- Terms go in the glossary so the checker can enforce them. Use the term exactly
  as it appears in the source subtitles as the key, in the source script:

```
substran glossary "Show Name" --lang es --add "潮守=Guardamareas" "船長=capitana"
```

Never invent an "official" name. A wrong name repeated for 12 episodes is worse
than asking once.

### 4. Prepare the job

```
substran prepare episode.eng.ass
```

This writes `episode.eng.substran/chunks/chunk-001.src.json`, `chunk-002...`. Each
chunk holds numbered lines plus a little context from the neighbouring chunks:

```json
{"chunk": 1, "of": 3, "write_translation_to": "chunk-001.tr.json",
 "context_before": [], "context_after": ["..."],
 "items": [{"id": 1, "t": "Good morning, <1>senpai<2>!", "who": "Aki"},
           {"id": 2, "t": "Tokyo Station", "style": "Sign"}]}
```

`who` is the speaker when the subtitle file records it, and `style` is the
subtitle style when it is not plain dialogue (signs, songs, thoughts, flashbacks).
Use both: the speaker decides gender and register, and a sign is not dialogue.

If the video has subtitle tracks in two languages (say Japanese and English),
translate from the original language and attach the other as a cross-check:

```
substran prepare episode.jpn.ass --reference episode.eng.ass
```

Each item then carries `ref`, the other track's line at the same moment. The
original decides the meaning; the reference helps with names and ambiguity. Where
they disagree, trust the original and the bible.

The summary reports what was skipped on purpose: vector drawings, empty lines and
karaoke-timed song lines (add `--translate-karaoke` if the user wants songs
translated; the per-syllable timing effect is then dropped). Layered duplicates of
the same sign are merged into one item.

### 5. Translate, chunk by chunk, in order

Read `references/translation-guide.md` once before the first chunk, and skim every
chunk before translating the first one so you know where the episode goes. Then
for each chunk read the `.src.json` and write the `.tr.json` next to it, mapping every id to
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
- Every line must agree with the bible: the speaker's gender, who they are
  talking to and how formally, and what is happening in the scene.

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

Then save the terms you settled on and update "Story so far" in the bible, so
the next episode matches:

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

### Subtitles burned into the picture

"Hardsubs" are part of the image, not a track. They cannot be extracted exactly
or removed, but they can be read:

```
substran ocr VIDEO --lang es            # writes VIDEO.spa.ocr.srt
substran ocr VIDEO --lang en --region top --height 0.2
```

- Needs `ffmpeg` and `tesseract` (with the language's data) on PATH. Neither is
  bundled: ask the user before installing. Nothing is uploaded.
- `--lang` is the language of the text on screen, not the target language.
- It expects light text with a dark outline in the bottom 27% of the picture,
  the usual subtitle style. For other layouts use `--region`, `--height` and
  `--brightness`.
- On a 24-minute episode it recovered nearly every dialogue line in about two
  and a half minutes. Expect missing accents, swapped look-alike letters and a
  few fragments where the text is animated or sits on a bright background.
  Correct obvious misreadings before translating; drop fragments that are not
  language. Timing is accurate to about a quarter of a second.
- A translated track will sit on top of the burned-in text. Tell the user; a
  different vertical position (`{\an8}` for top) is the usual workaround.
- When the video has both burned-in subtitles and speech in another language,
  read the subtitles and use them as the source. If the user wants the
  translation checked against the original speech, transcribe as well and attach
  one to the other with `prepare --reference`.

### From the audio

Speech-to-subtitles is a beta feature. It is less reliable than everything else
here, and the user must be told so before and after.

```
substran transcribe VIDEO                          # writes VIDEO.<lang>.asr.srt
substran transcribe VIDEO --language ja --show "Show Name"
```

Build the bible and glossary (step 3) before transcribing and pass `--show`: the
glossary's source-script terms are given to the recogniser as expected
vocabulary. Without them, invented names and terms come out as unrelated
sound-alike words; with them, most are spelled correctly.

- It needs the third-party `faster-whisper` package (or `openai-whisper`), and
  the first run downloads a speech model from Hugging Face (the default,
  `large-v3-turbo`, is about 1.6 GB). Neither is bundled. If it is missing the command says so: ask the user
  before installing anything or downloading the model.
- It runs locally. The audio is not uploaded anywhere.
- Model choice: keep the default `large-v3-turbo`. On a two-core CPU it
  transcribed a 24-minute episode in under five minutes and got names, terms and
  homophones right far more often than `small`. Use `small` only when the
  download or the machine is a problem, and say that accuracy drops. Pass
  `--language` when the user knows it.
- A subtitle track or an external subtitle file is always a better source than
  the audio. Use transcription only when no text exists, and never describe its
  result as exact.
- Review the transcript against the bible before translating. Fix what the bible
  makes certain: a character's name or a glossary term written with the wrong
  characters, a set phrase with a wrong homophone. Where a line makes no sense
  and you can only infer what was said, apply your best reading and list that
  line for the user as uncertain. Do not rewrite lines to make them sound
  better: you did not hear the audio.
- Translate directly from the transcribed language. Do not go through English.
- Put only distinctive names and invented terms in the glossary before
  transcribing. A glossary term that sounds like an everyday word pulls the
  everyday word towards it (a title such as 吸血姫 turned every 吸血鬼, "vampire",
  into that title in testing). Add such terms after transcription instead.
- What to expect on a real episode, from testing on a broadcast anime: calm
  dialogue is transcribed almost entirely correctly; roughly one line in six is
  missed whatever the model size, nearly all of them shouts, attack names and
  lines under loud music or effects; some homophones remain, and spell and
  technique names are unreliable unless they are in the glossary. Tell the user
  that fight scenes will have gaps, and never fill a gap with an invented line.
- Expect mistakes in names, rare words, songs, overlapping speech and noisy
  audio. Short lines can be misheard into something plausible that you cannot
  detect from the text alone.
- Then continue at step 3 with the `.asr.srt` file. Label the result as
  machine-transcribed (beta) when you deliver it, and say the user should spot-check
  it against the video.

## Other tasks

- Subtitles over a streaming site, without a video file: this skill works on
  files and cannot draw over a web player. Say so, and mention that a browser
  extension is the right tool for translating a site's subtitles or audio as an
  overlay while watching.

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
- Image subtitle tracks (PGS, VobSub) are not read. `ocr` reads text burned into
  the video picture only.
- Separating voices from music before transcribing was tested and did not
  recover missed lines. Do not suggest it as a fix.
- Never present a machine transcription as verified.
- If Python is unavailable, you can still translate a plain `.srt` by hand:
  keep every index and timestamp line byte-for-byte and change only the text.
