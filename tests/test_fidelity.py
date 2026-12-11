from app.fidelity import check_fidelity, decisions_in, numbers_in

ALL = ["A", "B", "B+", "C", "C+", "D", "derivar_evaluacion_medica"]


def test_decision_codes_are_detected_exactly():
    assert decisions_in("Su resultado sería B+.", ALL) == {"B+"}
    assert decisions_in("Pasaría de B+ a B.", ALL) == {"B+", "B"}
    assert decisions_in("Se recomienda derivar evaluacion medica.", ALL) == {"derivar_evaluacion_medica"}
    # La preposición "A" al inicio de una oración no es la decisión A.
    assert decisions_in("A partir de sus respuestas. A usted le corresponde B.", ALL) == {"B"}
    assert decisions_in("El resultado sería A.", ALL) == {"A"}


def test_numbers_are_normalized():
    assert numbers_in("entre 45–60 minutos, 7,5 s y 7.50 s, 05") == {"45", "60", "7.5", "5"}


def test_foreign_decision_is_rejected():
    out = check_fidelity("Pasaría a C.", "hechos", {"B+", "B"}, ALL)
    assert not out["ok"] and "C" in out["problems"][0]


def test_invented_number_is_rejected():
    out = check_fidelity("Haga 30 minutos diarios. Resultado B.", "Minutos: 45–60", {"B"}, ALL, {"B"})
    assert not out["ok"] and "30" in out["problems"][0]


def test_number_from_domain_is_accepted():
    facts = "Plan para personas de 60 años o más.\nResultado B"
    out = check_fidelity("Como persona de 60 años, su resultado sería B.", facts, {"B"}, ALL, {"B"})
    assert out == {"ok": True, "problems": []}


def test_missing_required_decision_and_empty_text():
    assert not check_fidelity("Todo bien.", "", {"B"}, ALL, {"B"})["ok"]
    assert not check_fidelity("  ", "", set(), ALL)["ok"]
