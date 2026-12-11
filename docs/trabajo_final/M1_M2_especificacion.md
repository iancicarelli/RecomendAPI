# Especificación M1 y M2 — para la sesión de implementación

Repo: `~/Escritorio/Universidad/tree_based_recommender`, rama `CICARELLI` (M0 hecho: merge de `main`, HEAD en `c0c4c62`).
**No hacer commits**: el usuario los hace. Al terminar cada mejora, detenerse y proponer el mensaje de commit.
Regla del profesor: los cambios al Python deben ser **genéricos** (nada del dominio Vivifrail en el código; el dominio vive en el PMML, que llega en M6).

---

## M1 — Árbol seleccionable desde `.env` (opción simple + huella del árbol)

**Problema actual.** `main.py` y `test_tree.py` tienen fija la ruta `"tree/architecture_tree.pmml"`: para cambiar de árbol hay que editar código.

**Decisión del usuario:** variable simple en `.env` (opción A, como DIAZ, URRUTIA y carcamo). **No** se resuelven las rutas desde la raíz del proyecto: el programa se ejecuta desde la raíz del repositorio, igual que el proyecto base (se documentará en el README). Se agrega la **huella SHA-256 del PMML** en la sesión, que es el aporte propio y continúa el `plan_hash` de RecomendAPI.

**Atributos de calidad.** Configurabilidad / mantenibilidad (cambiar de árbol sin tocar código, rúbrica 3). Reproducibilidad / trazabilidad: cada sesión identifica el contenido exacto del árbol que la produjo, aunque el archivo se edite después.

### Cambios

1. `config.py`: una línea, sin más cambios.
   ```python
   PMML_FILE = os.getenv("PMML_FILE", "tree/architecture_tree.pmml")
   ```
   Por defecto se usa el árbol original, para mantener la compatibilidad hasta M6.
2. `components/tree_engine.py`
   - Exponer `model_name`, leído del atributo `modelName` del `TreeModel`.
   - Exponer `fingerprint`: SHA-256 de los **bytes** del archivo PMML, en hexadecimal (`hashlib`, stdlib). Puede ir completo o recortado a 12 caracteres, como `plan_hash`; lo decide la sesión de implementación, pero debe ser consistente.
3. `main.py`
   - Usa `config.PMML_FILE` en lugar de la ruta fija.
   - Si el archivo no existe, muestra un mensaje claro y termina sin traceback, por ejemplo: `No se encontró el árbol PMML configurado en PMML_FILE: <ruta>`.
   - Al iniciar muestra el árbol activo: `Árbol activo: tree/xxx.pmml (modelo, huella abc123...)`.
   - La sesión JSON agrega un bloque:
     ```json
     "tree": {"pmml_file": "tree/xxx.pmml", "model_name": "...", "sha256": "..."}
     ```
4. `test_tree.py` (del profesor): usar `config.PMML_FILE` en lugar de la ruta fija.
5. `.env.example` (nuevo, versionado, sin clave real):
   ```env
   OPENROUTER_API_KEY=tu_api_key
   OPENROUTER_MODEL=openai/gpt-6-luna
   OPENROUTER_RECOMMENDER_MODEL=openai/gpt-6-luna
   # Árbol de decisión activo (ruta relativa a la raíz del proyecto; ejecutar desde la raíz)
   PMML_FILE=tree/architecture_tree.pmml
   ```
   Verificar que `.gitignore` siga ignorando `.env` (ya lo hace).

### Fuera de alcance de M1
- Resolver las rutas desde la raíz del proyecto (descartado por simplicidad).
- Opción `--pmml` por línea de comandos (la rúbrica pide `.env`).
- Validación del contenido del PMML (va en M3).

### Criterios de aceptación
- Con `PMML_FILE` sin definir, el programa corre igual que antes con el árbol original.
- Cambiar `PMML_FILE` en `.env` cambia el árbol sin tocar código.
- Una ruta inexistente produce un mensaje legible, no un traceback.
- Mismo archivo → misma huella; cambiar un solo carácter del PMML → otra huella. Agregar esta prueba sin LLM en M2, en `tests/test_tree_engine.py`.

### Atribución
Variable en `.env`: patrón común (DIAZ usa el mismo nombre, `PMML_FILE`). Huella SHA-256: propia, adaptada del `plan_hash` de RecomendAPI.

Commit sugerido: `feat(config): select PMML tree from .env and record its SHA-256 fingerprint`

---

## M2 — Motor multinivel genérico

**Problema actual (bug de diseño).** `TreeEngine.traverse(value)` (`components/tree_engine.py`) toma el `input_field` de la raíz y aplica **el mismo valor en todos los niveles**: solo funciona con árboles de una pregunta. `main.py` hace una sola pregunta. La rúbrica exige al menos 3 niveles.

**Atributo de calidad.** Mantenibilidad / evolución: el árbol puede crecer en niveles y preguntas sin cambiar el código; todo lo define el PMML.

### Diseño del motor (`components/tree_engine.py`)

Dos formas de recorrer el árbol sobre el mismo algoritmo:

1. **`run(ask)`, interactivo.** Empieza en la raíz y, mientras el nodo no sea hoja:
   - `info = get_node_info(node)`;
   - `answer = ask(info)`, donde `ask` devuelve un string o un dict con `"value"` y opcionalmente `"evidence"`;
   - busca el hijo cuyo `SimplePredicate` (operador `equal`) usa **el `input_field` de ese nodo** y el valor respondido;
   - agrega el paso a `path` y avanza.
2. **`traverse(answers)`, no interactivo.** `answers` es un `dict {input_field: valor}`. Se implementa como `run(lambda info: answers.get(info["input_field"]))`. Lo usarán las pruebas, la comparación v1/v2 (M6) y los contrafactuales (M7: recorrer el mismo árbol con una respuesta cambiada).
   - Compatibilidad: si `answers` no es un dict, se interpreta como el valor del campo de la raíz. Así `test_tree.py` y el árbol original siguen funcionando.

**Contrato del resultado.** Es compatible con DIAZ y con el `explainability.py` de Torres (interoperabilidad entre ramas):

```python
{
  "status": "completed" | "needs_answer" | "undetermined" | "invalid_value" | "no_matching_branch",
  "leaf": "<id hoja>" | None,
  "decision": "<score hoja>" | None,
  "path": [
    {"node", "question", "input_field", "answer", "evidence", "selected_branch"}
  ],
  # solo cuando el recorrido se detiene:
  "pending_node": "<id>",    # status needs_answer: falta la respuesta para ese nodo
  "stopped_at": "<id>",      # resto de estados de detención
  "unmatched_value": "<v>"
}
```

**Reglas de detención:**

| Situación | status |
|---|---|
| Se llegó a una hoja | `completed` |
| `ask`/`answers` no da valor para el nodo (`None`) | `needs_answer` + `pending_node`. Clave para M7: un contrafactual puede llevar a una rama con preguntas aún no hechas |
| Valor `indeterminate` y el nodo **tiene** una rama para él | se sigue la rama como cualquier otro valor (el árbol original la tiene) |
| Valor `indeterminate` y el nodo **no tiene** rama | `undetermined` + `stopped_at` |
| Valor que no está en `allowed_values` | `invalid_value` |
| Valor permitido pero sin hijo que lo acepte | `no_matching_branch` (inconsistencia del PMML; M3 la detectará al cargar) |

- `indeterminate` queda como constante `INDETERMINATE` del módulo (valor reservado).
- Extra útil para M6 y M7: `enumerate_paths()` devuelve `[(leaf_id, score, answers_dict)]` para todas las hojas, recorriendo los predicados. Sirve para probar que todas las hojas son alcanzables sin LLM.
- Nada de lógica de dominio en el motor.

### Origen y atribución (para el README)

- **No copiar archivos ni código de otras ramas.** Escribir la implementación desde esta especificación.
- El recorrido por nodo es la corrección de un defecto del motor base; varias ramas (DIAZ, RIOS, Torres, cheuquel) llegaron a soluciones equivalentes.
- **Adoptado a propósito, y se cita:** los nombres del contrato de resultado `needs_answer`/`pending_node` (DIAZ, Torres), por interoperabilidad. La idea de `enumerate_paths` para probar todas las hojas viene de RIOS.
- **Propio:**
  - `traverse(answers)` existe para soportar los contrafactuales (M7, de la propuesta RecomendAPI);
  - interpretación acotada a la pregunta actual;
  - la pregunta principal se registra en el historial;
  - eliminar la duplicación del historial en la sesión.

### Cambios en la conversación (`components/conversation.py`)

- `collect_answer(node_info)` ya trabaja por pregunta. Ahora se llama una vez por nodo y se pasa como `ask` a `engine.run(...)`.
- **Historial por pregunta.** Hoy el prompt de interpretación recibe toda la conversación acumulada. Con varias preguntas, el LLM podría usar respuestas de preguntas anteriores para la actual.
  - Decisión: el historial global se conserva (lo usa el recomendador), pero `interpret` y `clarify` reciben solo el tramo de la pregunta actual: la pregunta, la respuesta y las aclaraciones.
  - Implementación simple: guardar el índice de inicio en `collect_answer` y pasar `history[start:]`.
- Registrar la pregunta principal en el historial como `{"role": "assistant", "content": question}`. Hoy solo se registran las aclaraciones, así que el recomendador no ve qué se preguntó.
- `collect_answer` deja de devolver `"history"`. Hoy repite el historial completo en cada respuesta, y con N preguntas el JSON se duplica N veces. Devuelve `{"value", "status", "evidence"}`.
- Mostrar el avance: `Pregunta N` (sin total, porque depende de la rama).
- Sin cambios en los prompts todavía (M4 los hace genéricos).

### Cambios en `main.py`

```python
engine = TreeEngine(config.PMML_FILE)
conversation = Conversation()
result = engine.run(conversation.collect_answer)
recommendation = Recommender().generate(result, conversation.get_conversation_text())
```

- Sesión JSON: bloque `tree` de M1, `answers` (la lista `path` con evidencia), `decision` (el resultado sin duplicar el historial), `conversation` (historial una vez) y `recommendation`.
- Eliminar `"component": "C1"` o dejarlo; no aporta. Decisión de la sesión de implementación.
- Si `status != completed`, igual se llama al recomendador: el prompt ya maneja el caso indeterminado.

### Pruebas (sin LLM, sin red, solo stdlib `unittest`)

- `tests/fixtures/multinivel_demo.pmml`: árbol **genérico** de 3 niveles, con campos neutros (`nivel1`, `nivel2`, `nivel3`). Debe incluir:
  - una hoja temprana en el nivel 1;
  - una rama `indeterminate` explícita y un nodo sin rama `indeterminate`.
  - No se toca `tree/architecture_tree.pmml` del profesor.
- `tests/test_tree_engine.py`:
  - recorrido completo de 3 niveles con `traverse(dict)`;
  - cada nodo usa su propio campo (regresión del bug: el mismo valor en dos campos distintos lleva a hojas distintas);
  - `needs_answer` con `pending_node` correcto cuando falta un campo;
  - `indeterminate` con y sin rama;
  - `invalid_value`;
  - `run(ask)` con un `ask` falso que devuelve dicts con evidencia, y la evidencia queda en `path`;
  - `enumerate_paths()` alcanza todas las hojas del fixture;
  - compatibilidad: el árbol original con `traverse("both")` sigue dando `hybrid`.
- `test_tree.py` (el del profesor) debe seguir corriendo.
- Ejecutar: `python -m unittest discover -s tests -v`.

### Criterios de aceptación
- Todas las pruebas pasan sin `OPENROUTER_API_KEY`.
- Con el árbol original, `main.py` se comporta como antes: una pregunta y la misma decisión.
- Con el fixture de 3 niveles como `PMML_FILE`, `main.py` hace una pregunta por nivel y llega a la hoja correcta. Prueba manual con la API.

Commits sugeridos (dos, para mostrar la evolución):
1. `feat(tree): traverse multi-level trees using each node's input_field` (motor, fixture y pruebas)
2. `feat(interview): ask one question per tree node and scope interpretation to the current question` (conversación y main)

---

## Notas para pasos siguientes (no implementar ahora)
- M3: validar al cargar (campos, predicados contra el `input_field` del padre, `allowed_values` contra hijos, hojas con score declarado) y usar un parser XML seguro.
- M4: prompts sin reglas del dominio original, con `domain`/`value_hints`/`description` desde el PMML.
- M5: inyectar `llm` e `input_provider` en `Conversation`. Prerrequisito para la voz de cheuquel: reemplaza los `input()`.
