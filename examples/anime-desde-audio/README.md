# Anime desde el audio (beta)

Escena de prueba de una serie inventada, con audio en japonés generado por síntesis
de voz y sin pista de subtítulos. Lo que se dijo:

| # | Personaje | Audio |
|---|-----------|-------|
| 1 | Akari | 蒼真、虚潮が来る。帆を畳め。 |
| 2 | Sōma | 了解、船長！ |
| 3 | Gen | わしの機関はまだ持つぞ。 |
| 4 | Akari | 疲れたなんて言ってられない。潮守の名にかけて、この星舟は沈ませない。 |
| 5 | Sōma | 船長、北の空に灯りが見えます！ |
| 6 | Akari | あれは灯台島だ。全速前進！ |

Archivos, en el orden del proceso:

1. `transcripcion-sin-lore.ja.srt`: Whisper `small` sin contexto. Los términos
   inventados salen como palabras parecidas (灯台島 se vuelve 東大寺, un templo).
2. `lore.md` y `glosario.json`: la biblia de la serie y sus términos.
3. `transcripcion-con-lore.ja.srt`: la misma transcripción con `--show`, que le pasa
   el glosario al reconocedor.
4. `transcripcion-revisada.ja.srt`: revisión contra la biblia (el nombre 蒼真, 潮守,
   全速前進). La lectura 帆を畳め es una inferencia y se marca como dudosa.
5. `traduccion.es.srt`: traducción directa del japonés al español neutro.
