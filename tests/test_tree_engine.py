import hashlib
from pathlib import Path

import pytest

from app.tree.engine import PMMLParseError, TreeEngine

MINI = Path(__file__).parent / "fixtures" / "mini.pmml"


@pytest.fixture
def mini():
    return TreeEngine.from_file(MINI)


def test_each_node_uses_its_own_input_field(mini):
    # Si el motor reutilizara la respuesta de la raíz ("rojo"), llegaría a X.
    result = mini.traverse({"color": "rojo", "talla": "grande"})
    assert result["status"] == "completed"
    assert result["decision"] == "Y"
    assert [s["input_field"] for s in result["path"]] == ["color", "talla"]


def test_needs_answer_returns_pending_node(mini):
    first = mini.traverse({})
    assert first["status"] == "needs_answer"
    assert first["path"] == []
    assert first["pending_node"]["node"] == "root"
    assert first["pending_node"]["allowed_values"] == ["rojo", "azul", "indeterminate"]
    assert first["pending_node"]["value_hints"] == {"rojo": "Es rojo"}

    second = mini.traverse({"color": "rojo"})
    assert second["pending_node"]["node"] == "rojo"
    assert second["pending_node"]["question"] == "¿Talla?"


def test_path_records_every_step(mini):
    result = mini.traverse({"color": "rojo", "talla": "chica"}, evidence={"talla": "es pequeña"})
    assert result["leaf"] == "chica"
    assert result["description"] == "Hoja Z."
    assert result["path"][1] == {
        "node": "rojo",
        "question": "¿Talla?",
        "input_field": "talla",
        "answer": "chica",
        "evidence": "es pequeña",
        "selected_branch": "chica",
    }


def test_invalid_value(mini):
    result = mini.traverse({"color": "verde"})
    assert result["status"] == "invalid_value"
    assert (result["node"], result["answer"]) == ("root", "verde")
    assert result["path"][0]["selected_branch"] is None


def test_indeterminate_without_branch_is_undetermined(mini):
    result = mini.traverse({"color": "rojo", "talla": "indeterminate"})
    assert result["status"] == "undetermined"
    assert result["node"] == "rojo"


def test_allowed_value_without_branch_is_no_matching_branch():
    data = MINI.read_bytes().replace(b'value="rojo,azul,indeterminate"', b'value="rojo,azul,negro,indeterminate"')
    data = data.replace(b'<Value value="azul"/>', b'<Value value="azul"/><Value value="negro"/>', 1)
    result = TreeEngine(data).traverse({"color": "negro"})
    assert result["status"] == "no_matching_branch"


def test_fingerprint_is_sha256_of_file(mini):
    assert mini.fingerprint == hashlib.sha256(MINI.read_bytes()).hexdigest()
    changed = TreeEngine(MINI.read_bytes().replace(b"Hoja X.", b"Hoja X!"))
    assert changed.fingerprint != mini.fingerprint


def test_run_asks_until_decision(mini):
    asked = []

    def ask(node):
        asked.append(node["node"])
        return {"color": ("rojo", "rojo intenso"), "talla": "rojo"}[node["input_field"]]

    result = mini.run(ask)
    assert asked == ["root", "rojo"]
    assert result["decision"] == "X"
    assert result["path"][0]["evidence"] == "rojo intenso"


def test_queries(mini):
    assert mini.get_target_values() == ["X", "Y", "Z"]
    info = mini.get_fields_info()
    assert list(info) == ["color", "talla"]
    assert info["talla"]["label"] == "Talla"
    assert info["talla"]["nodes"] == ["rojo"]
    paths = mini.enumerate_paths()
    assert len(paths) == len(mini.leaves()) == 4
    assert {"leaf": "grande", "decision": "Y", "description": "Hoja Y.",
            "conditions": [("color", "rojo"), ("talla", "grande")]} in paths
    assert mini.depth() == 2
    assert mini.domain == "Árbol mínimo de prueba."


def test_enumerated_paths_reach_their_leaf(mini):
    for path in mini.enumerate_paths():
        result = mini.traverse(dict(path["conditions"]))
        assert result["leaf"] == path["leaf"]


def test_rejects_doctype_and_entities():
    evil = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><PMML>&e;</PMML>'
    with pytest.raises(PMMLParseError):
        TreeEngine(evil)


def test_rejects_malformed_xml():
    with pytest.raises(PMMLParseError):
        TreeEngine(b"<PMML><Header></PMML>")


def test_node_info_unknown_node(mini):
    with pytest.raises(KeyError):
        mini.node_info("no_existe")
