from pathlib import Path

import pytest

from app.tree.engine import TreeEngine
from app.tree.validator import RULES, TreeValidationError, load_tree, validate

FIXTURES = Path(__file__).parent / "fixtures"

BROKEN = b"""<?xml version="1.0" encoding="UTF-8"?>
<PMML version="4.4" xmlns="http://www.dmg.org/PMML-4_4">
  <Header><Application name="Roto"/></Header>
  <DataDictionary>
    <DataField name="a" optype="categorical"><Value value="si"/><Value value="no"/></DataField>
    <DataField name="out" optype="categorical"><Value value="OK"/></DataField>
  </DataDictionary>
  <TreeModel modelName="Roto">
    <MiningSchema><MiningField name="a"/><MiningField name="out" usageType="target"/></MiningSchema>
    <Node id="root">
      <Extension extender="recomendapi" name="input_field" value="a"/>
      <Extension extender="recomendapi" name="allowed_values" value="si,no,quizas"/>
      <True/>
      <Node id="hoja" score="OK">
        <SimplePredicate field="b" operator="equal" value="si"/>
      </Node>
      <Node id="hoja" score="MAL">
        <Extension extender="recomendapi" name="description" value="d"/>
        <SimplePredicate field="a" operator="greaterThan" value="no"/>
      </Node>
    </Node>
  </TreeModel>
</PMML>
"""


def test_mini_fixture_is_valid():
    assert validate(TreeEngine.from_file(FIXTURES / "mini.pmml")) == []


def test_broken_tree_reports_all_errors():
    errors = validate(TreeEngine(BROKEN))
    expected_fragments = [
        "'domain'",                      # sin dominio
        "falta la extensión 'question'",
        "falta la extensión 'label'",
        "['quizas'] no están declarados",
        "usa el campo 'b'",
        "el operador debe ser 'equal'",
        "el id 'hoja' está repetido",
        "la decisión 'MAL'",
        "no tiene la extensión 'description'",
    ]
    for fragment in expected_fragments:
        assert any(fragment in e for e in errors), f"falta un error con {fragment!r}: {errors}"


def test_load_tree_raises_with_full_list(tmp_path):
    broken = tmp_path / "roto.pmml"
    broken.write_bytes(BROKEN)
    with pytest.raises(TreeValidationError) as info:
        load_tree(broken)
    assert len(info.value.errors) >= 9
    assert str(len(info.value.errors)) in str(info.value)


def test_load_tree_missing_file_and_bad_xml(tmp_path):
    with pytest.raises(TreeValidationError, match="no existe"):
        load_tree(tmp_path / "nada.pmml")
    bad = tmp_path / "malo.pmml"
    bad.write_bytes(b"<PMML>")
    with pytest.raises(TreeValidationError, match="mal formado"):
        load_tree(bad)


def test_rules_are_an_open_list():
    def always_fails(engine):
        return ["regla nueva"]

    engine = TreeEngine.from_file(FIXTURES / "mini.pmml")
    assert validate(engine, rules=[*RULES, always_fails]) == ["regla nueva"]


def test_field_asked_twice_on_a_path_is_an_error():
    data = (FIXTURES / "mini.pmml").read_bytes().replace(
        b'name="input_field" value="talla"', b'name="input_field" value="color"'
    )
    errors = validate(TreeEngine(data))
    assert any("vuelve a preguntar por 'color'" in e for e in errors)
