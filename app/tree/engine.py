"""Motor de árboles de decisión PMML (TreeModel).

El motor lee el PMML una vez y recorre el árbol con las respuestas confirmadas.
No guarda estado de la entrevista: `traverse(answers)` devuelve la decisión o el
nodo que falta. Cada nodo de decisión pregunta por su propio `input_field`.

La lectura es tolerante: un PMML incompleto se carga igual, para que el
validador pueda informar todos sus errores juntos (ver `validator.py`).
"""
from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

EXTENDER = "recomendapi"
UNKNOWN = "indeterminate"

COMPLETED = "completed"
NEEDS_ANSWER = "needs_answer"
UNDETERMINED = "undetermined"
INVALID_VALUE = "invalid_value"
NO_MATCHING_BRANCH = "no_matching_branch"


class PMMLParseError(ValueError):
    """El archivo no es XML aceptable (mal formado o con DTD/entidades)."""


@dataclass
class Predicate:
    """Condición de entrada a un nodo. `kind` es el nombre del elemento PMML."""

    kind: str
    field: str | None = None
    operator: str | None = None
    value: str | None = None


@dataclass
class TreeNode:
    id: str | None
    score: str | None
    predicate: Predicate | None
    extensions: dict[str, str]
    children: list["TreeNode"] = field(default_factory=list)
    parent: "TreeNode | None" = field(default=None, repr=False)

    @property
    def is_leaf(self) -> bool:
        return not self.children

    @property
    def input_field(self) -> str | None:
        return self.extensions.get("input_field")

    @property
    def question(self) -> str | None:
        return self.extensions.get("question")

    @property
    def label(self) -> str | None:
        return self.extensions.get("label")

    @property
    def description(self) -> str | None:
        return self.extensions.get("description")

    @property
    def allowed_values(self) -> list[str]:
        raw = self.extensions.get("allowed_values", "")
        return [v.strip() for v in raw.split(",") if v.strip()]

    @property
    def value_hints(self) -> dict[str, str]:
        prefix = "value_hint:"
        return {k[len(prefix):]: v for k, v in self.extensions.items() if k.startswith(prefix)}


@dataclass
class DataField:
    name: str
    optype: str | None
    values: list[str]


def _local(tag: str) -> str:
    """Nombre del elemento sin el espacio de nombres."""
    return tag.rsplit("}", 1)[-1]


def _children(elem: ET.Element, name: str) -> list[ET.Element]:
    return [c for c in elem if _local(c.tag) == name]


def _child(elem: ET.Element | None, name: str) -> ET.Element | None:
    if elem is None:
        return None
    found = _children(elem, name)
    return found[0] if found else None


def parse_xml(data: bytes) -> ET.Element:
    """Lee XML rechazando DTD y entidades (evita entidades externas y expansión)."""
    head = data.upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in head:
        raise PMMLParseError("El PMML no puede declarar DOCTYPE ni entidades")
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise PMMLParseError(f"XML mal formado: {exc}") from None


def _extensions(elem: ET.Element) -> tuple[dict[str, str], list[str]]:
    """Extensiones del elemento con nuestro `extender`, y avisos de lectura."""
    values: dict[str, str] = {}
    issues: list[str] = []
    for ext in _children(elem, "Extension"):
        if ext.get("extender") != EXTENDER:
            continue
        name = ext.get("name")
        if not name:
            issues.append("una Extension no tiene atributo 'name'")
            continue
        if name in values:
            issues.append(f"la extensión '{name}' está repetida")
        values[name] = ext.get("value", "")
    return values, issues


class TreeEngine:
    """Árbol PMML en memoria, con su recorrido y sus consultas."""

    def __init__(self, data: bytes, source: str | Path | None = None):
        self.source = str(source) if source is not None else None
        self.fingerprint = hashlib.sha256(data).hexdigest()
        self.parse_issues: list[str] = []

        root = parse_xml(data)
        if _local(root.tag) != "PMML":
            self.parse_issues.append(f"el elemento raíz es '{_local(root.tag)}' y no 'PMML'")

        header = _child(root, "Header")
        header_ext, issues = _extensions(header) if header is not None else ({}, [])
        self.parse_issues.extend(f"Header: {i}" for i in issues)
        self.domain: str | None = header_ext.get("domain")
        app = _child(header, "Application")
        self.application = app.get("name") if app is not None else None
        self.version = app.get("version") if app is not None else None

        self.data_fields: dict[str, DataField] = {}
        dictionary = _child(root, "DataDictionary")
        for df in _children(dictionary, "DataField") if dictionary is not None else []:
            name = df.get("name") or ""
            if name in self.data_fields:
                self.parse_issues.append(f"el DataField '{name}' está repetido")
            self.data_fields[name] = DataField(
                name=name,
                optype=df.get("optype"),
                values=[v.get("value", "") for v in _children(df, "Value")],
            )

        model = _child(root, "TreeModel")
        self.model_name = model.get("modelName") if model is not None else None
        self.mining_fields: dict[str, str] = {}
        schema = _child(model, "MiningSchema")
        if schema is not None:
            for mf in _children(schema, "MiningField"):
                self.mining_fields[mf.get("name") or ""] = mf.get("usageType", "active")

        top = _child(model, "Node")
        self.root: TreeNode | None = self._read_node(top, None) if top is not None else None

        self.nodes: dict[str, TreeNode] = {}
        for node in self.iter_nodes():
            if node.id and node.id not in self.nodes:
                self.nodes[node.id] = node

    # ------------------------------------------------------------------ lectura
    @classmethod
    def from_file(cls, path: str | Path) -> "TreeEngine":
        path = Path(path)
        return cls(path.read_bytes(), source=path)

    def _read_node(self, elem: ET.Element, parent: TreeNode | None) -> TreeNode:
        ext, issues = _extensions(elem)
        node_id = elem.get("id")
        self.parse_issues.extend(f"nodo '{node_id}': {i}" for i in issues)
        node = TreeNode(
            id=node_id,
            score=elem.get("score"),
            predicate=self._read_predicate(elem),
            extensions=ext,
            parent=parent,
        )
        node.children = [self._read_node(c, node) for c in _children(elem, "Node")]
        return node

    @staticmethod
    def _read_predicate(elem: ET.Element) -> Predicate | None:
        for child in elem:
            kind = _local(child.tag)
            if kind in ("Node", "Extension", "ScoreDistribution", "Partition"):
                continue
            return Predicate(
                kind=kind,
                field=child.get("field"),
                operator=child.get("operator"),
                value=child.get("value"),
            )
        return None

    # ---------------------------------------------------------------- consultas
    def iter_nodes(self):
        """Todos los nodos, en orden de documento."""
        stack = [self.root] if self.root is not None else []
        while stack:
            node = stack.pop()
            yield node
            stack.extend(reversed(node.children))

    @property
    def target_field(self) -> str | None:
        targets = [n for n, usage in self.mining_fields.items() if usage == "target"]
        return targets[0] if len(targets) == 1 else None

    @property
    def name(self) -> str:
        return self.application or self.model_name or "árbol sin nombre"

    def leaves(self) -> list[TreeNode]:
        return [n for n in self.iter_nodes() if n.is_leaf]

    def depth(self) -> int:
        """Niveles: la mayor cantidad de preguntas en un camino de la raíz a una hoja."""

        def levels(node: TreeNode) -> int:
            if node.is_leaf:
                return 0
            return 1 + max(levels(c) for c in node.children)

        return levels(self.root) if self.root is not None else 0

    def get_target_values(self) -> list[str]:
        target = self.target_field
        if target is None or target not in self.data_fields:
            return []
        return list(self.data_fields[target].values)

    def get_fields_info(self) -> dict[str, dict[str, Any]]:
        """Por cada campo preguntado: etiqueta, pregunta, valores permitidos y pistas.

        Si varios nodos preguntan el mismo campo, se usa el primero en el documento.
        """
        info: dict[str, dict[str, Any]] = {}
        for node in self.iter_nodes():
            name = node.input_field
            if node.is_leaf or not name or name in info:
                continue
            info[name] = {
                "label": node.label or name,
                "question": node.question,
                "allowed_values": node.allowed_values,
                "value_hints": node.value_hints,
                "nodes": [],
            }
        for node in self.iter_nodes():
            if not node.is_leaf and node.input_field in info:
                info[node.input_field]["nodes"].append(node.id)
        return info

    def enumerate_paths(self) -> list[dict[str, Any]]:
        """Todos los caminos raíz → hoja, con sus condiciones."""
        paths: list[dict[str, Any]] = []

        def walk(node: TreeNode, conditions: list[tuple[str, str]]):
            if node.is_leaf:
                paths.append({
                    "leaf": node.id,
                    "decision": node.score,
                    "description": node.description,
                    "conditions": list(conditions),
                })
                return
            for child in node.children:
                pred = child.predicate
                step = [(pred.field, pred.value)] if pred and pred.kind == "SimplePredicate" else []
                walk(child, conditions + step)

        if self.root is not None:
            walk(self.root, [])
        return paths

    def node_info(self, node_id: str) -> dict[str, Any]:
        """Datos públicos de un nodo de decisión (para la API). `KeyError` si no existe."""
        node = self.nodes[node_id]
        return {
            "node": node.id,
            "question": node.question,
            "label": node.label,
            "input_field": node.input_field,
            "allowed_values": node.allowed_values,
            "value_hints": node.value_hints,
        }

    def summary(self) -> dict[str, Any]:
        return {
            "file": Path(self.source).name if self.source else None,
            "name": self.name,
            "model": self.model_name,
            "version": self.version,
            "fingerprint": self.fingerprint,
            "levels": self.depth(),
            "leaves": len(self.leaves()),
            "domain": self.domain,
        }

    # ---------------------------------------------------------------- recorrido
    @staticmethod
    def _branch_for(node: TreeNode, value: str) -> TreeNode | None:
        for child in node.children:
            pred = child.predicate
            if (
                pred is not None
                and pred.kind == "SimplePredicate"
                and pred.operator == "equal"
                and pred.field == node.input_field
                and pred.value == value
            ):
                return child
        return None

    def traverse(
        self,
        answers: Mapping[str, str],
        evidence: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        """Recorre el árbol con las respuestas dadas (campo → valor).

        Devuelve un dict con `status` y `path`. Según el estado:
        - completed: `decision`, `leaf`, `description`.
        - needs_answer: `pending_node` con la pregunta que falta.
        - undetermined / invalid_value / no_matching_branch: `node`, `input_field`, `answer`.
        """
        if self.root is None:
            raise ValueError("El árbol no tiene nodo raíz")
        evidence = evidence or {}
        path: list[dict[str, Any]] = []
        node = self.root

        while not node.is_leaf:
            name = node.input_field
            if name not in answers or answers[name] is None:
                return {"status": NEEDS_ANSWER, "path": path, "pending_node": self.node_info(node.id)}

            answer = str(answers[name])
            step = {
                "node": node.id,
                "question": node.question,
                "input_field": name,
                "answer": answer,
                "evidence": evidence.get(name),
                "selected_branch": None,
            }
            path.append(step)
            failure = {"path": path, "node": node.id, "input_field": name, "answer": answer}

            if answer not in node.allowed_values:
                return {"status": INVALID_VALUE, **failure}
            branch = self._branch_for(node, answer)
            if branch is None:
                status = UNDETERMINED if answer == UNKNOWN else NO_MATCHING_BRANCH
                return {"status": status, **failure}
            step["selected_branch"] = branch.id
            node = branch

        if node.score is None:
            return {"status": UNDETERMINED, "path": path, "node": node.id, "input_field": None, "answer": None}
        return {
            "status": COMPLETED,
            "path": path,
            "decision": node.score,
            "leaf": node.id,
            "description": node.description,
        }

    def run(self, ask: Callable[[dict[str, Any]], Any]) -> dict[str, Any]:
        """Entrevista completa: llama a `ask(nodo)` por cada pregunta pendiente.

        `ask` devuelve el valor, o una tupla `(valor, evidencia)`.
        """
        answers: dict[str, str] = {}
        evidence: dict[str, str] = {}
        while True:
            result = self.traverse(answers, evidence)
            if result["status"] != NEEDS_ANSWER:
                return result
            pending = result["pending_node"]
            reply = ask(pending)
            if isinstance(reply, tuple):
                value, said = reply
                if said is not None:
                    evidence[pending["input_field"]] = said
            else:
                value = reply
            answers[pending["input_field"]] = value
