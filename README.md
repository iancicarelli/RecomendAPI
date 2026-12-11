# RecomendAPI — rama `develop`: árbol de decisión PMML

> ⚠️ **Prototipo exploratorio.** No diagnostica ni reemplaza a un profesional de la salud. Usa **solo datos ficticios**.

RecomendAPI recomienda un **plan semanal de ejercicio para personas de 60 años o más** basado en el programa Vivifrail y explica qué lo cambiaría con **contrafactuales** («¿y si no me hubiera caído?»). Es parte de un proyecto de título sobre prevención del neuroenvejecimiento mediante ejercicio y telemedicina.

## Dos ramas, dos arquitecturas

El repositorio mantiene dos soluciones al mismo problema para compararlas como trabajo de ingeniería:

| | `main` | `develop` (esta rama) |
|---|---|---|
| Quién decide | Reglas R1–R6 escritas en Python | Un **árbol de decisión PMML**, intercambiable por `.env` |
| Entrada | Formulario y texto libre | Entrevista conversacional: texto libre o **voz**, una pregunta por nodo del árbol |
| LLM | Gemini | **Intercambiable** (`LLM_PROVIDER`): OpenRouter por ahora, también Gemini |
| Rol del LLM | Extrae cambios y redacta la explicación | Interpreta cada respuesta, redacta la recomendación y el contrafactual ([detalle](#qué-hace-el-llm)) |
| Cambiar de dominio | Reescribir reglas y modelos | Cambiar el PMML: el código y los prompts no tienen texto del dominio |

La arquitectura de `develop` viene del trabajo final del ramo Arquitectura de Software (UFRO), donde se diseñó sobre un recomendador basado en árboles. Aquí se **reescribe** como API web. La comparación completa está en [`docs/comparacion_main_develop.md`](docs/comparacion_main_develop.md): quién decide, costo de cambio, rol del LLM, explicabilidad, fallas, pruebas, trazabilidad y el mismo caso en ambas ramas.

## Principio: el árbol decide, el LLM interpreta y redacta, la persona confirma

```
 voz ──► transcripción local ──┐
                               ▼
 texto libre ──────────► [LLM interpreta] ──► valor PROPUESTO ──► la persona confirma
                                                                         │
                                         [Árbol PMML: traverse(answers)] ◄┘
                                            │                │
                               siguiente pregunta       decisión + ruta + huella SHA-256
                                                             │
             [LLM redacta] ──► comprobación de fidelidad ──► recomendación
                               (sin LLM o si no es fiel: la del árbol)
                                                             │
          sensibilidad: mismo árbol, una respuesta cambiada (sin LLM)
          "¿qué pasaría si…?": LLM propone → persona confirma → ÁRBOL decide
                              → LLM narra → comprobación de fidelidad (o plantilla)
                                                             │
                                                    sesión JSON trazable
```

Garantías de diseño:

- El LLM **nunca elige la rama ni la recomendación**. Lo que propone se valida contra los valores permitidos del árbol, y la persona lo confirma antes de aplicarlo.
- El servidor **vuelve a recorrer el árbol** antes de recomendar: el cliente no puede inyectar una decisión.
- **El árbol se valida al cargarlo:** un PMML mal escrito informa todos sus errores juntos, en vez de fallar a mitad de la entrevista.
- **Tolerancia a fallas:**
  - Una salida inválida del LLM se trata como una aclaración más.
  - Ante una caída de la red, se reintenta y luego se informa con un mensaje claro.
  - Si no hay LLM, la recomendación viene directamente del árbol.
- **Fidelidad:** toda redacción del LLM (la recomendación y la narración "¿y si…?") se revisa antes de mostrarla. Debe nombrar la decisión del árbol, no puede nombrar otra y solo puede usar números que estaban en lo que recibió el LLM. Si no cumple, se usa el texto del árbol.
- **Trazabilidad:** cada sesión guarda la huella SHA-256 del árbol usado, cada respuesta con su evidencia, la modalidad (texto o voz) y el proveedor LLM.

## Qué es el PMML

PMML (*Predictive Model Markup Language*) es un estándar XML del [Data Mining Group](https://dmg.org/pmml/v4-4-1/GeneralStructure.html). Sirve para guardar modelos de decisión fuera del código: árboles, reglas o regresiones.

En `develop`, el archivo PMML contiene **el dominio completo**:

- las preguntas de cada nodo;
- los valores permitidos y sus significados;
- las hojas, con la decisión y su descripción.

El código lo lee con `app/tree/engine.py` y lo valida con `app/tree/validator.py`. Los textos propios de RecomendAPI van en elementos `<Extension extender="recomendapi">`.

Para cambiar una regla o el dominio, editas el XML o cambias `PMML_FILE`. El código y los prompts no cambian. Una prueba (`tests/test_domain_neutral_code.py`) falla si aparece texto del dominio en `app/`.

## Árboles

| Archivo | Estrategia | Niveles | Hojas |
|---|---|---|---|
| `tree/vivifrail_sppb_v1.pmml` | Contraindicaciones → banda SPPB → riesgo de caídas | 3 | 15 |
| `tree/vivifrail_cribado_v2.pmml` | Igual que v1, pero sin SPPB hace un cribado por marcha de 6 m | 4 | 22 |

Se elige con `PMML_FILE` en `.env`. Un mismo caso puede dar resultados distintos: con SPPB desconocido, marcha intermedia y sin caídas, v1 da `evaluacion_pendiente` y v2 da `C`.

Qué es de Vivifrail y qué es supuesto: los pasaportes A–D y B+/C+, el SPPB, la marcha de 6 m, los criterios de riesgo de caídas y las contraindicaciones vienen de Vivifrail. La correspondencia exacta banda SPPB → letra está **por verificar** con la guía oficial. Los minutos y las sesiones por semana son **supuestos** del prototipo.

## Qué hace el LLM

El LLM nunca decide. Tiene 5 prompts genéricos en `prompts/`:

| Prompt | Dónde | Rol | ¿Decide? |
|---|---|---|---|
| `interpret` | `app/interview.py` | Propone qué valor permitido corresponde a lo que dijo la persona en cada nodo | No: la persona confirma |
| `clarify` | `app/interview.py` | Reformula la pregunta si no entendió | No |
| `recommend` | `app/recommender.py` | Redacta la decisión del árbol | No: pasa por la comprobación de fidelidad. Si no es fiel, no hay LLM o falla, se usa el texto del árbol |
| `whatif_extract` | `app/counterfactual.py` | Convierte "¿y si no me hubiera caído?" en cambios de campos | No: la persona confirma |
| `whatif_explain` | `app/counterfactual.py` | Narra el resultado hipotético que calculó el árbol | No: pasa por la comprobación de fidelidad (`app/fidelity.py`) |

Si no hay LLM o falla, la recomendación sale del árbol.

## Voz

La voz usa **faster-whisper** en tu equipo (`app/speech.py`, ruta `/api/transcribe`). **No es un LLM:** solo convierte audio en texto. El audio no sale del equipo.

El texto transcrito vuelve a la caja de respuesta. La persona lo revisa y lo corrige antes de que el LLM lo interprete. Esto es necesario porque Whisper se equivoca: por ejemplo, transcribió "tujo" en lugar de "TUG".

Si el paquete no está instalado, la ruta responde 503 y se puede escribir igual.

## Fundamento

El diseño sigue este artículo:

> Xiao, Z., Tapia, J., Díaz, J., Sepúlveda, S., Ancán, O. y Cares, C. *Engineering Control in LLM-Based Recommender Systems*. ENASE 2026, vol. 1, pp. 402–409. DOI [10.5220/0014829400004015](https://doi.org/10.5220/0014829400004015). Licencia CC BY-NC-ND 4.0.

Su tesis: el LLM solo interpreta el lenguaje y redacta las explicaciones. La decisión la toma un componente **determinista y auditable**.

Correspondencia con `develop`:

| Componente del artículo | En `develop` |
|---|---|
| Interfaz de usuario | `static/` (chat + voz) |
| Orquestador | `app/main.py` + `app/sessions.py`. La API no guarda la entrevista: la interfaz guarda las respuestas confirmadas y la API recorre el árbol en cada llamada |
| Máquina de elicitación | `app/interview.py` (prompts `interpret` y `clarify`) |
| Tomador de decisiones | `app/tree/engine.py` + PMML |
| Explicador | `app/recommender.py`, `app/counterfactual.py` + `app/fidelity.py` |

Qué agrega `develop` al artículo:

- El artículo deja como trabajo futuro el análisis de sensibilidad y los contrafactuales. `develop` los implementa: sensibilidad sin LLM y "¿qué pasaría si…?" con comprobación de fidelidad.
- El prototipo del artículo decide con una tabla JSON de puntajes. `develop` usa un árbol en un formato estándar (PMML).
- `develop` agrega la confirmación de la persona antes de aplicar cada valor, y la entrada por voz local.

## Arquitectura

Fuentes e imágenes en [`docs/develop/diagramas/`](docs/develop/diagramas/).

### Flujo

![Flujo de develop](docs/develop/diagramas/flujo_develop.svg)

La persona habla o escribe, y revisa el texto. El LLM propone un valor y la persona lo confirma. El árbol decide o pide el nodo siguiente. Al llegar a una hoja, el LLM redacta y la comprobación de fidelidad revisa el texto; sin LLM o si no es fiel, se usa el texto del árbol. En "¿qué pasaría si…?", el mismo árbol recalcula y la narración pasa por la comprobación de fidelidad. Generado con archify: [versión interactiva](docs/develop/diagramas/flujo_develop.html) (ábrela en el navegador) y [fuente](docs/develop/diagramas/flujo_develop.archify.json). También hay una [versión en PlantUML](docs/develop/diagramas/flujo_develop_plantuml.svg) ([fuente](docs/develop/diagramas/flujo_develop_plantuml.puml)).

### C4, nivel 1: contexto

![C4 contexto](docs/develop/diagramas/c4_1_contexto.svg)

La persona mayor, o su cuidador, usa RecomendAPI desde el navegador. El único sistema externo es el proveedor LLM, OpenRouter o Gemini, y es opcional. El árbol PMML y el modelo de voz son parte del sistema. ([fuente](docs/develop/diagramas/c4_1_contexto.puml))

### C4, nivel 2: contenedores

![C4 contenedores](docs/develop/diagramas/c4_2_contenedores.svg)

La interfaz web llama a la API FastAPI. La API lee los árboles, los prompts y el catálogo, transcribe la voz en el mismo proceso y guarda las sesiones en JSON. Solo la API habla con el proveedor LLM. ([fuente](docs/develop/diagramas/c4_2_contenedores.puml))

### C4, nivel 3: componentes de la API

![C4 componentes](docs/develop/diagramas/c4_3_componentes.svg)

Los módulos de `app/` y sus relaciones, tomadas de los imports. En naranja, los que usan el LLM: `interview`, `recommender` y `counterfactual`. Reciben el cliente ya creado por `llm/factory`. `recommender` y `counterfactual` revisan lo que redacta el LLM con `fidelity`. El árbol (`tree/engine`), la fidelidad y el plan no usan el LLM. ([fuente](docs/develop/diagramas/c4_3_componentes.puml))

Para regenerar las imágenes PlantUML: `plantuml -tsvg docs/develop/diagramas/*.puml`.

## Estado

| Hito | Contenido | Estado |
|---|---|---|
| D0 | Base de la rama, configuración | ✅ |
| D1 | Motor PMML, validador, árboles Vivifrail | ✅ |
| D2 | Cliente LLM intercambiable (OpenRouter/Gemini) con reintentos | ✅ |
| D3 | Entrevista por la API | ✅ |
| D4 | Recomendación y sesión trazable | ✅ |
| D5 | Explicabilidad contrafactual | ✅ |
| D6 | Interfaz web conversacional | ✅ |
| D7 | Entrada por voz local (faster-whisper) | ✅ |
| D8 | (opcional) Plan semanal desde el catálogo | ✅ |
| D9 | Documentación y comparación con `main` | ✅ |

El detalle de cada hito está en [`docs/develop/especificacion_develop.md`](docs/develop/especificacion_develop.md).

## Configuración

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-speech.txt   # opcional: voz local
cp .env.example .env                     # completa la clave del proveedor
uvicorn app.main:app --reload            # abre http://127.0.0.1:8000
pytest -q                                # sin red ni claves
```

Sin clave, la API funciona igual: la recomendación sale del árbol. Las variables de entorno tienen prioridad sobre `.env` (`app/config.py`).

| Variable | Por defecto | Uso |
|---|---|---|
| `LLM_PROVIDER` | `openrouter` | `openrouter` o `gemini` |
| `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | vacía, `openai/gpt-4o-mini` | Proveedor OpenRouter |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | vacía, `gemini-2.5-flash-lite` | Proveedor Gemini |
| `PMML_FILE` | `tree/vivifrail_sppb_v1.pmml` | Árbol activo |
| `COUNTERFACTUALS` | `on` | Sensibilidad y "¿qué pasaría si…?" (`on` u `off`) |
| `STT_MODEL`, `STT_LANGUAGE` | `small`, `es` | Voz local |
| `CATALOG_FILE` | `catalog/vivifrail_catalogo_ilustrativo.json` | Catálogo del plan semanal (`off` lo desactiva) |
| `MAX_CLARIFICATIONS`, `MAX_WHAT_IF` | `2`, `5` | Aclaraciones por pregunta; hipótesis por sesión |

## Privacidad y uso

- **Usa solo datos ficticios.** Las respuestas se envían al proveedor LLM configurado. Revisa sus condiciones de uso de datos.
- La voz se transcribe **en tu equipo**; el audio no se envía a terceros.
- Es un prototipo de investigación: **no** es un dispositivo médico, **no** diagnostica y **no** reemplaza la evaluación de un profesional de la salud.
