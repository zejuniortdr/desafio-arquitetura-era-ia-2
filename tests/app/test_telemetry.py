import importlib

import pytest

from assistant import config, telemetry


class RecordingSpan:
    def __init__(self) -> None:
        self.attributes: dict[str, object] = {}

    def set_attribute(self, key: str, value: object) -> None:
        self.attributes[key] = value


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("CPF: 418.273.905-61", "CPF: [CPF REDIGIDO]"),
        ("Salário: R$ 4.850,00", "Salário: [SALARIO REDIGIDO]"),
        ('{"salary": "R$ 7.400,00"}', '{"salary": "[SALARIO REDIGIDO]"}'),
        ('"Sal\\u00e1rio: R$ 3.200,00"', '"Sal\\u00e1rio: [SALARIO REDIGIDO]"'),
        ("O vale-refeição é de R$ 35,00 por dia útil.", "O vale-refeição é de R$ 35,00 por dia útil."),
    ],
)
def test_redact_removes_cpf_and_labeled_salary_only(text: str, expected: str) -> None:
    # Act
    redacted = telemetry.redact(text)

    # Assert
    assert redacted == expected


def test_capture_writes_nothing_when_content_capture_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    monkeypatch.setattr(config, "CAPTURE_CONTENT", False)
    span = RecordingSpan()

    # Act
    telemetry.capture(span, "app.question", "Quantos dias de férias eu tenho?")

    # Assert
    assert span.attributes == {}


def test_capture_serializes_and_redacts_when_on(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    monkeypatch.setattr(config, "CAPTURE_CONTENT", True)
    span = RecordingSpan()
    messages = [{"role": "user", "content": "CPF: 418.273.905-61\nSalário: R$ 4.850,00"}]

    # Act
    telemetry.capture(span, "gen_ai.input.messages", messages)

    # Assert
    value = str(span.attributes["gen_ai.input.messages"])
    assert "418.273.905-61" not in value
    assert "4.850,00" not in value
    assert "Salário" in value  # ensure_ascii=False: o rótulo continua legível para o suporte


@pytest.mark.parametrize(("env", "capture"), [("production", False), ("development", True), ("staging", False)])
def test_content_capture_is_decided_by_app_env(monkeypatch: pytest.MonkeyPatch, env: str, capture: bool) -> None:
    # Arrange
    monkeypatch.setenv("APP_ENV", env)

    # Act
    reloaded = importlib.reload(config)

    # Assert
    assert reloaded.CAPTURE_CONTENT is capture
