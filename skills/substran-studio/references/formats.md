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
need OCR, and videos with no subtitle track, which need speech recognition.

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
- `chunks/chunk-NNN.src.json`: source lines to translate.
- `chunks/chunk-NNN.tr.json`: written by the translator. Accepted shapes:
  `{"1": "text"}`, `[[1, "text"]]` or `[{"id": 1, "t": "text"}]`.

Running `prepare` again resets the chunks. `apply` re-reads the original subtitle
file, so keep it in place until the job is finished. The folder can be deleted
afterwards.

## Glossary

One JSON file per show in `~/.substran/glossaries/` (or `--glossary-dir`, or the
`SUBSTRAN_HOME` environment variable), with separate terms per target language.
`check --show NAME --lang CODE` warns when a source line contains a glossary term
and the translation does not contain its agreed rendering.

## Quality thresholds

`check` warns about: more than 21 characters per second (`--max-cps` to change),
more than 2 lines in SRT/VTT, translations more than 2.6 times longer than the
source, and lines identical to a multi-word source line.
