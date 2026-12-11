# Comparación de `main` y `develop`

Las dos ramas resuelven el mismo problema: recomendar un plan semanal Vivifrail a una persona de 60 años o más y explicarlo con contrafactuales. Cambia la arquitectura. Este documento las compara como trabajo de ingeniería.

Los datos salen del código de cada rama al 11-12-2026 (`main` en `0573bee`, `develop` en `0f4490a`). Se leyó `main` con `git show` y se ejecutó en un `git worktree` temporal, sin cambiar de rama.

## Resumen

Lo que se quiere mostrar:

1. En `develop`, **las reglas son datos**. El árbol PMML es intercambiable y el código no tiene texto del dominio.
2. **El LLM queda contenido**, para que sus alucinaciones no lleguen a la decisión.

Un matiz importante: `main` **también** impide que el LLM decida. Las reglas R1–R6 deciden, la explicación pasa por una comprobación de fidelidad y hay una plantilla de respaldo. Por eso la diferencia no es "`main` alucina y `develop` no". La diferencia está en **dónde vive la regla** y en **cuánto dominio hay en el código y en los prompts**:

| | `main` | `develop` |
|---|---|---|
| Dónde vive la regla | Código Python (`app/rules.py`) | Datos (`tree/*.pmml`) |
| Dominio en los prompts | Sí: los campos están escritos a mano en `app/llm.py` | No: viene del PMML |
| Cambiar una regla | Editar código y pruebas | Editar el XML |
| Cambiar de dominio | Reescribir reglas, modelos y prompts | Cambiar el PMML (y el catálogo, si hay plan) |

## La arquitectura contiene las alucinaciones; no las elimina

Un LLM puede inventar. La arquitectura de `develop` no lo evita: decide **en qué puntos** puede inventar y **qué pasa** si lo hace.

- **La decisión no puede alucinarse.** La calcula el árbol con `traverse(answers)`. El servidor vuelve a recorrer el árbol antes de recomendar, así que el cliente tampoco puede inyectar una decisión.
- **La interpretación puede fallar.** Por eso:
  - el LLM solo puede elegir entre los valores cerrados del nodo;
  - la salida se valida (`validate_interpretation`); si es inválida, cuenta como una aclaración más;
  - la persona confirma el valor antes de aplicarlo.
- **La redacción puede inventar.**
  - La recomendación (`recommend`) y la narración de "¿qué pasaría si…?" pasan por la comprobación de fidelidad (`app/fidelity.py`). Si mencionan una decisión o un número que no vienen de los hechos, o no nombran la decisión del árbol, se rechazan. Se usa el texto del árbol o la plantilla.
  - El resultado de la comprobación queda en la respuesta de la API y en la sesión (`recommendation_fidelity`), también cuando se rechaza.

## Criterios

### 1. Quién decide

| | `main` | `develop` |
|---|---|---|
| Pasaporte | R1–R3 en `app/rules.py` | Hoja del árbol PMML (`app/tree/engine.py`) |
| Plan semanal | R4–R6 en `app/rules.py`, con el catálogo en `app/catalog.py` | R4–R6 genéricas en `app/plan.py`, con el catálogo en JSON (`CATALOG_FILE`) |
| ¿Puede decidir el LLM? | No | No |

En ambas ramas la decisión es determinista. Mismo perfil, mismo resultado y misma huella.

### 2. Costo de cambiar una regla o de dominio

**Cambiar una regla.** Ejemplo: mover el umbral de la banda SPPB.

- En `main`: editar `passport_from_sppb` en `rules.py` (258 líneas) y sus pruebas.
- En `develop`: editar el predicado del nodo en el PMML. El validador revisa el árbol al cargarlo y reporta todos los errores juntos.

**Cambiar de dominio.** Ejemplo: recomendar otra cosa con otras preguntas.

- En `main`: reescribir `rules.py`, `models.py` (campos y etiquetas), los dos prompts de `llm.py` y el catálogo.
- En `develop`: escribir otro PMML y apuntar `PMML_FILE` a él. Los prompts son genéricos: reciben el dominio, las preguntas y los valores desde el PMML. Una prueba (`tests/test_domain_neutral_code.py`) falla si aparece texto del dominio en `app/`.

Hay dos árboles para mostrarlo. Con SPPB desconocido, marcha intermedia y sin caídas, `vivifrail_sppb_v1.pmml` da `evaluacion_pendiente` y `vivifrail_cribado_v2.pmml` da `C`. Se cambia una variable de entorno, no el código.

Límite: el plan semanal sigue siendo un constructor en Python (`app/plan.py`). Es genérico, pero un dominio sin plan por catálogo tendría que desactivarlo (`CATALOG_FILE=off`).

### 3. Rol del LLM y garantías

**`main`** usa Gemini en 2 puntos (`app/llm.py`):

| Uso | Qué hace | Garantía |
|---|---|---|
| `extract_changes` | Convierte texto libre en campos propuestos del formulario | pydantic valida; la persona confirma |
| `explain` | Redacta la explicación de un plan o de un contrafactual ya calculado | `is_faithful`: rechaza ejercicios o números que no están en el resultado; si falla, plantilla |

**`develop`** usa 5 prompts (`prompts/`), con OpenRouter o Gemini (`LLM_PROVIDER`):

| Prompt | Rol | ¿Decide? |
|---|---|---|
| `interpret` | Propone qué valor permitido corresponde a lo que dijo la persona en cada nodo | No: la persona confirma |
| `clarify` | Reformula la pregunta si no entendió | No |
| `recommend` | Redacta la decisión del árbol | No: pasa por la comprobación de fidelidad; si no es fiel, no hay LLM o falla, se usa el texto del árbol |
| `whatif_extract` | Convierte "¿y si no me hubiera caído?" en cambios de campos | No: la persona confirma |
| `whatif_explain` | Narra el resultado hipotético que calculó el árbol | No: pasa por la comprobación de fidelidad |

`develop` usa el LLM en más puntos que `main`, porque la entrevista es conversacional. Cada punto nuevo tiene su control: valores cerrados, validación y confirmación de la persona.

Diferencia en la comprobación de fidelidad:

- `main` la aplica a **toda** explicación (plan y contrafactual).
- `develop` la aplica a **toda** redacción (recomendación y contrafactual), con hechos que incluyen el texto del dominio. Revisa decisiones del árbol y números, y exige que se nombre la decisión. Guarda el resultado en la sesión.
- `main` revisa ejercicios del catálogo y números; `develop` revisa decisiones del árbol y números, porque su catálogo no es parte de la redacción.

### 4. Explicabilidad

Ambas ramas tienen contrafactuales.

| | `main` | `develop` |
|---|---|---|
| Traza | Lista de reglas R1–R6 aplicadas, con su resultado | Ruta por el árbol: cada nodo, la respuesta, su significado y lo que dijo la persona |
| Sensibilidad automática | No | Sí: para cada respuesta, recorre el mismo árbol con los otros valores, sin LLM |
| "¿Qué pasaría si…?" | Cambios a campos del formulario; las reglas recalculan y el diff muestra pasaporte, minutos y ejercicios | Pregunta en lenguaje natural; el LLM propone cambios con la evidencia; la persona confirma; el árbol recalcula |
| `same_as_current` | No aplica | Sí: un cambio igual a la respuesta actual tiene su propio mensaje |

### 5. Tolerancia a fallas

| Falla | `main` | `develop` |
|---|---|---|
| Sin clave | Extracción vacía y explicación por plantilla | `create_llm` devuelve `None`; la recomendación sale del árbol |
| 429, 5xx, timeout, conexión | Sin reintentos: cualquier excepción pasa a modo sin LLM | 2 reintentos (`app/llm/retry.py`); luego `LLMUnavailableError` y respaldo |
| Otro 4xx o respuesta mal formada | Igual: modo sin LLM | `LLMUnavailableError` |
| Salida inválida del LLM | Extracción vacía | Cuenta como una aclaración más |
| PMML mal escrito | No aplica | El validador lo rechaza al cargar, con todos los errores |
| Voz no disponible | No hay voz | `/api/transcribe` responde 503; se puede escribir |

### 6. Pruebas

Contadas con `pytest -q`, sin red y sin claves:

| | `main` | `develop` |
|---|---|---|
| Pruebas | 90 | 146 |
| Archivos | 2 (`test_rules.py`: 58, `test_llm_api.py`: 32) | 17 |
| Qué cubren | Umbrales, caídas, contraindicaciones, hash, dolor, aire, contrafactuales, 422 y capa LLM simulada | Motor y validador del árbol, ambos árboles Vivifrail, configuración, clientes LLM y reintentos, entrevista, recomendación, contrafactuales, fidelidad, plan, voz, interfaz, código sin texto del dominio |

No se midió la cobertura por líneas en ninguna rama.

### 7. Trazabilidad

| | `main` | `develop` |
|---|---|---|
| Huella | `plan_hash` del plan (SHA-256, 12 caracteres) | Huella SHA-256 del árbol usado, más el hash del plan |
| Registro | En la respuesta; no se guarda | Sesión JSON en `results/sessions/`: árbol, ruta con evidencia, conversación, recomendación y su fuente (`llm` o `arbol`), sensibilidad, hipótesis, modalidad (texto o voz) y proveedor y modelo LLM |

### 8. Latencia

**Pendiente de medir.** No se llamó al LLM para este documento. Para medirla, hay que cronometrar `/api/interpret` y `/api/recommend` en `develop` y `/api/extract` y `/api/explain` en `main`, con el mismo caso, varias veces y con el modelo anotado.

Lo que sí se sabe del diseño: `develop` hace una llamada al LLM por respuesta (más las aclaraciones), y `main` hace una por texto libre. Sin LLM, ambas responden solo con cálculo local.

## Mismo caso en ambas ramas

Caso ficticio: SPPB 4–6 con dos caídas en el último año. Luego, "¿y si no me hubiera caído?". Se ejecutó sin red: las reglas en `main` y el árbol `vivifrail_sppb_v1.pmml` en `develop`.

| | `main` | `develop` |
|---|---|---|
| Entrada | `Profile(age=72, sppb=5, falls_last_year=2)` | `contraindicacion=no`, `banda_sppb=4-6`, `riesgo_caidas=si` |
| Resultado | Pasaporte **B+** (motivo: 2 caídas en el último año) | Decisión **B+** |
| Hipótesis | `falls_last_year: 2 → 0` | `riesgo_caidas: si → no` (propuesto por `whatif_extract` y confirmado por la persona) |
| Resultado hipotético | Pasaporte **B**; minutos y sesiones sin cambio | Decisión **B** |
| Explicación sin LLM | Plantilla | Plantilla: "Con sus respuestas actuales, el resultado del árbol es B+. Si su respuesta sobre riesgo de caídas fuera «no» en lugar de «si», el resultado sería B." |

Ambas ramas llegan al mismo resultado. En `main` la persona cambia un número del formulario. En `develop` cambia un criterio del árbol: los criterios de caídas que no mencionó cuentan como ausentes.

## Pendientes

- Medir la latencia (criterio 8).
- Medir la cobertura por líneas en ambas ramas.
