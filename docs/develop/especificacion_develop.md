# Especificación de la rama `develop`: RecomendAPI con árbol PMML

Repositorio: `~/Escritorio/Proyectos-Portafolios/RecomendAPI`, rama **`develop`**. `main` no se toca: conserva la versión con reglas en Python y Gemini, para comparar ambas.
Referencia de diseño (solo lectura): `~/Escritorio/Universidad/tree_based_recommender`, rama `CICARELLI`, y sus especificaciones en `docs/trabajo_final/`.

**Reglas para la sesión que implementa:**
- **No hagas commits.** Los hace el usuario, uno por hito. Al terminar cada hito, detente, informa cuántas pruebas pasan y propón el mensaje de commit.
- **Reescribe el código; no lo copies** de `tree_based_recommender`. Su motor base y sus prompts vienen del repositorio del profesor. Sigue la misma arquitectura, pero con código propio.
- **Excepción:** los dos PMML de Vivifrail (`tree/vivifrail_sppb_v1.pmml` y `tree/vivifrail_cribado_v2.pmml`) son del usuario. Cópialos y cambia el `extender` de `architecture-recommender` a `recomendapi`.
- **La entrada por voz es una implementación propia.** No copies ni mires `components/speech_input.py` ni `components/input_provider.py` del otro repositorio.
- Las pruebas no usan red ni claves. Los PMML se validan al cargar.

## Decisiones (tomadas por el usuario el 11-12-2026)

| # | Decisión |
|---|---|
| E1 | Forma: **API FastAPI y la interfaz web**, como `main`. El **árbol PMML decide**; el LLM interpreta y redacta |
| E2 | LLM: **OpenRouter por ahora**, con la clave del usuario, que es para investigar. El proveedor debe poder cambiarse con `LLM_PROVIDER=openrouter|gemini` |
| E3 | Voz: **implementación propia** (faster-whisper local, opcional) |
| E4 | Código: **reescrito**, con la misma arquitectura que el trabajo del ramo |
| E5 | `main` queda intacta. La comparación entre ramas se documenta en `docs/comparacion_main_develop.md` (hito D9) |

## Principio

**El árbol decide; el LLM interpreta y redacta; la persona confirma.** El LLM nunca elige la rama ni la recomendación. Lo que propone se valida contra los valores permitidos del árbol y la persona lo confirma antes de aplicarlo, igual que en `main` con `/api/extract`.

## Estructura objetivo

```
app/
  main.py                 FastAPI: rutas y manejo de errores
  config.py               lectura de .env (sin efectos al importar)
  tree/
    engine.py             TreeEngine: lectura del PMML, traverse(answers), run(ask), fingerprint
    validator.py          reglas de validación (lista RULES, abierto/cerrado), load_tree()
  llm/
    base.py               interfaz LLMClient.ask(prompt, system="") y LLMUnavailableError
    openrouter.py         cliente OpenRouter
    gemini.py             cliente Gemini (google-genai)
    factory.py            create_llm(provider) desde LLM_PROVIDER; None si no hay clave
    retry.py              reintentos compartidos por ambos clientes
  prompting.py            render_prompt (reemplazo en una sola pasada), format_domain, format_value_hints
  interview.py            interpretar una respuesta y pedir aclaraciones (salida inválida = aclaración)
  recommender.py          redacción por el LLM; recomendación determinista si no hay LLM
  counterfactual.py       sensibilidad (sin LLM), what_if, compare
  fidelity.py             comprobación de fidelidad y plantilla
  speech.py               transcripción local opcional (faster-whisper)
  sessions.py             registro de sesión JSON
prompts/                  interpret, clarify, recommend, whatif_extract, whatif_explain (*.prompt)
tree/                     PMML de Vivifrail v1 y v2
static/index.html         interfaz web
tests/
results/sessions/         en .gitignore
```

`app/rules.py`, `app/models.py`, `app/catalog.py` y `app/llm.py` de `main` se **eliminan en develop** (D0). El catálogo puede volver en D8.

## API (sin estado: el cliente guarda las respuestas confirmadas)

El motor sigue el contrato de `traverse(answers)`: con las respuestas confirmadas hasta ahora, devuelve la decisión o el nodo que falta (`needs_answer` + `pending_node`). Así el servidor no guarda estado de la entrevista.

| Método | Ruta | Entrada → salida |
|---|---|---|
| GET | `/api/meta` | Árbol activo (nombre, huella, niveles, hojas, dominio), proveedor LLM y si está disponible, voz disponible, `COUNTERFACTUALS` |
| POST | `/api/next` | `{answers}` → `{status: "needs_answer", node, question, label, allowed_values, value_hints}` o el resultado final (`completed`/`undetermined`…) con `path` |
| POST | `/api/interpret` | `{node_id, text, clarifications: [...]}` → `{status: "determined"|"indeterminate", value, evidence}` o `{status: "need_clarification", question}`. **No aplica nada**: la UI muestra "Respuesta interpretada" y la persona confirma |
| POST | `/api/recommend` | `{answers, conversation, input_modalities}` → recorre el árbol de nuevo en el servidor (el cliente no puede inyectar una decisión), redacta y guarda la sesión. Devuelve `{result, recommendation, recommendation_source: "llm"|"arbol", sensitivity?, session_id}` |
| POST | `/api/whatif/extract` | `{answers, text}` → cambios **propuestos** o `unclear`/`out_of_scope`/`same_as_current` |
| POST | `/api/whatif` | `{answers, changes, text}` → `{before, after, narration, source: "llm"|"plantilla", needs_answer?}`. Si la rama nueva necesita un dato que no se preguntó, devuelve `needs_answer` con la pregunta, y la UI la hace con el mismo flujo |
| POST | `/api/transcribe` | audio (multipart) → `{text, duration_s}`. Si la voz no está instalada → **503** con un mensaje, y la UI oculta el micrófono |

Errores: un valor fuera de `allowed_values` o un nodo inexistente → **422**. Un LLM caído → la entrevista devuelve **503** con el mensaje "No fue posible contactar al servicio de lenguaje", y `/api/recommend` usa la recomendación del árbol.

## Hitos (un commit cada uno)

### D0 — Base de develop
- Eliminar el motor de reglas de `main` (ver Estructura). Agregar `app/config.py`, `.env.example` y `requirements.txt`, más `requirements-speech.txt` aparte.
- Variables: `LLM_PROVIDER` (por defecto `openrouter`), `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `PMML_FILE` (por defecto `tree/vivifrail_sppb_v1.pmml`), `COUNTERFACTUALS` (`on`/`off`), `STT_MODEL`, `STT_LANGUAGE` (`es`), `MAX_CLARIFICATIONS` (2) y `MAX_WHAT_IF` (5).
- `.gitignore`: agregar `results/`.
- Commit: `chore(develop): start the PMML tree architecture branch`

### D1 — Motor PMML, validador y árboles
- `TreeEngine`: lector XML endurecido (sin entidades externas); `traverse(answers)` y `run(ask)`. Cada nodo usa su propio `input_field`. Estados: `completed`, `needs_answer`, `undetermined`, `invalid_value`, `no_matching_branch`. Cada paso del `path` registra `node`, `question`, `input_field`, `answer`, `evidence` y `selected_branch`. Huella SHA-256.
- Lectura de las extensiones `domain`, `question`, `label`, `input_field`, `allowed_values`, `value_hint:<v>` y `description`. Además: `get_fields_info()`, `get_target_values()` y `enumerate_paths()`.
- `validator.py`: una lista `RULES` de funciones; `validate()` las recorre y junta **todos** los errores. `load_tree()` lanza `TreeValidationError` con la lista completa.
- Copiar los dos PMML (ver Reglas).
- Pruebas: los dos árboles son válidos (v1: 3 niveles y 15 hojas; v2: 4 niveles y 22 hojas; verificarlo con el código); un PMML roto informa todos sus errores; caso comparativo (SPPB "no sé", marcha intermedia, sin caídas: v1 → `evaluacion_pendiente`, v2 → `C`); una TUG desconocida no cuenta como riesgo.
- Commit: `feat(tree): add PMML engine, rule-based validator and Vivifrail trees`

### D2 — Capa LLM intercambiable
- `LLMClient.ask(prompt, system="")` con temperatura 0. Dos implementaciones: OpenRouter (`requests`) y Gemini (`google-genai`). `create_llm()` elige según `LLM_PROVIDER`. Sin clave, devuelve `None` y `/api/meta` lo informa.
- `retry.py`: 2 reintentos (1 s y 2 s, espera inyectable) ante timeout, error de conexión, 429 y 5xx. Otro 4xx o una respuesta mal formada → `LLMUnavailableError`, sin reintentos.
- `prompting.render_prompt`: reemplaza los marcadores en una sola pasada. Los prompts son **genéricos**: no contienen texto del dominio, que sale del PMML. Una prueba lo verifica buscando palabras del dominio en `prompts/`.
- Pruebas con `requests`/genai simulados: un 503 seguido de un 200; tres 503; un 401; cambio de proveedor.
- Commit: `feat(llm): add swappable OpenRouter/Gemini client with retries`

### D3 — Entrevista por la API
- `/api/next` e `/api/interpret`. Un JSON roto, un valor no permitido o un estado desconocido valen como una aclaración más. Si la aclaración también sale inválida, se usa una pregunta generada desde el árbol: "¿Podría responderlo de otra forma? Las opciones son: …". Al agotar `MAX_CLARIFICATIONS`, la respuesta queda `indeterminate` con la evidencia "No fue posible interpretar la respuesta".
- El prompt de interpretación incluye la regla de transcripción: tolerar errores pequeños de transcripción de voz.
- Pruebas con un LLM falso para cada caso.
- Commit: `feat(api): run the interview over the PMML tree with LLM interpretation`

### D4 — Recomendación y sesión
- `/api/recommend`: el LLM redacta a partir de `describe_path(result)` y de la `description` de la hoja. Si no hay LLM o falla, se usa la recomendación determinista, con el aviso "(recomendación generada sin el asistente de lenguaje: proviene directamente del árbol de decisión)".
- Sesión JSON en `results/sessions/` con `timestamp`, `tree` (archivo, nombre, huella, niveles, hojas), `answers` (`path` con la evidencia), `decision`, `conversation`, `recommendation`, `recommendation_source`, `counterfactuals`, `what_if`, `input` (modalidad de cada respuesta) y `llm` (proveedor y modelo).
- Commit: `feat(api): narrate the tree decision and record traceable sessions`

### D5 — Explicabilidad contrafactual
- Sensibilidad sin LLM: para cada respuesta, recorrer el mismo árbol con los demás valores permitidos, incluido "no sé". Se incluye en `/api/recommend` si `COUNTERFACTUALS=on`.
- "¿Qué pasaría si…?":
  - `extract` recibe las respuestas **junto con lo que la persona dijo** (la evidencia). Los criterios que no se mencionaron cuentan como ausentes.
  - `_validate` separa los cambios reales de los que son `same_as_current`.
  - El ejemplo de `unclear` es neutro y sale del árbol: "¿y si cambiara mi respuesta sobre <label>?".
  - `whatif` recorre el árbol con los cambios. La narración pasa por la comprobación de fidelidad: los hechos incluyen el texto del dominio, y una decisión o un número que no viene del árbol la rechaza. Si se rechaza, se usa la plantilla.
- Pruebas: B+ → B al quitar las caídas (SPPB 4–6); `same_as_current`; narración infiel → plantilla; narración fiel que cita el dominio → aceptada.
- Commit: `feat(explain): add counterfactual sensitivity and what-if over the tree`

### D6 — Interfaz web
- Reescribir `static/index.html` en HTML/JS puro, con letra grande y una pregunta por pantalla.
- Flujo: pregunta → texto libre → "Respuesta interpretada: …" con [Confirmar] [Corregir] → siguiente. Al final: la recomendación, su fuente, la tabla de sensibilidad y la caja "¿Qué pasaría si…?", que también pide confirmación.
- Los textos para la persona mayor van en "usted". Muestra siempre el aviso de prototipo exploratorio.
- Prueba manual: el usuario la hace una sola vez al final (D9).
- Commit: `feat(ui): conversational web interface over the tree`

### D7 — Voz propia
- `app/speech.py`: faster-whisper local, carga perezosa del modelo (`STT_MODEL`, por defecto `small`) y `language=STT_LANGUAGE`. Si el paquete no está instalado, `available() == False`.
- `/api/transcribe` recibe el audio grabado en el navegador (`MediaRecorder`, webm/ogg), lo transcribe y devuelve el texto. **El texto vuelve a la caja de respuesta para que la persona lo revise** antes de enviarlo a `/api/interpret`, que es la misma ruta del teclado. Ese es el punto único de lectura de develop.
- Cada respuesta registra su `modality` (`text`/`speech`) en la sesión.
- Pruebas: transcriptor falso; 503 si no está disponible; la modalidad queda registrada.
- Commit: `feat(speech): add local speech input with review before interpretation`

### D8 — (opcional, decidir al llegar) Plan semanal desde el catálogo
- El árbol entrega el pasaporte. Un constructor determinista (R4–R6 de `main`: minutos, sesiones y rotación sobre el catálogo) arma el plan semanal, para que la salida de develop sea comparable con la de `main`.
- Commit: `feat(plan): build the weekly plan from the tree's passport`

### D9 — Documentación y comparación
- `README.md` final, con el estado real (el README actual de develop describe el diseño y el avance).
- `docs/comparacion_main_develop.md`. Criterios:
  - quién decide (reglas en Python o árbol PMML);
  - costo de cambiar una regla o de cambiar de dominio;
  - rol del LLM y garantías;
  - explicabilidad;
  - tolerancia a fallas;
  - pruebas: número y cobertura;
  - latencia por respuesta, medida, no estimada;
  - trazabilidad.
  - Una tabla con el mismo caso ficticio ejecutado en ambas ramas.
- Commit: `docs: document develop and compare it with main`

## Criterios de aceptación generales
- `pytest -q` pasa sin red y sin `.env`.
- `grep -ri "sk-or\|AIza" .` sin resultados fuera de `.env`.
- Ningún archivo copiado de `tree_based_recommender`, salvo los dos PMML.
- El comportamiento de cada hito coincide con el README, que se actualiza en D9.
