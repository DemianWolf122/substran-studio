# Formats, tags and limits

## What the script reads

| Input | How | Notes |
|-------|-----|-------|
| MKV, MKA, MKS, WebM | Built-in Matroska parser | Reads the file in a single streaming pass without loading it into memory, so file size is not a limit. Handles zlib-compressed and header-stripped tracks and unknown-size (live-muxed) clusters. |
| MP4, M4V, MOV, TS, AVI and others | `ffmpeg` / `ffprobe` on PATH | Needed only for non-Matroska containers and for `mux`. |
| `.srt`, `.ass`, `.ssa`, `.vtt` | Built-in parsers | UTF-8 (with or without BOM), UTF-16 and Windows-1252 are detected. Output is always UTF-8. |

Text subtitle codecs: SubRip (`S_TEXT/UTF8`), ASS/SSA (`S_TEXT/ASS`, `S_TEXT/SSA`),
WebVTT (`S_TEXT/WEBVTT`, `D_WEBVTT/*`) and, through ffmpeg, MP4 timed text
(`mov_text`).

Not supported: image subtitles (PGS `S_HDMV/PGS`, VobSub `S_VOBSUB`, DVB), which
need OCR. Videos with no subtitle track can go through `transcribe` (beta).

## On-screen subtitles (beta)

`ocr` samples the video four times a second (`--fps`), keeps the subtitle band of
the picture, isolates bright pixels that sit next to dark ones (text with an
outline), groups consecutive frames that show the same text, and reads the
clearest frame of each group with Tesseract. Lines that are mostly not letters
are discarded, and re-readings of the same line are merged. Output is
`<video>.<tesseract-language>.ocr.srt`. Requires `ffmpeg` and `tesseract`.

It does not read image subtitle tracks (PGS, VobSub), vertical text, or text
without an outline on a bright background.

## Speech transcription (beta)

`transcribe` runs a local Whisper model through `faster-whisper` (preferred) or
`openai-whisper`, whichever is installed. With ffmpeg on PATH the audio is decoded
by ffmpeg, so any container works. Word timestamps are grouped into cues that end
on sentence boundaries and pauses, stay within two 42-character lines and six
seconds, and never overlap. Output is always `.srt`, named
`<video>.<language>.asr.srt`.

`--task translate` asks Whisper to output English directly from another language.
It is usually worse than transcribing and then translating with this skill.

Accuracy depends on the audio. Clean single-speaker speech works well; music,
crosstalk, shouting, accents and invented names do not. There is no speaker
identification.

Matroska timestamps are read exactly as stored. ffmpeg, by contrast, shifts
extracted subtitles by the container start offset (often 20-40 ms when the audio
has encoder delay), so small differences between the two backends are expected.
Force a backend with `--backend native|ffmpeg`.

## How markup is protected

`prepare` separates markup from text so the translator never has to reproduce it.

- Markup at the very start or end of a line (`{\an8}`, `{\pos(…)}`, `<i>…</i>`
  around the whole line) is stored and re-attached automatically. The translator
  does not see it.
- Markup inside the line becomes numbered placeholders: `<1>`, `<2>`… `apply` puts
  the original tags back in their place. A translation that loses or duplicates a
  placeholder fails `check`.
- ASS `\N` becomes a real line break and is written back as `\N`. `\h` and `\n`
  become spaces.
- Lines skipped and copied through untouched: ASS vector drawings (`\p1`),
  karaoke-timed lines (`\k`, `\kf`, `\ko`; opt in with `--translate-karaoke`),
  and lines with no text.
- ASS lines that repeat the same text at the same time (layered typesetting) are
  translated once and the result is applied to every layer.

Everything else in an ASS file (script info, styles, fonts, comments, layer,
margins, effects, timing) is written back unchanged.

## Converting between formats

`apply --format` and `convert` turn any supported format into any other.

- ASS to SRT/VTT drops styling and positioning, keeps whole-line italics, and
  keeps top positioning (`{\an8}` in SRT, `line:5%` in VTT). Drawings are removed.
- SRT/VTT to ASS creates a default 1080p style.
- SRT and VTT share inline tags, so they convert losslessly apart from `{\an}`.

## Job folder

`prepare FILE` creates `FILE-without-extension.substran/`:

- `job.json`: the map between cues, protected markup and item ids. Do not edit.
- `chunks/chunk-NNN.src.json`: source lines to translate. Each item has `id` and
  `t`, plus `who` (speaker, from the ASS Name field), `style` (ASS style when it
  is not a plain dialogue style) and `ref` (the line of a `--reference` track
  that overlaps in time) when available.
- `chunks/chunk-NNN.tr.json`: written by the translator. Accepted shapes:
  `{"1": "text"}`, `[[1, "text"]]` or `[{"id": 1, "t": "text"}]`.

Running `prepare` again resets the chunks. `apply` re-reads the original subtitle
file, so keep it in place until the job is finished. The folder can be deleted
afterwards.

## Series bible and glossary

Per show, in `~/.substran/glossaries/` (or `--glossary-dir`, or the
`SUBSTRAN_HOME` environment variable):

- `<show>.lore.md`: the series bible, a Markdown file the translator reads and
  edits. `show NAME --init` creates it from a template and prints it.
- `<show>.json`: the glossary, with separate terms per target language. Keys are
  source terms exactly as they appear in the subtitles, in any script.

`transcribe --show NAME` passes every glossary key to the speech recogniser as
expected vocabulary.
`check --show NAME --lang CODE` warns when a source line contains a glossary term
and the translation does not contain its agreed rendering.

## Quality thresholds

`check` reports as errors: missing ids, empty translations and placeholders that
do not match the source. It warns about:

- more than 21 characters per second (`--max-cps`)
- lines longer than 42 characters or more than 2 lines, in SRT/VTT (`--max-line`)
- translations more than 2.6 times longer than the source (6 times when the
  source is Japanese, Chinese or Korean, which are much denser)
- lines identical to a multi-word source line
- Japanese, Chinese or Korean characters left in a translation into another script
- numbers of two or more digits that are missing from the translation
- ♪ marks or `[bracketed]` sound tags that differ from the source
- two-speaker lines that lost their dashes
- Spanish targets (`--lang es…`): a `?` or `!` without its opening `¿` or `¡`
- the same source line translated in two different ways
- glossary terms not rendered as agreed (`--show`, `--lang`)

`apply` also trims stray spaces at line ends and collapses double spaces.
