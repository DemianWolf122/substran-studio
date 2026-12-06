# Subtitle translation guide

The standard is a professional subtitle that reads as if it had been written in
the target language. A viewer has one or two seconds per line and cannot re-read.

## Craft

- Translate meaning, not words. Idioms become the target language's idioms. A joke
  has to stay funny; a pun may need a different pun.
- Keep each character's voice steady across the episode: register, verbal tics,
  how formal they are with each person.
- Subtitles are read, not heard. Prefer the shorter natural phrasing. As a guide:
  at most 2 lines, about 42 characters per line, about 17-20 characters per second.
  `substran check` flags lines above 21.
- One source line is one target line, even when a sentence spans several lines.
  Split the translated sentence at the same points so each line still matches what
  is being said on screen.
- Break lines at natural pauses: after punctuation, before conjunctions and
  prepositions. Never separate an article from its noun or a name from its title.
- Keep verbatim: music notes (♪), sound tags (`[APPLAUSE]`), speaker labels
  (`NAME:`), numbers, and proper names unless the name is descriptive.
- On-screen text (signs, titles) is translated tersely, like a sign.
- Songs: translate the meaning in plain lines unless the user wants lyrics left
  alone. Do not try to rhyme at the cost of sense.
- Profanity and slang keep their intensity. Do not sanitise and do not escalate.

## Anime and Asian drama

- Decide the honorific policy once per show and store it in the glossary
  (for example `senpai=senpai`). Fansub style keeps -san, -kun, senpai, onii-chan.
  A neutral or broadcast style drops or adapts them. Ask if the user has not said.
- Name order follows the source subtitles unless the user says otherwise.
- Attack names, techniques, ranks, organisations and invented terms go in the
  glossary the first time you translate them.

## Spanish variants

| Code | Use | Avoid |
|------|-----|-------|
| `es` / `es-419` neutral Latin American | tú (informal), usted (formal), ustedes for every plural. computadora, celular, auto, está bien | vos, vosotros, and regional slang from Spain (vale, tío), Argentina (che, boludo) or Mexico (órale, güey) |
| `es-ar` Rioplatense | vos, tenés, podés, sos, ustedes. che, dale are fine where the tone fits | vosotros, tú forms |
| `es-mx` Mexican | tú, ustedes. Mexican colloquialisms where the tone fits | vos, vosotros |
| `es-es` Peninsular | tú, vosotros, vale, ordenador, móvil | voseo, Latin American regionalisms |

Other pairs to keep apart: `pt-br` vs `pt-pt`, `fr-fr` vs `fr-ca`, `zh-hans` vs
`zh-hant`. Use the variant code in `--lang` so each variant has its own glossary.

## Tone presets

If the user names a tone, hold it for the whole file.

- neutral: clean, unmarked, broadcast-ready.
- anime fansub: keeps honorifics and attack names, energetic, casual.
- formal: complete sentences, no contractions or slang.
- casual: spoken, contracted, everyday slang.
- literary: richer vocabulary, rhythm matters, still readable at speed.
- technical: precise terminology, no embellishment.
- comedy: timing and punchlines first; adapt references that would not land.
- drama: restrained and exact; do not add emotion the source does not have.

## Before you finish a chunk

- Same number of ids as the source, each placeholder present once.
- No line left in the source language by accident.
- Names and glossary terms spelled the same as in earlier chunks.
- Questions and exclamations use the target language's punctuation (¿…? ¡…!).
