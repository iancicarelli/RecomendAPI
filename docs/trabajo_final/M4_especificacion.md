# Especificación M4 — Prompts genéricos con el dominio leído del PMML (B liviana)

Repo: `~/Escritorio/Universidad/tree_based_recommender`, rama `CICARELLI` (M3 hecho, commit `724982a`, 29 pruebas OK).
**No hacer commits**: el usuario los hace. Al terminar, detenerse y proponer el mensaje de commit.
**No copiar código de otras ramas.** Nada del dominio Vivifrail en Python ni en los prompts: el dominio llega en M6, dentro del PMML.

## Problemas que resuelve

1. Los prompts tienen el dominio de arquitectura escrito en el texto: "software architecture requirements interview", "You are a software architecture expert" y reglas sobre `data`/`expert`/`both`/`neither`. Cambiar `PMML_FILE` no cambia el dominio que percibe el LLM.
2. El LLM no sabe qué significa cada valor permitido. Por ejemplo, `7-9` o `B+`.
3. El recomendador recibe el recorrido como `str(result["path"])`, un diccionario de Python crudo.
4. El reemplazo de marcadores está duplicado en `Conversation.format_prompt` y en `Recommender.generate`, y se hace con `str.replace` en varias pasadas. Si el usuario escribe `{question}`, ese texto se vuelve a sustituir.

**Atributos de calidad.** Bajo acoplamiento (el código y los prompts no dependen del dominio; el conocimiento vive en el PMML), mantenibilidad (DRY, una sola función de prompts) y seguridad (el texto del usuario no se reinterpreta).

## 1. Convención de metadatos en el PMML (todo opcional)

Se usan `Extension`, el mecanismo estándar de PMML para datos propios. El árbol del profesor no tiene ninguno y debe seguir funcionando.

```xml
<Header>
  <Extension extender="architecture-recommender" name="domain"
             value="Frase que describe el dominio de la recomendación"/>
  ...
</Header>

<Node id="...">                       <!-- nodo de decisión -->
  <Extension ... name="question" .../>
  <Extension ... name="input_field" .../>
  <Extension ... name="allowed_values" value="a,b,indeterminate"/>
  <Extension ... name="value_hint:a" value="Qué significa elegir a"/>
  <Extension ... name="value_hint:b" value="Qué significa elegir b"/>
  ...
</Node>

<Node id="..." score="X">             <!-- hoja -->
  <Extension ... name="description" value="Qué significa la decisión X"/>
  <SimplePredicate .../>
</Node>
```

- **Una extensión por valor** (`value_hint:<valor>`). Decisión propia: no se usa una sola cadena con separadores (como RIOS), porque un `;` o una `,` dentro del texto la rompería.
- Orden: las `Extension` van antes del predicado, como ya ocurre con `question`.

## 2. Motor (`components/tree_engine.py`): solo lectura

- `get_domain()` → `str | None`. Lee `Header/Extension[@name='domain']`.
- `get_value_hints(node)` → `dict {valor: significado}` con las extensiones cuyo `name` empieza con `value_hint:`. Devuelve un dict vacío si no hay.
- `get_description(node)` → `str | None`. Lee la extensión `description`.
- `get_node_info(node)` agrega `"value_hints"`.
- El resultado `completed` de `run()` agrega `"decision_description"` con la descripción de la hoja, o `None`.
- Sin otros cambios de lógica.

## 3. Función única de prompts (`components/prompting.py`, nuevo)

```python
PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")   # las llaves del JSON de ejemplo no calzan

def render_prompt(filename, **values) -> str:
    # carga prompts/<filename>; reemplaza en UNA pasada con PLACEHOLDER.sub
    # si un marcador del prompt no tiene valor → ValueError (el prompt y el código no coinciden)
```

- `Conversation` y `Recommender` usan `render_prompt`. Se eliminan `Conversation.load_prompt`/`format_prompt` y el bucle de reemplazo de `Recommender`.
- Funciones auxiliares de formato en el mismo módulo, con texto por defecto si falta el dato:
  - `format_value_hints(allowed_values, hints)`: una línea por valor, `- 7-9: SPPB entre 7 y 9`. Un valor sin hint aparece solo con su nombre. Si no hay ningún hint: `(sin descripción de los valores)`.
  - Dominio ausente: `(no especificado)`. Descripción de la hoja ausente: `(sin descripción)`.

## 4. Recorrido legible para el recomendador

Función `describe_path(result)` en `components/recommender.py`, determinista y sin LLM. M7 la ampliará:

```
1. ¿Pregunta del nodo?
   → campo = valor (evidencia: ...)
2. ...
Decisión: X — descripción de la hoja
```

Si el estado no es `completed`, la última línea debe decir dónde y por qué se detuvo, usando `pending_node`/`stopped_at` y `status`.

## 5. Prompts reescritos de forma genérica (en inglés como los originales; la salida al usuario en español)

Mantener **exactamente** los formatos JSON de respuesta actuales para no tocar el parseo de `Conversation`.

| Prompt | Marcadores |
|---|---|
| `interpret_answer.prompt` | `{domain}`, `{question}`, `{input_field}`, `{allowed_values}`, `{value_hints}`, `{conversation}` |
| `clarify_answer.prompt` | `{domain}`, `{question}`, `{allowed_values}`, `{value_hints}`, `{conversation}` |
| `generate_recommendation.prompt` | `{domain}`, `{status}`, `{decision}`, `{decision_description}`, `{decision_path}`, `{conversation}` |

- Eliminar todas las reglas del dominio de arquitectura (data/expert/both/neither, "software architecture").
- Agregar la regla genérica: *usa el significado de cada valor tal como lo define el árbol*.
- Conservar: "The decision tree is authoritative. Do not change or replace its decision"; no inventar información; distinguir hechos de supuestos; explicar si el resultado no está determinado; evidencia y salida en español.
- Por ahora **no** agregar la regla de transcripción de voz: va con M8.

## 6. Conexión (`main.py`, `Conversation`, `Recommender`)

- `Conversation(llm=None, domain=None)` y `Recommender(llm=None, domain=None)`. `Recommender` gana el parámetro `llm`, que hace falta para probarlo sin clave; la inyección completa queda para M5.
- `main.py` pasa `engine.get_domain()` a ambos.
- Sesión JSON: agregar `"domain"` al bloque `tree`. `decision_description` ya viene en `decision`.

## 7. Regla nueva del validador (demuestra el diseño abierto/cerrado de M3)

En `components/tree_validator.py`: `rule_value_hints(engine)`. Para cada nodo de decisión, toda clave `value_hint:<v>` debe estar en su `allowed_values`. Error de ejemplo: `Nodo 'x': value_hint 'zz' no corresponde a ningún valor permitido`.
Se agrega al final de `RULES`; **`validate()` no se modifica**. Dejar esto explícito en el docstring o en la documentación como evidencia de OCP.

## 8. Pruebas (sin LLM, stdlib `unittest`)

- Agregar a `tests/fixtures/multinivel_demo.pmml` un `domain`, algunos `value_hint` (no en todos los valores) y `description` en algunas hojas. Las 29 pruebas previas deben seguir pasando.
- Motor: `get_domain`, `get_value_hints` y `get_description` con el fixture; con `tree/architecture_tree.pmml` devuelven `None` o dict vacío; `run()` completado incluye `decision_description`.
- `render_prompt`:
  - pasada única: un valor que contiene `{question}` queda literal;
  - un marcador sin valor lanza `ValueError`;
  - cada uno de los 3 prompts se renderiza con sus marcadores de la tabla y no le queda ningún `{nombre}` sin reemplazar.
- `format_value_hints`: con hints, sin hints y con algunos faltantes.
- `Conversation(llm=FakeLLM)`: el prompt de interpretación enviado contiene el dominio y el texto de un hint. Hace falta un LLM falso que guarde los prompts y devuelva JSON fijo; para leer la respuesta del usuario, reemplazar temporalmente `input` con `unittest.mock.patch("builtins.input")`.
- `Recommender(llm=FakeLLM)`: el prompt contiene `describe_path` legible, no un dict crudo, y la descripción de la hoja.
- `describe_path`: un caso completado y uno detenido (`needs_answer` o `undetermined`).
- Validador: `rule_value_hints` detecta un hint con un valor inexistente, y el fixture válido no da errores.

Ejecutar: `python -m unittest discover -s tests -v`

## Criterios de aceptación

- Con `tree/architecture_tree.pmml`, el programa funciona igual que antes, salvo que ya no aparece texto de arquitectura en los prompts.
- `grep -ri "architecture\|data-driven\|expert" prompts/` no devuelve nada.
- Con el fixture como `PMML_FILE`, el LLM recibe el dominio y el significado de los valores (verificable en la prueba con el LLM falso).

## Atribución (para la documentación)

- Dominio en `Header`, significado de los valores y descripción de las hojas como metadatos del PMML, y reemplazo en una sola pasada: ideas de RIOS (cheuquel llegó a algo similar). Se citan.
- **Propio:**
  - una extensión por valor, en lugar de una cadena con separadores;
  - valores por defecto que mantienen compatible el árbol original;
  - la regla del validador como demostración de abierto/cerrado.

Commits sugeridos:
1. `feat(tree): read domain, value hints and leaf descriptions from PMML extensions`: motor, regla del validador, fixture y pruebas.
2. `refactor(prompts): domain-agnostic prompts rendered in a single pass`: `prompting.py`, prompts, conversación, recomendador, `main` y pruebas.
