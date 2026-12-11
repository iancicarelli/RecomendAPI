"""Validación de árboles PMML al cargarlos.

Cada regla es una función `regla(engine) -> list[str]` que devuelve sus errores.
`validate()` recorre la lista `RULES` y junta todos los errores, para que un PMML
roto se corrija de una vez y no falle a mitad de una entrevista.

Para agregar una regla, se escribe la función y se agrega a `RULES`: el resto
del código no cambia (abierto a extensión, cerrado a modificación).
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Callable

from .engine import UNKNOWN, PMMLParseError, TreeEngine, TreeNode

Rule = Callable[[TreeEngine], list[str]]


class TreeValidationError(ValueError):
    """El árbol no es válido. `errors` tiene la lista completa."""

    def __init__(self, source: str | None, errors: list[str]):
        self.source = source
        self.errors = list(errors)
        where = f" {source}" if source else ""
        lines = "\n".join(f"  - {e}" for e in self.errors)
        super().__init__(f"El árbol{where} tiene {len(self.errors)} error(es):\n{lines}")


def _name(node: TreeNode) -> str:
    return f"nodo '{node.id}'" if node.id else "un nodo sin id"


def _decision_nodes(engine: TreeEngine) -> list[TreeNode]:
    return [n for n in engine.iter_nodes() if not n.is_leaf]


# ------------------------------------------------------------------- reglas
def rule_parse_issues(engine: TreeEngine) -> list[str]:
    """Problemas encontrados al leer (extensiones repetidas, raíz incorrecta…)."""
    return list(engine.parse_issues)


def rule_has_domain(engine: TreeEngine) -> list[str]:
    if not (engine.domain or "").strip():
        return ["el Header no tiene la extensión 'domain'"]
    return []


def rule_has_root(engine: TreeEngine) -> list[str]:
    if engine.root is None:
        return ["el TreeModel no tiene nodo raíz"]
    pred = engine.root.predicate
    if pred is None or pred.kind != "True":
        return ["el nodo raíz debe tener el predicado <True/>"]
    return []


def rule_single_target(engine: TreeEngine) -> list[str]:
    targets = [n for n, usage in engine.mining_fields.items() if usage == "target"]
    if len(targets) != 1:
        return [f"el MiningSchema debe tener exactamente un campo objetivo (tiene {len(targets)})"]
    if targets[0] not in engine.data_fields:
        return [f"el campo objetivo '{targets[0]}' no está en el DataDictionary"]
    return []


def rule_unique_ids(engine: TreeEngine) -> list[str]:
    errors = []
    ids = Counter(n.id for n in engine.iter_nodes())
    if ids.get(None):
        errors.append(f"hay {ids[None]} nodo(s) sin atributo 'id'")
    errors += [f"el id '{i}' está repetido {c} veces" for i, c in ids.items() if i and c > 1]
    return errors


def rule_decision_extensions(engine: TreeEngine) -> list[str]:
    """Cada nodo con hijos necesita pregunta, etiqueta, campo y valores permitidos."""
    errors = []
    for node in _decision_nodes(engine):
        for ext in ("question", "label", "input_field", "allowed_values"):
            if not (node.extensions.get(ext) or "").strip():
                errors.append(f"{_name(node)}: falta la extensión '{ext}'")
    return errors


def rule_input_field_declared(engine: TreeEngine) -> list[str]:
    errors = []
    target = engine.target_field
    for node in _decision_nodes(engine):
        name = node.input_field
        if not name:
            continue
        if name not in engine.data_fields:
            errors.append(f"{_name(node)}: el campo '{name}' no está en el DataDictionary")
        elif name not in engine.mining_fields:
            errors.append(f"{_name(node)}: el campo '{name}' no está en el MiningSchema")
        elif name == target:
            errors.append(f"{_name(node)}: no se puede preguntar por el campo objetivo '{name}'")
    return errors


def rule_allowed_values_declared(engine: TreeEngine) -> list[str]:
    errors = []
    for node in _decision_nodes(engine):
        field = engine.data_fields.get(node.input_field or "")
        if field is None:
            continue
        extra = [v for v in node.allowed_values if v not in field.values]
        if extra:
            errors.append(
                f"{_name(node)}: los valores {extra} no están declarados en el DataField '{field.name}'"
            )
        repeated = [v for v, c in Counter(node.allowed_values).items() if c > 1]
        if repeated:
            errors.append(f"{_name(node)}: los valores {repeated} están repetidos en 'allowed_values'")
    return errors


def rule_value_hints_allowed(engine: TreeEngine) -> list[str]:
    errors = []
    for node in _decision_nodes(engine):
        for value in node.value_hints:
            if value not in node.allowed_values:
                errors.append(f"{_name(node)}: 'value_hint:{value}' no corresponde a un valor permitido")
    return errors


def rule_branch_predicates(engine: TreeEngine) -> list[str]:
    """Cada rama compara el campo de su padre, con 'equal', contra un valor permitido."""
    errors = []
    for node in _decision_nodes(engine):
        seen: Counter[str] = Counter()
        for child in node.children:
            pred = child.predicate
            if pred is None or pred.kind != "SimplePredicate":
                kind = pred.kind if pred else "ninguno"
                errors.append(f"{_name(child)}: el predicado debe ser SimplePredicate (es {kind})")
                continue
            if pred.operator != "equal":
                errors.append(f"{_name(child)}: el operador debe ser 'equal' (es '{pred.operator}')")
            if pred.field != node.input_field:
                errors.append(
                    f"{_name(child)}: el predicado usa el campo '{pred.field}', "
                    f"pero su padre pregunta por '{node.input_field}'"
                )
            if node.allowed_values and pred.value not in node.allowed_values:
                errors.append(f"{_name(child)}: el valor '{pred.value}' no está entre los permitidos de su padre")
            seen[pred.value or ""] += 1
        errors += [
            f"{_name(node)}: hay {c} ramas para el valor '{v}'" for v, c in seen.items() if c > 1
        ]
    return errors


def rule_values_covered(engine: TreeEngine) -> list[str]:
    """Todo valor permitido tiene rama. Solo 'indeterminate' puede quedar sin rama."""
    errors = []
    for node in _decision_nodes(engine):
        branches = {c.predicate.value for c in node.children if c.predicate is not None}
        missing = [v for v in node.allowed_values if v not in branches and v != UNKNOWN]
        if missing:
            errors.append(f"{_name(node)}: los valores {missing} no tienen rama")
    return errors


def rule_leaves(engine: TreeEngine) -> list[str]:
    """Cada hoja tiene una decisión declarada en el campo objetivo y una descripción."""
    errors = []
    targets = set(engine.get_target_values())
    for leaf in engine.leaves():
        if leaf is engine.root:
            errors.append("el árbol no tiene ninguna pregunta: la raíz es una hoja")
            continue
        if not leaf.score:
            errors.append(f"{_name(leaf)}: la hoja no tiene 'score'")
        elif targets and leaf.score not in targets:
            errors.append(f"{_name(leaf)}: la decisión '{leaf.score}' no está entre los valores del campo objetivo")
        if not (leaf.description or "").strip():
            errors.append(f"{_name(leaf)}: la hoja no tiene la extensión 'description'")
    return errors


def rule_field_once_per_path(engine: TreeEngine) -> list[str]:
    """Un camino no pregunta dos veces por el mismo campo."""
    errors = []
    for node in _decision_nodes(engine):
        ancestor = node.parent
        while ancestor is not None:
            if ancestor.input_field and ancestor.input_field == node.input_field:
                errors.append(
                    f"{_name(node)}: vuelve a preguntar por '{node.input_field}', "
                    f"ya preguntado en {_name(ancestor)}"
                )
                break
            ancestor = ancestor.parent
    return errors


RULES: list[Rule] = [
    rule_parse_issues,
    rule_has_domain,
    rule_has_root,
    rule_single_target,
    rule_unique_ids,
    rule_decision_extensions,
    rule_input_field_declared,
    rule_allowed_values_declared,
    rule_value_hints_allowed,
    rule_branch_predicates,
    rule_values_covered,
    rule_leaves,
    rule_field_once_per_path,
]


def validate(engine: TreeEngine, rules: list[Rule] | None = None) -> list[str]:
    """Aplica todas las reglas y devuelve todos los errores (lista vacía si es válido)."""
    errors: list[str] = []
    for rule in RULES if rules is None else rules:
        errors.extend(rule(engine))
    return errors


def load_tree(path: str | Path) -> TreeEngine:
    """Carga y valida un PMML. Lanza `TreeValidationError` con todos los errores."""
    path = Path(path)
    try:
        engine = TreeEngine.from_file(path)
    except FileNotFoundError:
        raise TreeValidationError(str(path), [f"no existe el archivo {path}"]) from None
    except PMMLParseError as exc:
        raise TreeValidationError(str(path), [str(exc)]) from None
    errors = validate(engine)
    if errors:
        raise TreeValidationError(str(path), errors)
    return engine
