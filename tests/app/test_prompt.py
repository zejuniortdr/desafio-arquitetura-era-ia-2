"""INC-04: a parte fixa do prompt vem primeiro, para o cache de prefixo do provider (ADR 0003)."""

from datetime import datetime

import pytest

from assistant import prompt


class FrozenDatetime(datetime):
    moment: datetime

    @classmethod
    def now(cls, tz=None):  # noqa: ANN001, ANN206 - mesma assinatura de datetime.now
        return cls.moment


def messages_at(monkeypatch: pytest.MonkeyPatch, moment: datetime, question: str) -> list[dict]:
    FrozenDatetime.moment = moment
    monkeypatch.setattr(prompt, "datetime", FrozenDatetime)
    return prompt.build_messages("estrela", question, [], None)


def test_system_prompt_starts_with_the_fixed_manual() -> None:
    # Act
    system = prompt.system_prompt()

    # Assert
    assert system.startswith(prompt.MANUAL)


def test_calls_at_different_times_share_the_whole_manual_as_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    first = messages_at(monkeypatch, datetime(2026, 12, 1, 9, 0, 0, 123456, tzinfo=prompt.BRT), "Pergunta A?")
    second = messages_at(monkeypatch, datetime(2026, 12, 1, 9, 0, 1, 654321, tzinfo=prompt.BRT), "Pergunta B?")

    # Act
    a, b = first[0]["content"], second[0]["content"]
    common = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))

    # Assert
    assert common >= len(prompt.MANUAL)


def test_system_prompt_still_carries_current_date_and_time(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    moment = datetime(2026, 12, 1, 9, 0, 0, 123456, tzinfo=prompt.BRT)

    # Act
    system = messages_at(monkeypatch, moment, "Que dia é hoje?")[0]["content"]

    # Assert
    assert f"Data e hora atual: {moment.isoformat()}" in system


def test_employee_data_sent_to_the_model_leaves_out_cpf_and_salary() -> None:
    # Arrange
    employee = {
        "name": "Ana Souza",
        "cpf": "418.273.905-61",
        "salary": "R$ 4.850,00",
        "vacation_days": 18,
        "benefits": ["vale-refeição"],
    }

    # Act
    messages = prompt.build_messages("estrela", "Quantos dias de férias eu tenho?", [], employee)

    # Assert
    user = messages[1]["content"]
    assert "418.273.905-61" not in user
    assert "4.850,00" not in user
    assert "Saldo de férias disponível: 18 dias." in user
