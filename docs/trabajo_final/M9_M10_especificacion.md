# Especificación M9 (robustez) + M10 (documentación)

Repo: `~/Escritorio/Universidad/tree_based_recommender`, rama `CICARELLI` (M8 hecho, commit `940aa0b`, 148 pruebas OK, ya subida a GitLab).
**No hacer commits**: el usuario los hace. Detenerse al final de M9 y al final de M10 y proponer los mensajes.
**Orden:** primero M9 (código), después M10 (documentación), porque M10 cita el número final de pruebas y el comportamiento ante fallos.

---

# M9 — Robustez ante fallos del LLM

**Problema (viene del proyecto base).** Durante la entrevista, si el LLM devuelve un JSON roto, un `value` que no está permitido o un `status` desconocido, `Conversation.collect_answer` lanza `ValueError` y el programa se cae a mitad de la entrevista. Si OpenRouter no responde (timeout, 429, 5xx), `requests` también lanza una excepción y se pierde todo, incluida la decisión del árbol si el fallo ocurre en el recomendador. Con una persona mayor es justo lo que no debe pasar.

**Atributos de calidad.** Tolerancia a fallas y disponibilidad: degradación controlada, con la decisión del árbol siempre disponible.

## 1. Salida inválida del LLM = una aclaración más (`components/conversation.py`)

- En `collect_answer`, si al interpretar ocurre alguno de estos casos: JSON que no se puede leer (`json.JSONDecodeError`/`ValueError` de `parse_json`), `status == "determined"` con un valor fuera de `allowed_values`, o un `status` desconocido:
  - **no lanzar**: tratarlo como `need_clarification`;
  - cuenta para `MAX_CLARIFICATIONS`. Al agotarse, se usa el camino `_indeterminate(...)` que ya existe, con la evidencia "No fue posible interpretar la respuesta".
- Si `clarify()` también devuelve una salida inválida, usar una **pregunta de aclaración determinista** construida desde el árbol. Por ejemplo: "¿Podría responderlo de otra forma? Las opciones son: <labels o valores, con sus `value_hint` si existen>". Debe ser genérica, sin dominio.
- Registrar el incidente en el historial como una entrada `system` (por ejemplo, "Salida del LLM no válida; se pidió una aclaración"), para que quede trazado en la sesión.

## 2. Reintentos ante fallos de red (`components/llm_client.py`)

- Reintentar ante `requests.Timeout`, `requests.ConnectionError` y respuestas HTTP 429 o 5xx: **2 reintentos** con espera creciente (1 s y 2 s). Las esperas deben poder anularse en las pruebas, por ejemplo con un parámetro `sleep=time.sleep` inyectable.
- Los errores 4xx distintos de 429 (por ejemplo, una clave inválida) **no** se reintentan.
- Si se agotan los reintentos, lanzar una excepción propia, `LLMUnavailableError`, con un mensaje legible.

## 3. Degradación controlada en `main.py`

- **Durante la entrevista** (`engine.run`): capturar `LLMUnavailableError`. Mostrar "No fue posible contactar al servicio de lenguaje. La entrevista se detuvo; se guardó la sesión parcial." y guardar la sesión con las respuestas obtenidas y un campo `"error"`. No mostrar traceback.
- **En el recomendador**, cuando el árbol ya decidió: si el LLM no está disponible, mostrar una **recomendación determinista**, construida con `describe_path(result)` y la `description` de la hoja. Avisar: "(recomendación generada sin el asistente de lenguaje: proviene directamente del árbol de decisión)". Guardar `"recommendation_source": "llm" | "arbol"` en la sesión. Aporte propio: como el árbol decide, la recomendación nunca se pierde.
- **Contrafactuales:** la sensibilidad (M7a) no usa LLM y sigue funcionando. El diálogo de M7b ya maneja los fallos.
- **Interrupción con Ctrl+C** (`KeyboardInterrupt`) en cualquier punto: mensaje breve y guardado de la sesión parcial, sin traceback.

## 3b. Dos bugs de usabilidad del "¿qué pasaría si…?" (detectados en la prueba manual)

1. **Un cambio igual a la respuesta actual se informa como "No entendí".** En el caso comparativo de v2 la persona ya respondió `riesgo_caidas = no`, y luego preguntó "¿y si no me hubiera caído?". `_validate` descarta ese cambio, como corresponde, pero se muestra `UNCLEAR`, cuyo ejemplo es justo esa pregunta.
   - Distinguir el caso en `WhatIfDialog`: si todos los cambios propuestos son válidos pero coinciden con las respuestas actuales, mostrar "Eso ya coincide con su respuesta: «Riesgo de caídas = no». Su recomendación sería la misma (<decisión actual>). Pruebe imaginando una respuesta distinta.".
   - En la entrada de la sesión, registrar `"outcome": "same_as_current"`, para que no se confunda con `unclear`.
   - El ejemplo de `UNCLEAR` no debe sugerir un cambio que quizás ya coincide con la respuesta. Usar un ejemplo neutro o tomarlo del árbol: el `label` del primer campo, sin valor.
2. **El texto de la pregunta dice "Escriba o diga" aunque la voz esté apagada.** Hacer que dependa de la modalidad del proveedor (`conversation.input_provider.modality`): `"text"` → "Escriba su pregunta: "; `"speech"` → "Diga su pregunta: ". El proveedor de voz luego muestra "Presiona Enter para comenzar a hablar…".

3. ✅ **Ya corregido en la sesión de análisis (commit `1ded7ba`): el LLM no veía lo que la persona dijo.** En la sesión `20261210_231505` (`riesgo_caidas = si` por "me caí dos veces y no camino lento"), "¿y si no me hubiera caído?" dio `unclear` dos veces. El LLM explicó: "no haberse caído no basta, podría caminar lento o tener TUG alta", porque solo recibía `riesgo_caidas = si`. Arreglo: `_extract` recibe `result` y arma las respuestas actuales con `_describe_answers_with_evidence` (agrega "what the person reported: <evidencia>"), y `whatif_extract.prompt` tiene una regla nueva: los criterios no reportados cuentan como ausentes. Verificado con el LLM real (3/3 → `no`; con "camina lento" se mantiene `si`) y con la prueba `test_extraction_prompt_includes_reported_evidence` (149 pruebas OK). **No rehacer.** Ojo con el punto 1: si el LLM propone el mismo valor (caso "camina lento"), debe caer en `same_as_current`, no en `UNCLEAR`.

Pruebas: un cambio igual a la respuesta actual → mensaje y `outcome` correctos, sin recorrer el motor con cambios; el texto de la pregunta para un proveedor falso de texto y uno de voz.

Commit sugerido (aparte del de robustez): `fix(explain): tell apart unchanged what-if answers and adapt the prompt to the input modality`

## 4. Pruebas (`tests/test_robustness.py`, sin red)

- LLM falso que devuelve un JSON roto y luego uno válido: la entrevista continúa y pide aclaración, sin excepción.
- Un valor no permitido y luego uno válido: igual.
- Siempre inválido: termina en `indeterminate` tras `MAX_CLARIFICATIONS`, y el historial registra los incidentes.
- `clarify` inválido: se muestra la pregunta determinista, que contiene las opciones.
- `LLMClient` con `requests.post` simulado: un 503 seguido de un 200 → éxito tras un reintento; tres 503 → `LLMUnavailableError`; un 401 → sin reintento; las esperas están anuladas.
- Recomendador no disponible: la sesión trae `recommendation_source == "arbol"` y el texto contiene la decisión y la descripción.
- Las 148 pruebas anteriores siguen pasando.

**Atribución.** La idea de tratar una salida inválida como aclaración y de reintentar ante 429/5xx también aparece en RIOS; se cita. Propio: la aclaración determinista desde el árbol y la recomendación determinista cuando el LLM no está.

Commit sugerido: `feat(robustness): tolerate invalid LLM output and outages without losing the tree decision`

---

# M10 — Documentación

## Decisiones (tomadas por el usuario)

- **No reescribir `README.md`.** La documentación de la rama va en `docs/`.
- Al **final** del README se agrega una sección corta, **sin tocar el texto del profesor**, con cada punto de la rúbrica → enlace a `docs/USO.md`, más la línea de quién usa a quién. La rúbrica 6 exige que eso esté en el README.
- "Quién usa mi mejora": **"—"** (nadie la ha pedido todavía).
- Incluir una guía de portabilidad de la mejora propia, al estilo de la guía de cheuquel.

## Estilo (inspirado en el **tono** de cheuquel; no copiar su estructura)

- Español, tuteo e imperativo directo hacia quien lee la documentación ("Edita `.env`", "Ejecuta…"). Los textos **de la aplicación** para la persona mayor usan "usted": citarlos tal cual.
- Frases cortas y técnicas, sin adjetivos de venta.
- Valores concretos: defaults, valores permitidos y mensajes de consola citados textualmente.
- Decir siempre qué pasa cuando algo falla o falta: fallback y mensaje que se ve.
- Notas breves que justifican las decisiones no obvias ("Nota sobre…").
- Marcar qué es del proyecto base, qué es nuevo y qué viene de otra rama (rama y commit).

## Archivos

### 1. `docs/USO.md`: guía de la rama

Estructura propia. Contenido mínimo:

1. **Qué es.**
   - Recomendador de un plan semanal de ejercicio para personas de 60 años o más, basado en Vivifrail.
   - Propuesta aprobada por el profesor: el prototipo RecomendAPI y la propuesta "Recomendador de ejercicio explicable para adultos mayores".
   - Aviso: prototipo exploratorio, no diagnostica, usa datos ficticios, y las respuestas se envían a OpenRouter.
   - Principio: **el árbol decide; el LLM interpreta y redacta**.
2. **Instalación y ejecución.**
   - venv, `requirements.txt` y `requirements-speech.txt` (opcional; PortAudio).
   - `cp .env.example .env`.
   - Ejecutar desde la raíz con `./venv/bin/python main.py`.
3. **Variables de entorno.** Tabla con variable, valor por defecto, valores permitidos y propósito: `OPENROUTER_*`, `PMML_FILE`, `COUNTERFACTUALS`, `INPUT_MODE`, `STT_MODEL`, `STT_LANGUAGE`.
4. **Árboles.**
   - Tabla v1/v2 con estrategia, niveles y hojas (3/15 y 4/22) y el árbol original del profesor (1/5), que sigue siendo compatible.
   - Cómo intercambiarlos con `PMML_FILE`.
   - El **caso comparativo** (v1 `evaluacion_pendiente` frente a v2 `C`).
   - Las decisiones de dominio V1–V3 (riesgo de caídas indeterminado = conservador; contraindicación indeterminada → `verificar_contraindicaciones`; cribado por marcha).
   - Qué es de Vivifrail y qué es supuesto.
   - La **evolución del árbol**: la pregunta de caídas, antes y después, con las dos huellas SHA-256 y las sesiones de evidencia.
5. **Arquitectura y cambios.** Una tabla por mejora: **problema → cambio → atributo de calidad → commit(s)**.
   - M1 `7766b35`, M2 `039b10c`, M3 `724982a`, M4 `7cd5f2e`, M5 `b0474c3`/`5a81c5a`/`500ab67`, M6 `b2a95e2`, M7 `3d2369d` + `e8739a4` + `1ded7ba`, M8 `b6d69d1`/`940aa0b`, M9 (sus dos commits: 3b y robustez) y el fix del prompt neutral; verificar los hashes con `git log --oneline`.
   - Incluir un diagrama de texto del flujo: entrada (teclado o voz) → Conversation (LLM interpreta) → TreeEngine (decide) → Recommender (LLM redacta) → contrafactuales → sesión JSON.
   - Mencionar: el validador por reglas (abierto/cerrado; `rule_value_hints` se agregó sin tocar `validate()`); la huella SHA-256; el punto único de lectura; "M6 no tocó Python".
   - **Nota sobre M7:** quedó en un solo commit, así que describir sus piezas por separado: `counterfactual.py`, `fidelity.py`, `what_if_dialog.py` y `Conversation.read`.
6. **Mejora propia: explicabilidad contrafactual.**
   - Qué hace (sensibilidad y "¿qué pasaría si…?"), con un ejemplo real de salida tomado de una evidencia.
   - Cómo se activa (`COUNTERFACTUALS`).
   - Roles: el LLM propone, la persona confirma, el árbol decide y el LLM redacta con comprobación de fidelidad o plantilla.
   - Limitación de las decisiones de una sola letra.
   - Literatura: Mathur et al., CHI '26; Xiao et al., ENASE '26.
7. **Mejora que uso: entrada por voz de cheuquel.**
   - Rama `cheuquel`; tabla de archivos con su commit de origen (ver `M8_especificacion.md`), **copiados sin cambios**.
   - Cambios propios para integrarla: proveedor inyectado en `Conversation.read`, `read_choice`, registro en la sesión y la regla de transcripción también en `whatif_extract`.
   - Cómo activarla y cómo se ve en la sesión (bloque `input`).
   - Observaciones para cheuquel: tuteo frente a "usted"; "Enter para terminar" con voz; `make_conversation`.
8. **Quién usa mi mejora:** "—", y un enlace a la guía de portabilidad.
9. **Pruebas.** Comando, número total y qué cubren (por archivo, en una línea cada uno). Indicar que no usan red ni clave.
10. **Evidencias.** Enlace a `docs/evidencias/README.md`.
11. **Limitaciones y supuestos.** Bandas SPPB → letra por verificar con la guía oficial; supuestos R2′/R4/R5; fidelidad con letras; `.env` relativo a la raíz; privacidad de OpenRouter.
12. **Atribución y referencias.** RIOS (pasada única de prompts, metadatos en PMML, lector endurecido, `enumerate_paths`, ideas de robustez); DIAZ/Torres (contrato `needs_answer`/`pending_node`); cheuquel (voz); Vivifrail; los papers citados.

### 2. `docs/portar_mejora_contrafactual.md`: guía de portabilidad de la mejora propia

- **Qué hace** (un párrafo) y **qué necesita del motor** (el contrato):
  - `traverse(answers: dict)` y `run(ask)`, que devuelven `status/leaf/decision/path`, con `needs_answer` + `pending_node`;
  - cada paso de `path` con `node`, `input_field`, `answer` y `selected_branch`;
  - `get_node`, `get_node_info`, `get_allowed_values` y `get_question`;
  - opcionales: `get_label`, `get_fields_info` y `get_target_values`, con su comportamiento por defecto si faltan.
- **Dos niveles de adopción:**
  - **solo sensibilidad:** copiar `counterfactual.py`, sin LLM;
  - **completo:** agregar `fidelity.py`, `what_if_dialog.py` y los dos prompts. Requiere `Conversation.read`/`read_choice`/`collect_answer`/`parse_json` y un LLM con `ask(prompt)`.
- Archivos a copiar con el commit de origen, `config.py` (`COUNTERFACTUALS` y `MAX_WHAT_IF`) y el fragmento de `main.py`.
- Verificación: qué debe verse en consola y en la sesión (`counterfactuals` y `what_if`).
- Problemas frecuentes, por ejemplo un motor que reutiliza la respuesta de la raíz (el defecto del proyecto base).
- Tabla para reportar el uso: estudiante, rama, fecha y resultado.

### 3. `docs/evidencias/`

- Copiar desde `results/sessions/` (que git ignora) las sesiones elegidas, con **nombres descriptivos**. Antes de copiar cada una, **revisar que no contenga la clave ni datos reales**; solo deben ser datos ficticios.
- `docs/evidencias/README.md`: una tabla con archivo, qué demuestra, árbol, huella y resultado.
- Sesiones disponibles hoy, para usarlas si no hay una mejor:

| Archivo actual | Árbol (huella) | Qué muestra | Nombre sugerido |
|---|---|---|---|
| `20261210_213345.json` | v1 (`f5c4c926`) | Caso comparativo en v1: SPPB desconocido → `evaluacion_pendiente` | `v1_caso_comparativo.json` |
| `20261210_213822.json` | v2 (`be52802e`, **antes** del fix TUG) | Riesgo de caídas `indeterminate` solo por no conocer la TUG → D | `v2_caidas_antes_fix_tug.json` |
| `20261210_222915.json` | v1 (`ef58955b`) | SPPB 7–9 + caídas → C+, con análisis de sensibilidad | `v1_sensibilidad_C+.json` |

- Sesiones generadas por el usuario el 10-12 (verificadas; ninguna contiene `sk-or`):

| Archivo actual | Árbol (huella) | Qué muestra | Nombre sugerido |
|---|---|---|---|
| `20261210_230423.json` | v2 (`78e4209b`, **después** del fix TUG) | Caso comparativo en v2 → `C`, con `riesgo_caidas = no`. Comparar con `20261210_213345` (v1 → `evaluacion_pendiente`) y con `20261210_213822` (huella de v2 antes del fix) | `v2_caso_comparativo_despues_fix_tug.json` |
| `20261210_230814.json` | v1 (`ef58955b`) | Voz configurada, Hugging Face respondió 429 → vuelta al teclado: `input.modality = "text"` con `mode_configured = "speech"` | `voz_fallback_teclado.json` |
| `20261210_231008.json` | v1 (`ef58955b`) | Voz funcionando: 4 lecturas por voz, ~2 s de latencia; Whisper transcribió "tujo" por "TUG" y el LLM igual interpretó `riesgo_caidas = no` (regla de transcripción) | `voz_tolerancia_transcripcion.json` |
| `20261210_231505.json` + `consola_voz_whatif.txt` | v1 (`ef58955b`) | Bug 3b.3: "¿y si no me hubiera caído?" → `unclear` (antes del arreglo). Útil como evidencia de "antes" | `what_if_antes_fix_evidencia.json` |

- **Falta un what-if aplicado; lo genera ESTA sesión, no el usuario** (el usuario no hará más pruebas manuales). Después de M9 y antes de escribir `docs/evidencias/`, ejecutar con entrada de texto y respuestas por tubería (usa el LLM real de OpenRouter):

  ```bash
  printf 'No, no tengo problemas de salud\n\nSaqué cinco en el SPPB\n\nSí, me caí dos veces este año\n\ns\n¿y si no me hubiera caído?\ns\nn\n' \
    | INPUT_MODE=text PMML_FILE=tree/vivifrail_sppb_v1.pmml ./venv/bin/python -u main.py 2>&1 \
    | tee results/sessions/consola_what_if_aplicado.txt
  ```

  Ajustar las líneas vacías (`\n\n` = confirmar con Enter) a lo que pida realmente la entrada de texto; revisar primero `components/input_provider.py` y `Conversation.read`. Esperado: B+ y luego un `what_if` con `applied: true`, `before.decision = "B+"` y `after.decision = "B"`. Si el LLM pide aclaración o el resultado no es ese, no inventar: repetir una vez y, si sigue fallando, documentar lo obtenido. Nombre: `what_if_B+_a_B.json` + `consola_what_if_aplicado.txt`. En `docs/evidencias/README.md`, indicar que esta corrida fue con teclado y entrada automatizada, y que la de voz es `voz_tolerancia_transcripcion.json`.
- Pendiente original (identificarlas por contenido en `results/sessions/`):
  - **v2 caso comparativo después del fix TUG**: `v2_caso_comparativo_despues_fix_tug.json`. Debería dar `C`, con `riesgo_caidas = no`.
  - **"¿qué pasaría si…?"**: `what_if_*.json`, con `what_if` no vacío.
  - **voz**: `voz_*.json`, con `input.modality == "speech"`, más una captura de consola si el usuario la entrega.
- Las sesiones de `tree/architecture_tree.pmml` y del fixture **no** se copian.

### 4. Sección al final de `README.md`

Sin modificar nada anterior. Agregar al final:

```markdown
---

# Entrega — rama `CICARELLI` (Ian Cicarelli)

Recomendador de ejercicio para personas mayores basado en Vivifrail. Detalle completo en [docs/USO.md](docs/USO.md).

1. Problema aprobado por el profesor: … → [USO §1](docs/USO.md#…)
2. Rama del proyecto base: `CICARELLI`.
3. Dos PMML intercambiables por `.env`: … → [USO §4](…)
4. Mejora de calidad de IA: explicabilidad contrafactual → [USO §6](…)
5. Mejora de otro estudiante que uso: entrada por voz de **cheuquel** (rama `cheuquel`) → [USO §7](…). Quién usa mi mejora: —.
6. Cambios y mejoras documentados: [docs/USO.md](docs/USO.md) y [guía de portabilidad](docs/portar_mejora_contrafactual.md).
```

- Las anclas deben coincidir con los títulos reales de `USO.md`. Verificarlas.

## Criterios de aceptación de M10

- `git diff` de `README.md` muestra **solo líneas agregadas al final**.
- Todos los enlaces relativos apuntan a archivos y secciones que existen.
- Los hashes, conteos de pruebas, niveles y hojas citados coinciden con el repo. Verificarlos con comandos, no de memoria.
- Ninguna evidencia contiene la clave de OpenRouter (`grep -ri "sk-or" docs/` vacío).

Commits sugeridos:
1. `docs: add branch guide, counterfactual porting guide and session evidence`
2. `docs(readme): append delivery summary with links to the branch guide`
