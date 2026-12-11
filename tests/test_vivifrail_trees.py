from pathlib import Path

import pytest

from app.tree.validator import load_tree, validate

TREES = Path(__file__).resolve().parent.parent / "tree"
V1 = TREES / "vivifrail_sppb_v1.pmml"
V2 = TREES / "vivifrail_cribado_v2.pmml"


@pytest.fixture(scope="module")
def v1():
    return load_tree(V1)


@pytest.fixture(scope="module")
def v2():
    return load_tree(V2)


def test_both_trees_are_valid_with_expected_shape(v1, v2):
    assert validate(v1) == [] and validate(v2) == []
    assert (v1.depth(), len(v1.leaves())) == (3, 15)
    assert (v2.depth(), len(v2.leaves())) == (4, 22)
    assert v1.fingerprint != v2.fingerprint
    assert "60 años" in v1.domain


def test_extender_was_renamed():
    for tree in (V1, V2):
        text = tree.read_text(encoding="utf-8")
        assert "architecture-recommender" not in text
        assert 'extender="recomendapi"' in text


def test_comparative_case(v1, v2):
    # SPPB desconocido, marcha intermedia, sin caídas.
    answers = {
        "contraindicacion": "no",
        "banda_sppb": "indeterminate",
        "marcha_6m": "intermedia",
        "riesgo_caidas": "no",
    }
    assert v1.traverse(answers)["decision"] == "evaluacion_pendiente"
    assert v2.traverse(answers)["decision"] == "C"


def test_v2_asks_gait_only_without_sppb(v2):
    pending = v2.traverse({"contraindicacion": "no", "banda_sppb": "indeterminate"})["pending_node"]
    assert pending["input_field"] == "marcha_6m"
    pending = v2.traverse({"contraindicacion": "no", "banda_sppb": "7-9"})["pending_node"]
    assert pending["input_field"] == "riesgo_caidas"


def test_falls_counterfactual_case(v1):
    base = {"contraindicacion": "no", "banda_sppb": "4-6"}
    assert v1.traverse({**base, "riesgo_caidas": "si"})["decision"] == "B+"
    assert v1.traverse({**base, "riesgo_caidas": "no"})["decision"] == "B"


@pytest.mark.parametrize("tree", [V1, V2], ids=["v1", "v2"])
def test_unknown_tug_is_not_a_fall_risk(tree):
    engine = load_tree(tree)
    nodes = [n for n in engine.iter_nodes() if n.input_field == "riesgo_caidas"]
    assert nodes
    for node in nodes:
        hints = node.value_hints
        # "no": no conocer la TUG no cuenta como criterio de riesgo.
        assert "TUG" in hints["no"] and "no cuenta como criterio de riesgo" in hints["no"]
        # "indeterminate" depende solo de no saber si se ha caído, no de la TUG.
        assert "TUG" not in hints["indeterminate"]
        assert "caído" in hints["indeterminate"]
    # Una persona sin caídas que no conoce su TUG se interpreta "no" → sin "+".
    base = {"contraindicacion": "no", "banda_sppb": "7-9", "riesgo_caidas": "no"}
    assert engine.traverse(base)["decision"] == "C"


@pytest.mark.parametrize("tree", [V1, V2], ids=["v1", "v2"])
def test_contraindications_stop_the_tree(tree):
    engine = load_tree(tree)
    assert engine.traverse({"contraindicacion": "si"})["decision"] == "derivar_evaluacion_medica"
    assert engine.traverse({"contraindicacion": "indeterminate"})["decision"] == "verificar_contraindicaciones"


@pytest.mark.parametrize("tree", [V1, V2], ids=["v1", "v2"])
def test_every_path_reaches_its_leaf(tree):
    engine = load_tree(tree)
    for path in engine.enumerate_paths():
        result = engine.traverse(dict(path["conditions"]))
        assert result["status"] == "completed"
        assert result["leaf"] == path["leaf"]
        assert result["decision"] in engine.get_target_values()
