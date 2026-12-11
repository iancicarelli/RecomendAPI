# Especificación M3 — Validación del PMML al cargar (C liviano)

Repo: `~/Escritorio/Universidad/tree_based_recommender`, rama `CICARELLI` (M2 hecho, commit `039b10c`).
**No hacer commits**: el usuario los hace. Al terminar, detenerse y proponer el mensaje de commit.
**No copiar código de otras ramas.** Los cambios al Python deben ser genéricos, sin nada del dominio Vivifrail.
**Alcance mínimo**: lo justo para que los árboles intercambiables fallen temprano y con un mensaje claro. Nada más.

## Problema

Hoy un PMML mal escrito carga sin aviso y falla a mitad de la entrevista, después de que el usuario ya respondió (por ejemplo, un valor permitido sin rama devuelve `no_matching_branch`). En M6 se escribirán árboles a mano, así que es un riesgo real. M7 (contrafactuales) además necesita que todo valor permitido tenga una rama.

**Atributos de calidad.** Tolerancia a fallas (falla rápido, antes de la entrevista, con todos los errores juntos), verificación de conocimiento (opción 3b del README) y seguridad (lector XML endurecido).

## Diseño (SOLID: una responsabilidad por pieza)

| Pieza | Responsabilidad | Archivo |
|---|---|---|
| `TreeEngine` | Leer y recorrer el árbol (sin cambios de lógica) | `components/tree_engine.py` |
| Reglas | Cada una verifica **una** cosa y devuelve una lista de mensajes de error | `components/tree_validator.py` |
| `validate(engine)` | Ejecuta la lista `RULES` y junta los errores | `components/tree_validator.py` |
| `load_tree(path)` | Construir un árbol confiable: crear el motor, validarlo y devolverlo o lanzar un error | `components/tree_validator.py` (o `tree_loader.py`; elegir uno) |

### 1. Reglas como funciones en una lista (abierto/cerrado)

```python
def rule_xxx(engine) -> list[str]: ...   # mensajes en español, con el id del nodo

RULES = [rule_unique_ids, rule_decision_extensions, ...]

def validate(engine) -> list[str]:
    return [msg for rule in RULES for msg in rule(engine)]
```

Agregar una regla consiste en escribir una función y sumarla a `RULES`, sin tocar `validate`.
Las reglas usan los métodos públicos del motor (`get_children`, `get_node_info`, `get_decision`…) y **no vuelven a leer el XML**. Si hace falta leer el `DataDictionary` o el `MiningSchema`, agregar al motor métodos de lectura pequeños, como `get_data_fields()` → `{nombre: {valores}}` y `get_target_field()`.

**Reglas (todas son errores; no hay advertencias):**

1. Ids de nodo presentes y únicos.
2. Cada nodo de decisión tiene `question`, `input_field` y `allowed_values`.
3. El `input_field` existe en el `DataDictionary`. Si ese `DataField` declara valores, cada valor de `allowed_values` está entre ellos.
4. Cada hijo tiene un `SimplePredicate` con `field` igual al `input_field` del padre y `operator="equal"`.
5. El valor de cada hijo está en el `allowed_values` del padre y no se repite entre hermanos.
6. **Cobertura de ramas:** todo valor permitido, excepto `indeterminate` (constante `INDETERMINATE` del motor), tiene una rama. Nota para el README: esta regla la necesita M7, porque todo contrafactual debe poder recorrerse.
7. Cada hoja tiene `score`. Si el campo objetivo declara valores, el `score` está entre ellos.

### 2. `load_tree(path)`: la carga separada del motor

```python
class TreeValidationError(ValueError):
    def __init__(self, pmml_file, errors): ...   # guarda la lista y arma un mensaje legible

def load_tree(path) -> TreeEngine:
    engine = TreeEngine(path)          # lectura (lector endurecido)
    errors = validate(engine)
    if errors:
        raise TreeValidationError(path, errors)
    return engine
```

Estadística para la línea de inicio, como una función pequeña aparte en el mismo módulo:
`summarize(engine)` → `{"levels": profundidad máxima de nodos de decisión, "decision_nodes": n, "leaves": n}`.

### 3. Lector XML endurecido (en `TreeEngine.__init__`)

```python
parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
self.tree = etree.parse(pmml_file, parser)
```

Un XML mal formado debe terminar en un mensaje legible desde `main.py`, no en un traceback.

### 4. `main.py`

- Reemplazar `TreeEngine(pmml_file)` por `load_tree(pmml_file)`.
- Si se lanza `TreeValidationError` o hay un error de XML: mostrar `El árbol PMML <ruta> no es válido:` seguido de un error por línea con `  - `, y terminar con `sys.exit(1)` sin traceback.
- Si es válido, la línea de inicio queda así:
  `Árbol activo: tree/xxx.pmml (modelo, huella abc123...) · válido: 3 niveles, 7 hojas`
- La sesión JSON agrega `levels` y `leaves` al bloque `tree`.

## Pruebas (`tests/test_tree_validator.py`, sin LLM, stdlib `unittest`)

**Sin archivos PMML rotos en el repo.** Cada prueba copia `tests/fixtures/multinivel_demo.pmml` a memoria o a un archivo temporal (`tempfile`), le introduce **un** defecto con lxml o reemplazo de texto, y verifica que aparezca el error esperado.

- El fixture válido y `tree/architecture_tree.pmml` no producen errores.
- Una prueba por regla (7): id duplicado; falta `question`; campo fuera del `DataDictionary`; predicado con otro campo; valor repetido; valor permitido sin rama; hoja sin `score`.
- Varios defectos a la vez se reportan todos juntos (no solo el primero).
- Un XML mal formado produce un error controlado.
- `summarize` en el fixture de 3 niveles devuelve los niveles y hojas correctos.
- Las 12 pruebas de M2 siguen pasando.

Ejecutar: `python -m unittest discover -s tests -v`

## Fuera de alcance

- Advertencias (recomendación declarada sin hoja, menos de 3 niveles).
- Validación contra el XSD oficial de PMML 4.4.
- Herramienta de consola aparte para validar.
- Prueba que valida todos los archivos de `tree/`.
- Invariantes de seguridad del dominio: posible M3b después de M6.

## Atribución (para la documentación)

- Las reglas coinciden en buena parte con las de RIOS y cheuquel, porque son las que impone la convención de extensiones del curso.
- El lector XML endurecido es idea de RIOS.
- **Propio:** la separación entre motor, reglas y carga (SRP), las reglas como lista extensible (abierto/cerrado), la justificación de la cobertura de ramas por los contrafactuales, y las pruebas que alteran un árbol válido en lugar de usar archivos rotos.

Commit sugerido: `feat(tree): validate PMML structure on load with a rule-based validator`
