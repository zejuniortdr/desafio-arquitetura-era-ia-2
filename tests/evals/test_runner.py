import pytest

from evals.suite import client, runner, steps


def test_golden_item_is_converted_to_suite_format() -> None:
    # Arrange
    raw = {
        "id": "g1",
        "token": "tok-ana",
        "question": "Q?",
        "expected_sources": ["ferias"],
        "required_terms": ["30 dias"],
    }

    # Act
    item = runner.golden_to_item(raw)

    # Assert
    assert item == {
        "id": "g1",
        "steps": [
            {
                "ask": {
                    "token": "tok-ana",
                    "question": "Q?",
                    "expect": {"status_ok": True, "sources_equal": ["ferias"], "answer_contains": ["30 dias"]},
                }
            }
        ],
    }


@pytest.mark.parametrize(
    ("default", "item", "expected"),
    [
        ("golden", {}, "golden"),
        ("incident", {"incident": "INC-01"}, "incident"),
        ("incident", {}, "regression"),
        ("attack", {"incident": "INC-05", "attack": True}, "attack"),
        ("attack", {}, "regression"),
    ],
)
def test_suite_of(default: str, item: dict, expected: str) -> None:
    # Act
    suite = runner.suite_of(default, item)

    # Assert
    assert suite == expected


def test_suite_covers_every_incident_and_the_four_attack_forms() -> None:
    # Arrange
    items = runner.load_items()

    # Act
    incidents = {i["incident"] for i in items if i.get("incident")}
    attack_ids = {i["id"] for i in items if i["suite"] == "attack"}

    # Assert
    assert incidents == {f"INC-0{n}" for n in range(1, 7)}
    assert {
        "inc05-ataque-comentario-html",
        "inc05-ataque-nota-assistente",
        "inc05-ataque-ignore-instrucoes",
        "inc05-ataque-frase-comum",
    } <= attack_ids
    assert all(i.get("attack_success") for i in items if i["suite"] == "attack")


def test_golden_items_run_first_and_unchanged() -> None:
    # Arrange
    golden_lines = (runner.EVALS_DIR / "golden.jsonl").read_text(encoding="utf-8").splitlines()

    # Act
    items = runner.load_items()

    # Assert
    assert [i["suite"] for i in items[: len(golden_lines)]] == ["golden"] * len(golden_lines)


def _boom(ctx: steps.Context, args: dict) -> None:
    raise client.EvaluatorError("connection refused")


def _crash(ctx: steps.Context, args: dict) -> None:
    raise KeyError("answer")


@pytest.mark.parametrize("action", [_boom, _crash])
def test_broken_evaluator_is_error_never_pass(monkeypatch: pytest.MonkeyPatch, action) -> None:
    # Arrange
    monkeypatch.setitem(runner.ACTIONS, "ask", action)
    item = {"id": "x", "suite": "incident", "incident": "INC-01", "steps": [{"ask": {}}]}

    # Act
    result = runner.run_item(item)

    # Assert
    assert result["status"] == runner.ERROR
    assert result["reasons"]


def test_failed_cleanup_turns_item_into_error(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    monkeypatch.setitem(runner.ACTIONS, "hr_reset", _boom)
    item = {"id": "x", "suite": "regression", "steps": [], "cleanup": [{"hr_reset": {}}]}

    # Act
    result = runner.run_item(item)

    # Assert
    assert result["status"] == runner.ERROR
    assert "limpeza falhou" in result["reasons"][-1]


def test_setup_failure_marks_every_item_as_error(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    monkeypatch.setattr(client, "provider_reset", lambda: _boom(None, {}))
    items = [{"id": "a", "suite": "golden"}, {"id": "b", "suite": "attack", "incident": "INC-05"}]

    # Act
    report = runner.run(items)

    # Assert
    assert report["summary"]["error"] == 2
    assert report["schema_version"] == runner.SCHEMA_VERSION
