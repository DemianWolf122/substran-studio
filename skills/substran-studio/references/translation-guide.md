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

## Fitting the story

The viewer is watching the scene. A line that is correct in isolation and wrong
for the scene is a wrong line.

- Before each line, know who is speaking, to whom, and what just happened. Use
  `who`, `style`, the surrounding lines and the series bible.
- Pronouns and references must point at what is on screen: "it", "that", "him"
  need the right gender and number in the target language.
- A term keeps one translation for the whole series. If the glossary has it, use
  it. If you coin one, add it.
- Foreshadowing and callbacks depend on exact wording. When a line repeats or
  echoes an earlier one, repeat your earlier translation.
- Do not explain, soften or add information the original does not give. If the
  original is ambiguous on purpose, keep it ambiguous.
- If two readings are possible and the bible does not settle it, pick the one the
  scene supports and note the line for the user.

## Translating from Japanese

- **Omitted subjects.** Japanese drops "I", "you", "he", "she". Supply the right
  one from the scene, not a default.
- **Gender.** Japanese rarely marks it; Spanish, French, Portuguese and Italian
  mark it on adjectives, participles and titles. 疲れた from a woman is
  "estoy cansada". 船長 addressed to a woman is "capitana". Check the bible.
- **Formality.** です/ます, keigo and plain form map to formal or informal address
  (usted/tú, vous/tu). Decide per pair of characters, record it in the bible and
  keep it until the relationship changes on screen.
- **Speech style as character.** 俺/僕/私/わし, sentence endings (ぞ, わ, のだ) and
  dialects carry personality. Render the personality (gruff, childish, refined),
  not the grammar.
- **Honorifics.** Decide once per show and store it in the glossary (for example
  `senpai=senpai`). Fansub style keeps -san, -kun, senpai, onii-chan. A neutral
  or broadcast style drops or adapts them. Ask if the user has not said.
- **Names.** Kanji names have several readings. Take the reading from the bible,
  the official site or the audio, never from a guess. Name order follows the
  policy in the bible.
- **Set phrases.** いただきます, お疲れ様, よろしく have no single equivalent. Translate
  what the character means in that moment.
- **Wordplay and attack names.** Record the decision (kept, translated or both)
  in the glossary the first time.
- **Line order.** Japanese puts the verb last, so a sentence split over two
  subtitles often needs its halves reordered in translation. Keep each half on
  its own subtitle, timed to the speech, even if the grammar has to be reworked.

Korean and Chinese raise the same issues: dropped subjects, speech levels in
Korean, forms of address by kinship or rank in both.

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
