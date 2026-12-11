# RecomendAPI — rama `main`: reglas en Python

> ⚠️ **Prototipo exploratorio.** Reglas de ejemplo **sin validación profesional**. No diagnostica ni reemplaza a un profesional de la salud. Usa **solo datos ficticios**.

RecomendAPI recomienda un **plan semanal de ejercicio para personas de 60 años o más**, basado en el programa Vivifrail, y lo explica con **contrafactuales** («¿qué pasaría si ya no me doliera la rodilla?»). Es parte de un proyecto de título sobre prevención del neuroenvejecimiento mediante ejercicio y telemedicina.

## Dos ramas, dos arquitecturas

El repositorio mantiene dos soluciones al mismo problema para compararlas como trabajo de ingeniería. **Esta es `main`, la versión original.**

| | `main` (esta rama) | [`develop`](../../tree/develop) |
|---|---|---|
| Quién decide | Reglas R1–R6 escritas en Python | Un árbol de decisión PMML, intercambiable por `.env` |
| Dónde vive el dominio | En el código y en los prompts | En el archivo PMML: el código y los prompts no lo conocen |
| Entrada | Formulario, o texto libre en una sola pasada | Entrevista: una pregunta por nodo del árbol, con texto o voz local |
| LLM | Gemini | Intercambiable (`LLM_PROVIDER`): OpenRouter o Gemini |
| Rol del LLM | 2 usos: extraer campos y redactar | 5 usos: interpretar, aclarar, redactar, extraer y narrar la hipótesis |
| Cambiar una regla | Editar `app/rules.py` y sus pruebas | Editar el XML del árbol |

Las dos ramas siguen el mismo principio: **el LLM no decide**. La diferencia está en **dónde vive la regla**.

![main vs develop](docs/main/diagramas/vs_main_develop.svg)

A la izquierda, `main`: la regla está en Python y los campos del dominio están escritos en los prompts. A la derecha, `develop`: el dominio es un archivo PMML que leen el árbol y los prompts. En ambas, el LLM propone o redacta (naranja), un componente determinista decide (verde) y una validación protege la salida (rosa). ([fuente](docs/main/diagramas/vs_main_develop.puml))

La comparación completa, con los 8 criterios y el mismo caso en ambas ramas, está en [`docs/comparacion_main_develop.md`](../../blob/develop/docs/comparacion_main_develop.md), en la rama `develop`.

## Fundamento

Las dos ramas siguen este artículo:

> Xiao, Z., Tapia, J., Díaz, J., Sepúlveda, S., Ancán, O. y Cares, C. *Engineering Control in LLM-Based Recommender Systems*. ENASE 2026, vol. 1, pp. 402–409. DOI [10.5220/0014829400004015](https://doi.org/10.5220/0014829400004015). Licencia CC BY-NC-ND 4.0.

Su tesis: el LLM solo interpreta el lenguaje y redacta las explicaciones. La decisión la toma un componente **determinista y auditable**. El PDF y las diapositivas están en la rama [`develop`](../../tree/develop/docs).

Correspondencia con `main`:

| Componente del artículo | En `main` |
|---|---|
| Interfaz de usuario | `static/index.html` |
| Orquestador | `app/main.py`. La interfaz guarda el perfil; la API no tiene estado |
| Máquina de elicitación | `app/llm.py` (`extract_changes`) + `app/models.py` (`validate_fields`) |
| Tomador de decisiones | `app/rules.py` (R1–R6) |
| Explicador | `app/llm.py` (`explain`, `is_faithful` y plantillas) |

## Cómo funciona `main`

![Flujo de main](docs/main/diagramas/flujo_main.svg)

1. **Perfil.** La persona llena el formulario o describe su situación con texto. Si escribe, Gemini propone campos del perfil (`extract_changes`). pydantic descarta lo inválido y la persona acepta, edita o descarta la propuesta. Nada se aplica sin su confirmación.
2. **Plan.** Las reglas R1–R6 (`build_plan`) calculan el pasaporte, el plan semanal, la traza de reglas y un `plan_hash`. Mismo perfil, mismo plan y mismo hash.
3. **Explicación.** Gemini redacta el plan (`explain`). El servidor recalcula el resultado antes de explicarlo, así que el cliente no puede inyectar uno. `is_faithful` revisa el texto; si no es fiel, se usa una plantilla.
4. **¿Qué pasaría si…?** La persona usa un botón o escribe la hipótesis. Si escribe, Gemini propone los cambios y la persona los confirma. `what_if` aplica los cambios a una **copia** del perfil, corre las **mismas reglas** y muestra el diff. La explicación pasa por la misma comprobación.

Generado con archify: [versión interactiva](docs/main/diagramas/flujo_main.html) (descárgala y ábrela en el navegador) y [fuente](docs/main/diagramas/flujo_main.archify.json). También hay una [versión en PlantUML](docs/main/diagramas/flujo_main_plantuml.svg) ([fuente](docs/main/diagramas/flujo_main_plantuml.puml)).

## Qué hace el LLM

El LLM nunca decide. En `main` es **Gemini** y tiene 2 usos, los dos en `app/llm.py`:

| Función | Dónde se usa | Rol | ¿Decide? | Control |
|---|---|---|---|---|
| `extract_changes` | `/api/extract`: el perfil y la hipótesis | Convierte texto libre en campos **propuestos** del perfil | No | pydantic valida cada campo; la persona confirma |
| `explain` | `/api/explain`: el plan y el contrafactual | Redacta un resultado **ya calculado** por las reglas | No | `is_faithful`: si nombra ejercicios o números que no están en el resultado, se usa la plantilla |

Los dos prompts tienen el dominio escrito a mano: la lista de campos (SPPB, TUG, caídas, dolores…) y el tono para la persona mayor. Por eso, cambiar de dominio en `main` obliga a reescribir los prompts.

Garantías:

- Lo que propone el LLM **nunca se aplica sin confirmación** (`/api/extract` solo propone).
- Cada campo extraído se valida con pydantic; los campos desconocidos o inválidos se descartan.
- La explicación del LLM se **rechaza** si menciona ejercicios del catálogo que no están en el resultado o números que no aparecen en él. La respuesta indica la fuente: `"llm"` o `"plantilla"`.
- `/api/explain` recalcula el resultado en el servidor con las reglas.
- **Sin clave de Gemini, todo funciona igual:** la extracción devuelve `{}` y la explicación usa la plantilla. Ante cualquier error de Gemini pasa lo mismo, sin reintentos.

## Arquitectura (C4)

Fuentes e imágenes en [`docs/main/diagramas/`](docs/main/diagramas/).

### Nivel 1: contexto

![C4 contexto main](docs/main/diagramas/c4_1_contexto_main.svg)

La persona mayor, o su cuidador, usa RecomendAPI desde el navegador. El único sistema externo es Google Gemini, y es opcional. ([fuente](docs/main/diagramas/c4_1_contexto_main.puml))

### Nivel 2: contenedores

![C4 contenedores main](docs/main/diagramas/c4_2_contenedores_main.svg)

Solo hay dos contenedores: la interfaz web y la API FastAPI. Las reglas, el catálogo y los prompts están dentro del código de la API. No hay archivos de datos, ni voz, ni registro de sesiones. ([fuente](docs/main/diagramas/c4_2_contenedores_main.puml))

### Nivel 3: componentes de la API

![C4 componentes main](docs/main/diagramas/c4_3_componentes_main.svg)

Los módulos de `app/` y sus relaciones, tomadas de los imports. En naranja, el único que usa el LLM: `llm`. `rules` y `counterfactual` no lo usan: deciden solos. ([fuente](docs/main/diagramas/c4_3_componentes_main.puml))

Para regenerar las imágenes PlantUML: `plantuml -tsvg docs/main/diagramas/*.puml`.

### Módulos

| Módulo | Rol |
|---|---|
| `app/models.py` | Perfil (pydantic v2), contraindicaciones, validación campo a campo |
| `app/catalog.py` | 21 ejercicios **ilustrativos** (F01–F06, E01–E05, M01–M04, A01–A03, X01–X03) |
| `app/rules.py` | `build_plan(profile)`: función pura y determinista, traza R1–R6, `plan_hash` |
| `app/counterfactual.py` | `apply_changes`, `diff_plans`, `what_if` |
| `app/llm.py` | Gemini: `extract_changes`, `is_faithful`, `template_explanation`, `explain` |
| `app/main.py` | API FastAPI |
| `static/index.html` | Interfaz en HTML/JS puro, letra grande |

## Reglas

| Regla | Qué hace | Origen |
|---|---|---|
| R1 | Cualquier contraindicación → `status: "blocked"`, sin plan | Lista de contraindicaciones de Vivifrail |
| R2 | Pasaporte por SPPB: 0–3 A, 4–6 B, 7–9 C, 10–12 D | Bandas SPPB usadas por Vivifrail (ver nota) |
| R2′ | Sin SPPB, por marcha de 6 m: > 7,5 s → B; > 6,0 s → C; resto D | **Supuesto** del prototipo |
| R3 | Riesgo de caídas si: ≥ 2 caídas en el año, caída con atención médica, marcha 6 m > 7,5 s (< 0,8 m/s) o TUG > 20 s. «+» solo en B y C; en A y D solo advertencia | Criterios del cribado Vivifrail; combinarlos con «o» es una **simplificación** |
| R4 | Minutos por sesión: A 30–45, B/C/D 45–60, acotado por los minutos disponibles; reparto en partes iguales entre componentes | Rangos de ejemplo / **supuesto** |
| R5 | Sesiones por semana = min(días disponibles, 5) | **Supuesto** |
| R6 | 2 ejercicios por componente y sesión, rotando sobre el **pool completo** del componente y saltando los no aplicables o bloqueados (dolor, o exterior con episodio de aire) | Diseño del prototipo |

Componentes por pasaporte: A = fuerza, equilibrio, flexibilidad; B agrega marcha; C y D agregan marcha y aeróbico.

**Por qué rotar sobre el pool completo (R6):** si la rotación se hiciera sobre la lista ya filtrada, quitar un dolor desplazaría todos los índices. El diff contrafactual mostraría cambios en sesiones que el dolor no afectaba. Rotando sobre el pool completo, un bloqueo solo afecta a los huecos donde caía el ejercicio bloqueado. Una prueba lo verifica.

### Qué es oficial de Vivifrail y qué no

- **Tomado de Vivifrail:** los pasaportes A–D y B+/C+, el uso del SPPB y de la marcha de 6 m, los criterios de riesgo de caídas (caídas, atención médica, < 0,8 m/s, TUG > 20 s) y la lista de contraindicaciones.
- **Por verificar:** la correspondencia exacta banda SPPB → letra. El folleto de Vivifrail usa las bandas 0–3 / 4–6 / 7–9 / 10–12, pero conviene confirmarla con la *Guía de prescripción* oficial y con la actualización 2026 del Ministerio de Sanidad (Anexo I).
- **Supuestos del prototipo:** pasaporte por marcha sin SPPB, minutos por sesión, reparto igualitario, máximo 5 sesiones y la combinación «o» de los criterios de riesgo.
- **No oficial:** el catálogo de ejercicios es **ilustrativo**, redactado para el prototipo; no es el catálogo de Vivifrail.

## `main` vs `develop` en detalle

### Cómo funciona `develop`, en breve

En `develop`, un **árbol de decisión PMML** reemplaza a las reglas R1–R6. PMML (*Predictive Model Markup Language*) es un estándar XML para guardar modelos de decisión fuera del código. El archivo contiene el dominio completo: las preguntas de cada nodo, los valores permitidos, sus significados y las hojas con cada decisión.

La persona responde una entrevista, una pregunta por nodo, con texto o con voz. La voz se transcribe en el equipo con faster-whisper, que no es un LLM. El LLM propone qué valor permitido corresponde a lo que dijo la persona; ella lo confirma y el árbol avanza. Al llegar a una hoja, el LLM redacta la decisión y `check_fidelity` revisa el texto. Si no es fiel, se usa el texto del árbol. Cada sesión queda guardada en JSON, con la huella del árbol, la ruta y lo que dijo la persona.

Lee el [README de `develop`](../../tree/develop) para ver sus diagramas.

### Tabla comparativa

| Criterio | `main` | `develop` |
|---|---|---|
| Quién decide | Reglas R1–R6 en `app/rules.py` | Hoja del árbol PMML (`app/tree/engine.py`) |
| ¿Puede decidir el LLM? | No | No |
| Dominio en el código | Sí: reglas, campos, etiquetas y prompts | No: una prueba falla si aparece texto del dominio en `app/` |
| Cambiar una regla | Editar Python y sus pruebas | Editar el predicado en el XML; el validador revisa el árbol al cargarlo |
| Cambiar de dominio | Reescribir reglas, modelos, prompts y catálogo | Escribir otro PMML y apuntar `PMML_FILE` a él |
| Usos del LLM | 2 (`extract_changes`, `explain`) | 5 (`interpret`, `clarify`, `recommend`, `whatif_extract`, `whatif_explain`) |
| Comprobación de fidelidad | Toda explicación: ejercicios y números | Toda redacción: decisiones del árbol y números, y exige nombrar la decisión |
| Contrafactuales | Botones o texto; mismas reglas sobre una copia; diff del plan | Pregunta en lenguaje natural con evidencia; mismo árbol; sensibilidad automática por respuesta |
| Fallas del LLM | Cualquier error: modo sin LLM, sin reintentos | 2 reintentos ante 429, 5xx, timeout o conexión; luego, respaldo |
| Trazabilidad | `plan_hash` y traza R1–R6 en la respuesta; no se guarda | Sesión JSON: huella del árbol, ruta con evidencia, modalidad, proveedor y fidelidad |
| Entrada por voz | No | Sí, local |
| Pruebas (`pytest -q`, sin red) | 90 | 146 |
| Latencia | Pendiente de medir | Pendiente de medir |

### Alucinaciones: se contienen, no se eliminan

Un LLM puede inventar. Ninguna de las dos ramas lo impide: deciden **dónde** puede inventar y **qué pasa** si lo hace.

- **La decisión no puede alucinarse.** En `main` la calculan las reglas; en `develop`, el árbol.
- **La interpretación puede fallar.** Por eso se valida (pydantic o valores cerrados) y la persona confirma.
- **La redacción puede inventar.** Por eso pasa por la comprobación de fidelidad, y si falla se usa un texto determinista.

### Mismo caso en ambas ramas

Caso ficticio: SPPB 4–6 con dos caídas en el último año. Luego, «¿y si no me hubiera caído?».

| | `main` | `develop` |
|---|---|---|
| Entrada | `Profile(age=72, sppb=5, falls_last_year=2)` | `banda_sppb=4-6`, `riesgo_caidas=si` |
| Resultado | Pasaporte **B+** | Decisión **B+** |
| Hipótesis | `falls_last_year: 2 → 0` | `riesgo_caidas: si → no` |
| Resultado hipotético | Pasaporte **B** | Decisión **B** |

Las dos ramas llegan al mismo resultado. En `main` la persona cambia un número del formulario. En `develop` cambia un criterio del árbol.

## Cómo ejecutarlo

Requiere Python 3.13 o superior.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload   # abre http://127.0.0.1:8000
```

La documentación interactiva de la API está en `/docs`.

### Configurar Gemini (opcional)

```bash
cp .env.example .env
# edita .env y completa GEMINI_API_KEY (y, si quieres, GEMINI_MODEL)
```

- `GEMINI_API_KEY`: clave de Google AI Studio.
- `GEMINI_MODEL`: modelo (por defecto `gemini-3.1-flash-lite`).
- Se usa temperatura 0; la extracción usa modo JSON.

## API

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/api/meta` | Campos, rangos, contraindicaciones, etiquetas, perfil de ejemplo y estado del LLM |
| POST | `/api/plan` | Perfil → plan (o `blocked`) |
| POST | `/api/whatif` | `{profile, changes}` → `{applied_changes, before, after, diff}` |
| POST | `/api/extract` | `{text}` → cambios **propuestos** (no se aplican) |
| POST | `/api/explain` | `{profile, changes?}` → resultado recalculado + explicación con su fuente |

Errores de validación o de reglas (por ejemplo, sin SPPB ni marcha) → **422**.

Ejemplo:

```bash
curl -s localhost:8000/api/whatif -H 'Content-Type: application/json' \
  -d '{"profile":{"age":74,"sppb":8,"pains":["rodilla"]},"changes":{"pains":[]}}'
```

## Pruebas

```bash
pytest -q
```

90 pruebas. No usan red ni claves reales: Gemini se simula. Cubren:

- umbrales de pasaporte y riesgo de caídas;
- bloqueo por contraindicación y determinismo del hash;
- exclusión por dolor y por aire;
- contrafactuales sin mutar el perfil y atribución correcta al quitar un dolor;
- errores 422 de la API;
- la capa LLM: extracción válida e inválida, explicación fiel e infiel con respaldo.

## Privacidad y uso

- **Usa solo datos ficticios.** El nivel gratuito de la API de Gemini puede usar lo que se envía para mejorar los productos de Google.
- Sin clave configurada, ningún dato sale de tu equipo.
- Es un prototipo de investigación: **no** es un dispositivo médico, **no** diagnostica y **no** reemplaza la evaluación de un profesional de la salud.
