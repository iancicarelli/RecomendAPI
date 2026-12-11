# Especificación M7 — Explicabilidad contrafactual (mejora propia, rúbrica 4)

Repo: `~/Escritorio/Universidad/tree_based_recommender`, rama `CICARELLI` (M5 hecho, commit `500ab67`, 70 pruebas OK).
**No hacer commits**: el usuario los hace. Detenerse al final de cada bloque y proponer el mensaje.
**No copiar código de otras ramas.** Nada del dominio Vivifrail en Python ni en los prompts; ya existe `tests/test_domain_neutral_code.py`.

## Idea y origen

Es la característica de la propuesta aprobada (PDF "recomendador de ejercicio explicable", secciones 2 y 4) y de RecomendAPI (`app/counterfactual.py`). **El LLM no decide.** Un contrafactual es **el mismo árbol PMML recorrido con una respuesta cambiada** (`TreeEngine.traverse`/`run` de M2), y luego se comparan las decisiones.

- **M7a, nivel 1:** análisis de sensibilidad automático y determinista. No usa LLM.
- **M7b, niveles 2 y 3:** "¿qué pasaría si…?" interactivo. El LLM propone el cambio, la persona confirma, el árbol decide y el LLM redacta la diferencia, con una comprobación de fidelidad que puede reemplazar su texto por una plantilla.

**Atributos de calidad.** Explicabilidad (calidad de IA, rúbrica 4); bajo acoplamiento (componentes aparte que solo usan la interfaz pública del motor y se activan desde `.env`); testabilidad (funciones puras); confiabilidad (el LLM interpreta y redacta, pero no decide).
**Literatura.** Mathur et al., CHI '26: contrafactuales como trabajo futuro. Xiao et al., ENASE '26: "analytics component for sensitivity analysis".

## Decisiones (tomadas por el usuario)

| # | Decisión |
|---|---|
| C1 | Extensión **opcional** `label` por nodo de decisión: nombre corto para la persona, por ejemplo "Riesgo de caídas". Si falta, se usa el `input_field` |
| C2 | `COUNTERFACTUALS` con valor por defecto `off` en `config.py` (mantiene el comportamiento base) y `on` en `.env.example`. Un solo interruptor para M7a y M7b |
| C3 | Máximo **5** preguntas "¿qué pasaría si…?" por sesión |

---

# M7a — Análisis de sensibilidad (sin LLM)

## A1. Motor: solo lectura (`components/tree_engine.py`)

- `get_label(node)`: extensión `label` o `None`. `get_node_info` agrega `"label"`.
- `get_fields_info()` → `{input_field: {"label", "question", "allowed_values", "value_hints"}}`, tomado del **primer** nodo de decisión de cada campo. Las copias son consistentes; lo garantiza la prueba de M5. M7b lo usa.
- `get_target_values()` → la lista de valores del campo objetivo, a partir de `get_data_fields()` y `get_target_field()`, que ya existen. M7b lo usa.

## A2. `components/counterfactual.py` (nuevo; funciones puras, sin `print` ni LLM)

```python
def answers_from(result) -> dict            # {input_field: answer} a partir de result["path"]

def what_if(engine, result, changes) -> dict
    # recorre el MISMO árbol con answers_from(result) actualizado con changes (nunca modifica result)
    # {
    #   "changes": {...},
    #   "before": {"decision", "leaf", "status"},
    #   "after":  {"decision", "leaf", "status", "pending_node", "pending_question"},
    #   "changed": before.decision != after.decision or before.status != after.status,
    #   "diverges_at": id del primer nodo donde los recorridos se separan, o None
    # }
    # pending_question: question del nodo pendiente si after.status == "needs_answer"

def sensitivity(engine, result) -> list
    # por cada paso de result["path"], probar cada valor de allowed_values distinto del respondido
    # (incluido indeterminate, para que se vea el criterio conservador), en el orden del PMML:
    # [{"node", "input_field", "label", "answered",
    #   "alternatives": [{"value", "decision", "status", "changed", "pending_question"}]}]
```

- **Las respuestas se identifican por campo**, así que se reutilizan en otras ramas. Ejemplo: si con SPPB 7–9 se respondió riesgo = sí, el contrafactual SPPB 4–6 usa esa respuesta y da B+ sin volver a preguntar. Documentarlo en el docstring porque es una propiedad deseada.
- Funciona con cualquier resultado que tenga `path`, aunque no esté `completed`.

## A3. Texto para la persona: `render_sensitivity(report, result)` en el mismo módulo

En español, trato de "usted", frases cortas. Formato guía (el diseño exacto queda a criterio de la implementación):

```
¿Qué cambiaría su recomendación?  (resultado actual: C+)

Riesgo de caídas (usted respondió «si»):
  • «no» → C  (cambia)
  • «no sé» → C+  (sin cambio)
Puntaje SPPB (usted respondió «7-9»):
  • «4-6» → B+  (cambia)
  • «10-12» → D  (cambia)
  • «no sé» → faltaría responder: ¿Sabe cuántos segundos tarda en caminar 6 metros…?
...
```

- `indeterminate` se muestra como «no sé». La etiqueta es `label`, o el `input_field` si falta.
- Se muestran solo el valor y la decisión (`score`); los `value_hint` son largos y no se incluyen.

## A4. Configuración y `main.py`

- `config.py`: `COUNTERFACTUALS = os.getenv("COUNTERFACTUALS", "off").strip().lower() == "on"` y `MAX_WHAT_IF = 5`, que usa M7b.
- `.env.example`: `COUNTERFACTUALS=on`, con un comentario.
- `main.py`:
  - **Reordenar:** mostrar la recomendación → si está activo, mostrar la sensibilidad → (M7b: diálogo) → **guardar la sesión al final**. Hoy la sesión se guarda antes de imprimir.
  - Sesión JSON: `"counterfactuals": sensitivity(...)` cuando está activo; omitir la clave o dejarla en `null` cuando está apagado.

## A5. Contenido PMML (ambos árboles Vivifrail)

Agregar `label` en **todas** las copias de cada nodo de decisión:

| Campo | label |
|---|---|
| `contraindicacion` | Contraindicaciones |
| `banda_sppb` | Puntaje SPPB |
| `riesgo_caidas` | Riesgo de caídas |
| `marcha_6m` | Marcha de 6 metros |

- Extender la prueba de consistencia de copias de M5 para que también compare `label`.
- Agregar `label` en algún nodo del fixture `multinivel_demo.pmml` y dejar al menos un nodo sin `label`, para probar el valor por defecto.

## A6. Pruebas (`tests/test_counterfactual.py`, sin LLM)

- Fixture genérico: `what_if` cambia la decisión; `what_if` sin cambio real da `changed=False`; `diverges_at` correcto; `result` no se modifica; dos llamadas dan el mismo resultado.
- Vivifrail v1, partiendo de `{no, 7-9, si}` → C+:
  - riesgo `no` → C;
  - riesgo `indeterminate` → C+ (sin cambio);
  - SPPB `10-12` → D;
  - SPPB `4-6` → B+, reutilizando riesgo = sí;
  - contraindicación `si` → `derivar_evaluacion_medica`;
  - contraindicación `indeterminate` → `verificar_contraindicaciones`;
  - SPPB `indeterminate` → `evaluacion_pendiente`.
- Vivifrail v2: SPPB `indeterminate` → `needs_answer` con `pending_question` de `marcha_6m`.
- `sensitivity`: un bloque por paso y alternativas en el orden del PMML, sin incluir el valor respondido.
- `render_sensitivity`: muestra «no sé», usa `label` y, si falta, el `input_field`; marca «cambia» o «sin cambio».
- Motor: `get_label`, `get_fields_info`, `get_target_values`.
- Las 70 pruebas previas siguen pasando.

Commits sugeridos:
1. `feat(tree): read optional node labels and expose fields and target values`: motor, `label` en los PMML, prueba de consistencia y fixture.
2. `feat(explain): add deterministic counterfactual sensitivity analysis`: `counterfactual.py`, config, `main` y pruebas.

---

# M7b — "¿Qué pasaría si…?" interactivo y comprobación de fidelidad

## B1. Un único punto de lectura en `Conversation` (preparación para M8)

- Agregar `Conversation.read(prompt)`, que devuelve `input(prompt).strip()`, y reemplazar con él los **dos** `input()` de `collect_answer` (líneas 143 y 197 actuales).
- **Todo lo nuevo de M7b lee a través de `conversation.read`.** En M8 la voz de cheuquel reemplazará solo este método y cubrirá también el "¿qué pasaría si…?" hablado.
- Las pruebas existentes que parchean `builtins.input` deben seguir funcionando sin cambios.

Commit sugerido: `refactor(interview): read user input through a single method`

## B2. `components/fidelity.py` (nuevo; puro, sin LLM)

```python
def check_narration(text, allowed_decisions, target_values, facts_text) -> list[str]
    # devuelve los motivos de rechazo (lista vacía = fiel)
```

1. **Decisiones ajenas:** ningún valor de `target_values` que no esté en `allowed_decisions` puede aparecer en `text`.
   - Búsqueda sensible a mayúsculas con límites, sin letras, dígitos ni `+` alrededor: `(?<![\w+])VALOR(?![\w+])` con `re.escape`.
   - **Limitación documentada:** los valores de un solo carácter (A, C, D) no se comprueban, porque generan falsos positivos en español ("A partir de…"). La protección principal es que la decisión la entrega el árbol.
2. **Números inventados:** todo número de `text` (`\d+(?:[.,]\d+)?`, tratando la coma como punto decimal) debe aparecer en `facts_text`, que reúne las descripciones de las hojas anterior y nueva, los valores cambiados con sus hints y el texto de la persona.

`template_narration(...)`: la plantilla determinista en español. Ejemplos: "Si «Riesgo de caídas» fuera «no», su recomendación pasaría de C+ a C. <descripción de C>" o "…seguiría siendo C+.".

## B3. `components/what_if_dialog.py` (nuevo; orquesta el diálogo)

`WhatIfDialog(engine, conversation, llm=None, domain=None, max_questions=MAX_WHAT_IF)` con `run(result) -> list[dict]`:

1. Pregunta, usando `conversation.read`: "¿Quiere saber qué pasaría si alguna de sus respuestas fuera distinta? Escriba su pregunta, o presione Enter para terminar." Un texto vacío termina el diálogo.
2. **Extracción:** prompt `prompts/whatif_extract.prompt` con `{domain}`, `{fields}` (de `get_fields_info()`: label, campo, valores y significados), `{current_answers}` y `{user_text}`. Responde **solo JSON**:
   - `{"status": "proposed", "changes": {"campo": "valor"}, "evidence": "..."}`
   - `{"status": "unclear"}`
   - `{"status": "out_of_scope"}`
3. **Validación**, como `validate_fields` de RecomendAPI: se descartan los campos que no existen en el árbol, los valores no permitidos para ese campo y los cambios iguales a la respuesta actual. Si no queda nada, se trata como `unclear`: "No entendí qué respuesta quiere cambiar. Intente nombrarla, por ejemplo: «¿y si no me hubiera caído?»". Esto cuenta para el máximo.
4. **Confirmación:** "Entendí: Riesgo de caídas = «no». ¿Es correcto? (s/n)". Si la respuesta no es `s`/`si`/`sí`, no se aplica nada.
5. **El árbol decide** con `engine.run(ask)`. `ask` devuelve la respuesta cambiada u original del campo. Si el campo no tiene respuesta (la nueva rama lo necesita), llama a `conversation.collect_answer(info)`: una pregunta real de la entrevista.
   - Las respuestas nuevas obtenidas así se guardan en caché para las siguientes preguntas "¿qué pasaría si…?".
   - Cada "¿qué pasaría si…?" parte siempre de las **respuestas originales**; los cambios no se acumulan.
6. **Redacción:** prompt `prompts/whatif_explain.prompt` con `{domain}`, `{user_text}`, `{changes}`, `{before_decision}`, `{before_description}`, `{after_decision}`, `{after_description}`, `{after_status}` y `{after_path}` (de `describe_path`). Español, "usted", breve, y debe decir que es una simulación que no cambia su recomendación real.
7. **Fidelidad:** `check_narration`. Si hay motivos de rechazo → `template_narration`. Se muestra el texto con su origen.
8. Se repite hasta Enter o hasta `max_questions` intentos. Cada intento devuelve una entrada:
   `{"user_text", "proposed", "applied": bool, "changes", "before", "after", "new_answers", "narration", "source": "llm"|"plantilla", "rejected_reasons"}`.

**Tolerancia a fallas:** si el LLM falla (excepción o JSON inválido) en la extracción o la redacción, se avisa ("No pude procesar su pregunta en este momento") y el diálogo termina. **La sesión se guarda igual.** Un error aquí no puede perder la recomendación ya generada. En la redacción, un fallo del LLM puede usar directamente la plantilla.

## B4. `main.py`

Después de la sensibilidad, y si `COUNTERFACTUALS` está activo: `what_if = WhatIfDialog(...).run(result)` y la sesión agrega `"what_if": what_if`. Luego se guarda, como en M7a.

## B5. Pruebas (`tests/test_fidelity.py` y `tests/test_what_if_dialog.py`, con LLM falso que devuelve respuestas en orden)

- **Fidelidad:**
  - texto fiel → sin motivos;
  - menciona `B+` cuando las decisiones son C+/C → rechazo;
  - número inventado ("60 minutos" que no está en los hechos) → rechazo;
  - "A partir de…" no produce falso positivo;
  - coma decimal ("7,5").
- **Diálogo** (parchear `builtins.input` y usar Vivifrail v1):
  - Enter inmediato → lista vacía;
  - propuesta válida + "s" → `applied`, `after.decision = C`, fuente `llm`;
  - campo inexistente o valor no permitido → descartado y tratado como `unclear`;
  - confirmación "n" → `applied=False` y el motor no se recorre con cambios;
  - v2 con SPPB «no sé» → se llama a `collect_answer` para `marcha_6m`;
  - redacción infiel → fuente `plantilla` con motivos;
  - fallo del LLM en la extracción → termina sin excepción;
  - se respeta el máximo de 5;
  - el resultado original no se modifica.
- La prueba de prompts de M4 debe cubrir también los dos prompts nuevos: sin marcadores sin valor ni texto del dominio.

Commits sugeridos (además de B1):
1. `feat(explain): add fidelity check and template for counterfactual narrations`
2. `feat(explain): add interactive what-if dialog confirmed by the user and decided by the tree`

---

## Fuera de alcance de M7

- Contrafactuales con más de un cambio sugeridos automáticamente (el "cambio mínimo"). La sensibilidad prueba cambios de un solo campo.
- Entregar la sensibilidad al prompt del recomendador.
- Guía de portabilidad de la mejora (`docs/portar_mejora_contrafactual.md`): va en M10. Nota para esa guía: el componente solo depende de `traverse`/`run`/`get_node_info` y del contrato de resultado compatible con DIAZ/Torres.

## Atribución

**Propio:**
- la propuesta aprobada y RecomendAPI (contrafactual sobre las mismas reglas, confirmación antes de aplicar, comprobación de fidelidad con plantilla);
- su adaptación genérica al PMML: reutilización de respuestas por campo, `label`, y la comprobación basada en los valores objetivo leídos del PMML.

Las ideas de la literatura se citan: Mathur et al. y Xiao et al.
