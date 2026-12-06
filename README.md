# Substran Studio

Extracción y traducción de subtítulos, en dos formas:

- **Skill para agentes** (`skills/substran-studio/`): Claude Code, Codex, Cursor y
  compatibles extraen los subtítulos de un video, los traducen y devuelven el archivo
  terminado, sin que copies ni pegues nada.
- **App de escritorio** (`Substran-Studio.html`): un único archivo HTML con
  reproductor, editor y traducción asistida. Doble click y funciona.

*English: Substran Studio extracts embedded subtitles from MKV/WebM/MP4 and
translates SRT, ASS and WebVTT files while preserving timing, styles and tags.
It ships as an agent skill and as a single-file web app. See
[`skills/substran-studio/SKILL.md`](./skills/substran-studio/SKILL.md).*

![Antes y después: la pista original y la traducida, con los mismos estilos y posiciones](./examples/muestra-antes-despues.png)

La muestra de arriba sale de `examples/`: una pista ASS en inglés extraída de un MKV
y su traducción al español rioplatense hecha con la skill. Carteles, cursivas,
canciones y dibujos quedan donde estaban.

En `examples/anime-desde-audio/` hay un segundo caso: una escena con audio en
japonés y sin subtítulos, transcripta y traducida al español con la biblia de la
serie (`lore.md`) y su glosario.

## Qué hace

- **Extrae subtítulos embebidos** de MKV y WebM con un parser Matroska propio, sin
  instalar nada: lee el archivo por partes, así que el tamaño del video no es un
  límite. Soporta SRT, ASS/SSA y WebVTT, pistas comprimidas con zlib y archivos
  muxeados en vivo. Con `ffmpeg` instalado, la skill también lee MP4, MOV y TS.
- **Lista todas las pistas** y elige la de diálogo completo antes que una de
  "Signs & Songs" o forzada. Las pistas de imagen (PGS, VobSub) se informan como no
  extraíbles en vez de fallar en silencio.
- **Traduce sin romper nada**: los tiempos, los estilos ASS, el posicionamiento y
  las etiquetas (`<i>`, `{\an8}`, colores) se separan antes de traducir y se
  vuelven a colocar después. Los dibujos vectoriales y el karaoke quedan intactos.
- **Biblia y glosario por serie** que persisten entre episodios: premisa,
  personajes con su género y cómo se tratan, política de honoríficos y términos.
  En japonés casi nada de eso está en la frase y en español hay que decirlo
  (`疲れた` dicho por una mujer es "estoy cansada"; `船長` es "capitana" si la
  capitana es mujer), así que cada línea se traduce contra el lore de la serie.
- **Pistas de contexto por línea**: quién habla y si es diálogo, cartel o canción,
  y opcionalmente una segunda pista (por ejemplo japonés + inglés) como referencia.
- **Control de calidad** antes de entregar: líneas faltantes, etiquetas rotas,
  velocidad de lectura, líneas sin traducir y términos del glosario ignorados.
- **Subtítulos pegados a la imagen (beta)**: si el video los tiene "quemados", la
  skill los lee de la pantalla con `ffmpeg` y `tesseract` y los usa como fuente.
  En un episodio de 24 minutos recuperó casi todas las líneas de diálogo en unos
  dos minutos y medio, con errores menores de lectura.
- **Subtítulos desde el audio (beta)**: si el video no trae subtítulos, la skill
  puede transcribir el habla con Whisper en tu máquina y traducir el resultado.
  Funciona con audio en japonés y otros idiomas, y usa el glosario de la serie
  para reconocer nombres y términos inventados. Requiere instalar
  `faster-whisper` y es menos confiable que el resto: conviene revisarlo contra
  el video.
- **Salida** en SRT, ASS o WebVTT, bilingüe opcional, con resincronización, y
  muxeo de la pista traducida dentro del video (skill, con `ffmpeg`).

## Skill para agentes

```
skills/substran-studio/
├── SKILL.md                      instrucciones para el agente
├── scripts/substran.py           motor (Python 3.8+, sin dependencias, sin red)
└── references/
    ├── translation-guide.md      criterio de traducción, variantes de español, tonos
    └── formats.md                formatos, etiquetas y límites
```

Instalación manual en Claude Code:

```bash
cp -r skills/substran-studio ~/.claude/skills/
```

Después alcanza con pedirlo: *"extraé los subs de este mkv y traducilos al español
rioplatense"*.

El motor también se puede usar solo desde la terminal:

```bash
S=skills/substran-studio/scripts/substran.py
python3 $S probe episodio.mkv                    # ver las pistas
python3 $S extract episodio.mkv --lang en        # extraer la de inglés
python3 $S convert episodio.eng.ass episodio.srt # convertir formato
python3 $S --help
```

### Publicar en un marketplace de skills

```bash
python3 tools/package_skill.py     # genera dist/substran-studio.zip
```

El ZIP contiene la carpeta `substran-studio/` con `SKILL.md`, el script, las
referencias y la licencia. El script no pide claves y no modifica ni borra el video
original. No hace llamadas de red, salvo la función beta de transcripción, cuya
librería descarga el modelo de voz la primera vez.

## App de escritorio

1. Bajá `Substran-Studio.html` y abrilo con doble click (Chrome, Edge o Firefox).
2. Arrastrá un video `.mkv` o `.webm`: los subtítulos embebidos se extraen solos y
   podés elegir la pista en el panel. También acepta `.srt`, `.ass` y `.vtt`.
3. Click en **Traducir**: se copia el prompt, lo pegás en
   [Claude.ai](https://claude.ai) y pegás la respuesta de vuelta en la app.
4. Los subtítulos traducidos aparecen sobre el video. Editá lo que quieras y
   descargá en `.srt` o `.vtt`.

Incluye reproductor con controles propios, modo cine, editor de líneas, estilo de
subtítulos configurable, sincronización y glosario por serie guardado en el
navegador. Todo corre local: el video nunca sale de tu PC, y sólo el texto de los
subtítulos viaja a Claude.ai cuando vos lo pegás.

| Tecla | Acción |
|-------|--------|
| `Space` / `K` | Play/pausa |
| `←` / `→` | ±10 s |
| `↑` / `↓` | Volumen ±5% |
| `M` | Silenciar |
| `F` | Pantalla completa |
| `C` | Modo cine |
| `S` | Ciclar subtítulos (traducido, original, bilingüe, apagado) |
| `0-9` | Saltar al 0%, 10%… 90% |

Para instalarla como aplicación en Windows (ícono en la barra de tareas), Edge
necesita que se sirva por `http://`: ejecutá `Substran-Studio-Server.bat` y usá
"Instalar este sitio como una aplicación".

## Límites

- Las pistas de subtítulos de imagen (PGS, VobSub, DVB) no se convierten.
- La transcripción de audio es beta y sólo está en la skill: se equivoca con
  nombres, canciones, ruido y voces superpuestas, y no distingue hablantes. En una
  prueba con un episodio real de anime, el diálogo tranquilo salió casi todo bien
  y se perdió cerca de una línea de cada seis, sobre todo gritos y nombres de
  ataques en las peleas.
- Los subtítulos pegados a la imagen se pueden leer pero no quitar: la pista
  traducida queda encima, salvo que se la ubique arriba.
- Separar las voces de la música antes de transcribir no recuperó líneas en las
  pruebas, así que no forma parte de la skill.
- No superpone subtítulos sobre un sitio de streaming. Para eso hace falta una
  extensión de navegador, que es un proyecto aparte.
- La app extrae de MKV y WebM. Para MP4 con subtítulos embebidos usá la skill con
  `ffmpeg`, o cargá el archivo de subtítulos aparte.
- La reproducción depende de los códecs del navegador: H.264 + AAC funciona en
  todos; HEVC y AV1, según el navegador. La extracción no depende del códec.
- La descarga en ASS con los estilos originales es sólo de la skill. La app
  trabaja con texto plano y exporta SRT o WebVTT.

## Desarrollo

```bash
python3 tests/test_substran.py                       # motor (ffmpeg opcional)
python3 tests/make_fixture.py /tmp/fixture.mkv
node tests/test_app_parser.mjs /tmp/fixture.mkv      # parser de la app
```

Sin frameworks ni paso de build. El parser Matroska existe dos veces a propósito:
en Python para la skill y en JavaScript dentro del HTML, que tiene que seguir
siendo un único archivo. `tests/make_fixture.py` arma un MKV mínimo a mano para
probar los dos contra los mismos casos.

## Licencia

MIT. Ver [LICENSE](./LICENSE).

## Autor

[Demian Wolf](https://github.com/DemianWolf122), en colaboración con Claude (Anthropic).
