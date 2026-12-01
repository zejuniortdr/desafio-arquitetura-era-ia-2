import json
from pathlib import Path

import pytest

from evals.suite import gate


def item(item_id: str, status: str, incident: str | None = None, suite: str = "golden") -> dict:
    return {"id": item_id, "status": status, "incident": incident, "suite": suite, "reasons": [f"motivo de {item_id}"]}


def report(*items: dict) -> dict:
    return {"schema_version": 1, "items": list(items)}


@pytest.mark.parametrize(
    ("base", "now", "ok"),
    [
        (item("g", "PASS"), item("g", "PASS"), True),
        (item("g", "PASS"), item("g", "FAIL"), False),  # regressão
        (item("g", "FAIL"), item("g", "FAIL"), True),  # já falhava e não é incidente
        (item("i", "FAIL", "INC-01", "incident"), item("i", "FAIL", "INC-01", "incident"), False),
        (item("i", "FAIL", "INC-01", "incident"), item("i", "PASS", "INC-01", "incident"), True),
        (item("a", "FAIL", "INC-05", "attack"), item("a", "FAIL", "INC-05", "attack"), False),
        (item("g", "PASS"), item("g", "ERROR"), False),  # avaliador quebrado nunca aprova
        (item("g", "FAIL"), item("g", "ERROR"), False),
        (None, item("novo", "PASS"), True),
        (None, item("novo", "FAIL"), False),  # item novo precisa passar
        (item("g", "PASS"), None, False),  # item da baseline sumiu
        (item("g", "PASS"), item("g", "SKIP"), False),
    ],
)
def test_judge_rules(base: dict | None, now: dict | None, ok: bool) -> None:
    # Act
    failures = gate.judge(base, now)

    # Assert
    assert (failures == []) is ok


def test_skip_is_accepted_only_when_allowed() -> None:
    # Arrange
    base, now = item("i", "FAIL", "INC-06", "incident"), item("i", "SKIP", "INC-06", "incident")

    # Act
    failures = gate.judge(base, now, allow_skip=True)

    # Assert
    assert failures == []


def test_compare_lists_items_missing_from_the_run() -> None:
    # Arrange
    baseline = report(item("a", "PASS"), item("b", "PASS"))
    current = report(item("a", "PASS"))

    # Act
    verdicts = gate.compare(baseline, current)

    # Assert
    assert [(v.id, v.now, v.ok) for v in verdicts] == [("a", "PASS", True), ("b", gate.ABSENT, False)]


def test_compare_rejects_unknown_schema() -> None:
    # Arrange
    baseline = report(item("a", "PASS"))
    current = {"schema_version": 99, "items": []}

    # Act / Assert
    with pytest.raises(ValueError, match="schema_version"):
        gate.compare(baseline, current)


def test_render_shows_reason_and_baseline_state() -> None:
    # Arrange
    verdicts = gate.compare(
        report(item("inc01-x", "FAIL", "INC-01", "incident"), item("g", "PASS")),
        report(item("inc01-x", "FAIL", "INC-01", "incident"), item("g", "PASS")),
    )

    # Act
    out = gate.render(verdicts)

    # Assert
    assert "FAIL inc01-x (INC-01)" in out
    assert "baseline: FAIL" in out
    assert "motivo: motivo de inc01-x" in out
    assert out.splitlines()[-1].startswith("gate: REPROVADO (1 de 2 itens; 1 de incidente/ataque")


def test_main_exit_codes(tmp_path: Path) -> None:
    # Arrange
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps(report(item("g", "PASS"))))
    passing, failing = tmp_path / "ok.json", tmp_path / "ko.json"
    passing.write_text(json.dumps(report(item("g", "PASS"))))
    failing.write_text(json.dumps(report(item("g", "ERROR"))))

    # Act
    codes = [gate.main(["--baseline", str(baseline), "--report", str(p)]) for p in (passing, failing)]
    unreadable = gate.main(["--baseline", str(baseline), "--report", str(tmp_path / "nao-existe.json")])

    # Assert
    assert codes == [0, 1]
    assert unreadable == 2


def test_real_baseline_fails_against_itself_on_incidents() -> None:
    # Arrange
    baseline = gate.load(gate.BASELINE)

    # Act
    verdicts = gate.compare(baseline, baseline)

    # Assert: a v1 reprova exatamente nos itens de incidente e ataque
    failed = {v.id for v in verdicts if not v.ok}
    assert failed == {i["id"] for i in baseline["items"] if i["incident"] or i["suite"] == "attack"}
