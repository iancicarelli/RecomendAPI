# Especificación M8 — Usar la entrada por voz de cheuquel (rúbrica 5)

Repo: `~/Escritorio/Universidad/tree_based_recommender`, rama `CICARELLI` (M7 hecho, commit `3d2369d`).
**Antes de empezar:** el fix de M7 (dominio dentro de los hechos de la comprobación de fidelidad) debe tener su commit. No mezclar los dos cambios.
**No hacer commits**: el usuario los hace. Detenerse al final de cada bloque y proponer el mensaje.

## Qué es y de dónde viene

- **Mejora adoptada:** entrada por voz (speech-to-text local con faster-whisper) de **cheuquel**, rama `origin/cheuquel` (HEAD `7199a5e`). Su guía es `docs/portar_mejora_voz.md` en esa rama.
- **Atributos de calidad:** accesibilidad y usabilidad para personas mayores (responder hablando), con tolerancia a fallas: si la voz falla, se vuelve al teclado.
- **Por qué se integra fácil, que es el argumento de bajo acoplamiento para el README:** desde M7b toda la lectura del usuario pasa por `Conversation.read()`. La voz se conecta en ese único punto y cubre la entrevista, las aclaraciones y el "¿qué pasaría si…?".

## Decisiones (tomadas por el usuario)

| # | Decisión |
|---|---|
| S1 | `Conversation` recibe `input_provider` (por defecto `TextInputProvider`). `read()` delega en el proveedor, devuelve el texto y guarda la `meta` de cada lectura |
| S2 | Nuevo `read_choice(prompt)` que **siempre** usa el teclado, para opciones cortas ("s/n"). El "¿qué pasaría si…?" se divide en una invitación s/n por teclado y la pregunta por voz |
| S3 | Los archivos de cheuquel se copian **tal cual**, sin modificarlos, con `git checkout`. Su trato de "tú" frente al "usted" de la aplicación se documenta como observación, sin cambiarlo |
| S4 | Se copian también sus pruebas y su archivo de apoyo, **si corren sin cambios**. Además se escriben pruebas propias de integración |

## Bloque 1 — Copiar la mejora sin modificarla

```bash
git checkout origin/cheuquel -- \
  components/input_provider.py \
  components/speech_input.py \
  requirements-speech.txt \
  tests/test_input_provider.py \
  tests/test_speech_input.py \
  tests/fakes.py
```

Commits de origen de cada archivo, para la atribución en M10. Verificar con `git log -1 --format=%h origin/cheuquel -- <archivo>`:

| Archivo | Commit en `cheuquel` |
|---|---|
| `components/input_provider.py` | `70c2b22` |
| `components/speech_input.py` | `f8904df` |
| `requirements-speech.txt` | `bd21b53` |
| `tests/test_input_provider.py` | `a9e076a` |
| `tests/test_speech_input.py` | `f8904df` |
| `tests/fakes.py` | `a9e076a` |

**No copiar** su `tests/__init__.py`, que define una variable de entorno que nuestro `config.py` no usa, ni otros archivos de su rama.

**Notas sobre `tests/fakes.py`:**
- `make_conversation()` usa parámetros (`max_clarifications`, `prompts_dir`) que nuestro `Conversation` no tiene. Sus pruebas de voz **no la usan**: solo usan `FakeInputProvider`. Se deja tal cual, como código sin usar, y se documenta.
- Si algún día se usa, habrá que adaptarla. No cambiarla ahora.

**Importación `from tests.fakes import ...`:**
- Verificar que funciona con `python -m unittest discover -s tests -v` ejecutado desde la raíz. Debería, porque `tests` funciona como paquete implícito desde la raíz.
- Si falla, usar `python -m unittest discover -s tests -t . -v` y documentar ese comando. **No modificar** los archivos copiados.

**Si alguna de sus pruebas falla sin que sea un problema de importación:** no modificarla. Excluir ese archivo de la copia y anotar el motivo para la documentación.

`config.py`, porque `input_provider.py` usa `config.STT_MODEL` y `config.STT_LANGUAGE`:

```python
# Input modality (M8, cheuquel's improvement): "text" or "speech"
INPUT_MODE = os.getenv("INPUT_MODE", "text").strip().lower()

# Speech recognition (only for INPUT_MODE=speech)
STT_MODEL = os.getenv("STT_MODEL", "small")
STT_LANGUAGE = os.getenv("STT_LANGUAGE", "es")
```

`.env.example`:

```env
# Entrada del usuario: text (teclado) o speech (voz; requiere requirements-speech.txt y micrófono)
INPUT_MODE=text
STT_MODEL=small
STT_LANGUAGE=es
```

Commit sugerido: `feat(speech): add cheuquel's speech input provider (copied unchanged from origin/cheuquel)`

## Bloque 2 — Conectar la mejora a nuestra arquitectura

### `components/conversation.py`

- `__init__(self, llm=None, domain=None, input_provider=None)`. Por defecto `TextInputProvider()`.
- `self.input_log = []`.
- `read(prompt)`:
  ```python
  answer = self.input_provider.read(prompt)
  self.input_log.append({"prompt": prompt.strip(), "modality": answer.get("modality"), "meta": answer.get("meta", {})})
  return answer["text"]
  ```
- `read_choice(prompt)`: siempre por teclado, `input(prompt).strip()`. Es el único otro `input()` permitido. Docstring: *"opciones cortas (s/n): no vale la pena grabar voz para una letra; el propio proveedor de voz de cheuquel también usa el teclado para confirmar, editar o repetir"*.
- Las pruebas existentes que parchean `builtins.input` siguen funcionando, porque `TextInputProvider` llama a `input()`.

### `components/what_if_dialog.py`

- **Invitación:** `read_choice("\n¿Quiere saber qué pasaría si alguna de sus respuestas fuera distinta? (s/n) ")`. Si la respuesta no es `s`/`si`/`sí`, el diálogo termina.
- Si responde que sí: `read("Escriba o diga su pregunta: ")`, por voz o texto según el proveedor. Si la pregunta queda vacía, cuenta como intento y vuelve a la invitación.
- **Confirmación** "(s/n)": `read_choice`.
- Actualizar las pruebas de M7b que dependen del flujo anterior ("Enter para terminar"): ahora la invitación es s/n.

### `main.py`

Crear el proveedor antes de la conversación, como en la guía de cheuquel:

```python
try:
    provider = create_input_provider(config.INPUT_MODE)
except ValueError as error:
    print(f"Error: configuración inválida. {error}")
    sys.exit(1)
conversation = Conversation(domain=domain, input_provider=provider)
```

- Mostrar la modalidad activa en la línea de inicio, o en una línea aparte: `Entrada: voz (faster-whisper small)` o `Entrada: teclado`.
- Si se pidió `speech` y el proveedor volvió al teclado, `create_input_provider` ya muestra un aviso por stderr. Además, la sesión lo refleja.
- **Sesión JSON**, bloque nuevo, que es la evidencia de la rúbrica 5:
  ```json
  "input": {
    "mode_configured": "speech",
    "modality": "speech",
    "provider": "cheuquel/speech_input (origin/cheuquel f8904df)",
    "reads": [ ... conversation.input_log ... ]
  }
  ```
  `modality` es la efectiva (`provider.modality`). Cada lectura guarda su `meta`: `latency_ms`, `edited`, `attempts`, `fallback_used`, `transcript_raw` y `transcript_final`, según la sección 9 de la guía de cheuquel.

### Prompts: regla de tolerancia a errores de transcripción

Texto de la guía de cheuquel (sección 5). Agregarlo a la lista `Rules:` de **`interpret_answer.prompt`** y de **`whatif_extract.prompt`**:

```
- The user's text may come from speech transcription.
  Tolerate small transcription errors and do not treat
  them as ambiguity unless they change the meaning.
```

### Pruebas propias (`tests/test_speech_integration.py`, sin micrófono ni Whisper)

Usar `FakeInputProvider` de `tests/fakes.py` (copiado) con `modality="speech"`:

- `Conversation.collect_answer` con un proveedor falso y un LLM falso: la respuesta del proveedor llega al prompt de interpretación y `input_log` guarda la modalidad `speech` y la `meta`.
- `read_choice` usa el teclado aunque el proveedor sea de voz: parchear `builtins.input` y verificar que el proveedor falso **no** recibe esa lectura.
- `WhatIfDialog` con un proveedor de voz falso: la invitación y la confirmación van por teclado (`builtins.input`) y la pregunta va por el proveedor.
- `create_input_provider("xyz")` → `ValueError`. `main.py` lo convierte en un mensaje sin traceback; probarlo si es sencillo, o dejarlo para la prueba manual.
- Ambos prompts contienen la regla de transcripción.
- Todas las pruebas anteriores, las de M1–M7 y las copiadas de cheuquel, pasan.

Commit sugerido: `feat(speech): wire the input provider into the interview and record the input modality`

## Instalación y prueba manual (la hace el usuario)

1. `pip install -r requirements-speech.txt` en el venv del proyecto. PortAudio ya está instalado (`portaudio-19.7.0`, Fedora).
2. Nivel del micrófono: el comando de la sección 7 de la guía de cheuquel. `recorte %` debería quedar cerca de 0.
3. `INPUT_MODE=text python main.py`: debe comportarse igual que antes.
4. `INPUT_MODE=speech COUNTERFACTUALS=on python main.py` con Vivifrail v1. Responder hablando y hacer una pregunta "¿qué pasaría si…?" por voz. El primer arranque descarga el modelo (unos 500 MB).
5. Guardar el JSON y una captura de consola como evidencia para M10: el bloque `input`, con `modality: "speech"` y su `meta`.
6. Probar `INPUT_MODE=speech` sin micrófono, o desinstalando sounddevice en otro venv. Debe volver al teclado con aviso, y la sesión debe registrar `modality: "text"` con `mode_configured: "speech"`.

## Para la documentación (M10)

- **Mejora que se usa:** cheuquel, rama `cheuquel`, archivos y commits de la tabla del bloque 1, copiados sin cambios.
- **Cambios propios para integrarla:** el proveedor inyectado en `Conversation.read`, `read_choice` para opciones cortas, el registro de la modalidad en la sesión y la regla de transcripción en un segundo prompt, que cheuquel no tenía.
- **Observaciones para cheuquel:**
  - sus textos usan "tú" y la aplicación usa "usted";
  - en un diálogo que termina con "Enter", la voz obliga a grabar silencio, y por eso se agregó `read_choice`;
  - `make_conversation` de `fakes.py` asume otra firma de `Conversation`.
- **Quién usa nuestra mejora:** "—", hasta que alguien la pida (decisión del usuario).
