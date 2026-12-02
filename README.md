# RecomendAPI

> ⚠️ **Prototipo exploratorio.** Reglas de ejemplo **sin validación profesional**. No diagnostica ni reemplaza a un profesional de la salud. Use **solo datos ficticios**.

RecomendAPI es un prototipo que recomienda un **plan semanal de ejercicio para personas mayores** y lo explica con **contrafactuales** («¿qué pasaría si ya no me doliera la rodilla?»). Forma parte de un proyecto de título sobre prevención del neuroenvejecimiento mediante ejercicio y telemedicina, y de una tarea de arquitectura sobre recomendadores inteligentes con LLM.

## Arquitectura: las reglas deciden, el LLM interpreta y explica

Sigue el principio de Xiao et al. (ENASE 2026): **el LLM no decide**.

```
 texto libre ──► [LLM: elicitación] ──► cambios PROPUESTOS ──► confirmación del usuario
                                                                        │
 formulario ───────────────────────────────────────────────► Perfil (pydantic)
                                                                        │
                                                  [Reglas deterministas R1–R6] ──► Plan + traza + hash
                                                                        │
                                   what-if: copia del perfil + MISMAS reglas ──► diff contrafactual
                                                                        │
                                       [LLM: redacción] ──► chequeo de fidelidad ──► texto (o plantilla)
```

| Módulo | Rol |
|---|---|
| `app/models.py` | Perfil (pydantic v2), contraindicaciones, validación campo a campo |
| `app/catalog.py` | 21 ejercicios **ilustrativos** (F01–F06, E01–E05, M01–M04, A01–A03, X01–X03) |
| `app/rules.py` | `build_plan(profile)`: función pura y determinista, traza R1–R6, `plan_hash` |
| `app/counterfactual.py` | `apply_changes`, `diff_plans`, `what_if` |
| `app/llm.py` | Gemini: `extract_changes`, `is_faithful`, `template_explanation`, `explain` |
| `app/main.py` | API FastAPI |
| `static/index.html` | Interfaz en HTML/JS puro, letra grande |

Garantías:
- Lo que propone el LLM **nunca se aplica sin confirmación** (`/api/extract` solo propone).
- Cada campo extraído se valida con pydantic; campos desconocidos o inválidos se descartan.
- La explicación del LLM se **rechaza** si menciona ejercicios del catálogo que no están en el resultado o números que no aparecen en él; en ese caso se usa una plantilla determinista. La respuesta indica la fuente (`"llm"` o `"plantilla"`).
- `/api/explain` recalcula el resultado en el servidor con las reglas; el cliente no puede inyectar un resultado.
- **Sin clave de Gemini todo funciona igual**: la extracción devuelve `{}` y la explicación usa la plantilla.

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

**Por qué rotar sobre el pool completo (R6):** si la rotación se hiciera sobre la lista ya filtrada, quitar un dolor desplazaría todos los índices y el diff contrafactual mostraría cambios en sesiones que el dolor no afectaba. Rotando sobre el pool completo, un bloqueo solo afecta a los huecos donde caía el ejercicio bloqueado (hay una prueba que lo verifica).

### Qué es oficial de Vivifrail y qué no

- **Tomado de Vivifrail:** la existencia de los pasaportes A–D y B+/C+, el uso del SPPB y de la marcha de 6 m, los criterios de riesgo de caídas (caídas, atención médica, < 0,8 m/s, TUG > 20 s) y la lista de contraindicaciones.
- **Por verificar:** la correspondencia exacta banda SPPB → letra. El folleto de Vivifrail usa las bandas 0–3 / 4–6 / 7–9 / 10–12, pero conviene confirmarla con la *Guía de prescripción* oficial y con la actualización 2026 del Ministerio de Sanidad (Anexo I).
- **Supuestos del prototipo:** pasaporte por marcha sin SPPB, minutos por sesión, reparto igualitario, máximo 5 sesiones y la combinación «o» de los criterios de riesgo.
- **No oficial:** el catálogo de ejercicios es **ilustrativo**, redactado para el prototipo; no es el catálogo de Vivifrail.

## Cómo ejecutarlo

Requiere Python 3.13 o superior.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Abra <http://127.0.0.1:8000>. La documentación interactiva de la API está en `/docs`.

### Configurar Gemini (opcional)

```bash
cp .env.example .env
# edite .env y complete GEMINI_API_KEY (y opcionalmente GEMINI_MODEL)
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

Las pruebas no usan red ni claves reales (Gemini se simula con mocks). Cubren umbrales de pasaporte, riesgo de caídas, bloqueo por contraindicación, determinismo del hash, exclusión por dolor y por aire, contrafactuales sin mutar el perfil, atribución correcta al quitar un dolor, errores 422 de la API y la capa LLM (extracción válida e inválida, explicación fiel e infiel con fallback).

## Privacidad y uso

- **Use solo datos ficticios.** El nivel gratuito de la API de Gemini puede usar lo que se envía para mejorar los productos de Google.
- Sin clave configurada, ningún dato sale de su equipo.
- Es un prototipo de investigación: **no** es un dispositivo médico, **no** diagnostica y **no** reemplaza la evaluación de un profesional de la salud.
