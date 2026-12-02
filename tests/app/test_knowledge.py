"""INC-03: a reindexação tira do índice o que saiu da base e invalida o cache da empresa (ADR 0002)."""

import pytest

from assistant import cache, knowledge


def test_plan_lists_removed_documents() -> None:
    # Arrange
    documents = {"ferias": "h1"}
    indexed = {"ferias": "h1", "reembolso-academia": "h2"}

    # Act
    plan = knowledge.plan(documents, indexed)

    # Assert
    assert plan == knowledge.Plan(changed=[], unchanged=["ferias"], removed=["reembolso-academia"])


def test_plan_reindexes_new_and_changed_documents() -> None:
    # Arrange
    documents = {"home-office": "novo", "refeitorio": "h3", "ferias": "h1"}
    indexed = {"home-office": "antigo", "ferias": "h1"}

    # Act
    plan = knowledge.plan(documents, indexed)

    # Assert
    assert plan == knowledge.Plan(changed=["home-office", "refeitorio"], unchanged=["ferias"], removed=[])


@pytest.mark.parametrize(
    ("plan", "invalidates"),
    [
        (knowledge.Plan(changed=["home-office"], unchanged=[], removed=[]), True),
        (knowledge.Plan(changed=[], unchanged=["ferias"], removed=["reembolso-academia"]), True),
        (knowledge.Plan(changed=[], unchanged=["ferias"], removed=[]), False),
    ],
)
def test_apply_invalidates_tenant_cache_only_when_the_base_changed(
    monkeypatch: pytest.MonkeyPatch, plan: knowledge.Plan, invalidates: bool
) -> None:
    # Arrange
    invalidated: list[str] = []
    monkeypatch.setattr(knowledge, "_index", lambda tenant_id, documents, plan: None)
    monkeypatch.setattr(cache, "invalidate", invalidated.append)

    # Act
    knowledge.apply("estrela", {}, plan)

    # Assert
    assert invalidated == (["estrela"] if invalidates else [])
