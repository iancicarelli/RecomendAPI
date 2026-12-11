# RecomendAPI — rama `develop`: árbol de decisión PMML

> ⚠️ **Prototipo exploratorio.** No diagnostica ni reemplaza a un profesional de la salud. Use **solo datos ficticios**.

> 🚧 **En construcción.** Esta rama se está reescribiendo hito por hito. La tabla de [Estado](#estado) indica qué ya funciona. La versión estable está en [`main`](../../tree/main).

RecomendAPI recomienda un **plan semanal de ejercicio para personas de 60 años o más** basado en el programa Vivifrail y explica qué lo cambiaría con **contrafactuales** («¿y si no me hubiera caído?»). Es parte de un proyecto de título sobre prevención del neuroenvejecimiento mediante ejercicio y telemedicina.

## Dos ramas, dos arquitecturas

El repositorio mantiene dos soluciones al mismo problema para compararlas como trabajo de ingeniería:

| | `main` | `develop` (esta rama) |
|---|---|---|
| Quién decide | Reglas R1–R6 escritas en Python | Un **árbol de decisión PMML**, intercambiable por `.env` |
| Entrada | Formulario y texto libre | Entrevista conversacional: texto libre o **voz**, una pregunta por nodo del árbol |
| LLM | Gemini | **Intercambiable** (`LLM_PROVIDER`): OpenRouter por ahora, también Gemini |
| Rol del LLM | Extrae cambios y redacta la explicación | Interpreta cada respuesta, redacta la recomendación y el contrafactual |
| Cambiar de dominio | Reescribir reglas y modelos | Cambiar el PMML: el código y los prompts no tienen texto del dominio |

La arquitectura de `develop` viene del trabajo final del ramo Arquitectura de Software (UFRO), donde se diseñó sobre un recomendador basado en árboles. Aquí se **reescribe** como API web. La comparación medida queda en `docs/comparacion_main_develop.md` (hito D9).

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
                              [LLM redacta] ──► recomendación (sin LLM: la del árbol)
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
- **Trazabilidad:** cada sesión guarda la huella SHA-256 del árbol usado, cada respuesta con su evidencia, la modalidad (texto o voz) y el proveedor LLM.

## Árboles

| Archivo | Estrategia | Niveles | Hojas |
|---|---|---|---|
| `tree/vivifrail_sppb_v1.pmml` | Contraindicaciones → banda SPPB → riesgo de caídas | 3 | 15 |
| `tree/vivifrail_cribado_v2.pmml` | Igual que v1, pero sin SPPB hace un cribado por marcha de 6 m | 4 | 22 |

Se elige con `PMML_FILE` en `.env`. Un mismo caso puede dar resultados distintos: con SPPB desconocido, marcha intermedia y sin caídas, v1 da `evaluacion_pendiente` y v2 da `C`.

Qué es de Vivifrail y qué es supuesto: los pasaportes A–D y B+/C+, el SPPB, la marcha de 6 m, los criterios de riesgo de caídas y las contraindicaciones vienen de Vivifrail. La correspondencia exacta banda SPPB → letra está **por verificar** con la guía oficial. Los minutos y las sesiones por semana son **supuestos** del prototipo.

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
| D9 | Documentación y comparación con `main` | ⏳ |

El detalle de cada hito está en [`docs/develop/especificacion_develop.md`](docs/develop/especificacion_develop.md).

## Configuración prevista

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-speech.txt   # opcional: voz local
cp .env.example .env                     # completar la clave del proveedor
uvicorn app.main:app --reload
```

| Variable | Por defecto | Uso |
|---|---|---|
| `LLM_PROVIDER` | `openrouter` | `openrouter` o `gemini` |
| `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | — | Proveedor OpenRouter |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | — | Proveedor Gemini |
| `PMML_FILE` | `tree/vivifrail_sppb_v1.pmml` | Árbol activo |
| `COUNTERFACTUALS` | `on` | Sensibilidad y "¿qué pasaría si…?" |
| `STT_MODEL`, `STT_LANGUAGE` | `small`, `es` | Voz local |
| `CATALOG_FILE` | `catalog/vivifrail_catalogo_ilustrativo.json` | Catálogo del plan semanal (`off` lo desactiva) |
| `MAX_CLARIFICATIONS`, `MAX_WHAT_IF` | `2`, `5` | Aclaraciones por pregunta; hipótesis por sesión |

## Privacidad y uso

- **Use solo datos ficticios.** Las respuestas se envían al proveedor LLM configurado. Revise sus condiciones de uso de datos.
- La voz se transcribe **en su equipo**; el audio no se envía a terceros.
- Es un prototipo de investigación: **no** es un dispositivo médico, **no** diagnostica y **no** reemplaza la evaluación de un profesional de la salud.
