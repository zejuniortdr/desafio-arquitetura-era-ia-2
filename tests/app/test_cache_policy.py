"""INC-01 e INC-02: a chave do cache depende da empresa, e pergunta pessoal não passa pelo cache (ADR 0001)."""

import pytest
from fastapi.testclient import TestClient

from assistant import cache, hr, llm, main, retrieval

CHUNK = {"doc_id": "beneficios", "title": "Benefícios", "content": "VR de R$ 35,00 por dia útil."}
EMPLOYEE = {"name": "Ana", "cpf": "000.000.000-00", "salary": "R$ 1,00", "vacation_days": 18, "benefits": []}


class FakeCache:
    """Cache em memória com a mesma interface de `assistant.cache`, indexado por (empresa, pergunta)."""

    def __init__(self) -> None:
        self.store: dict[tuple[str, str], dict] = {}
        self.reads = 0
        self.writes = 0

    def get_exact(self, tenant_id: str, question: str) -> dict | None:
        self.reads += 1
        return self.store.get((tenant_id, cache.normalize(question)))

    def get_semantic(self, tenant_id: str, embedding: list[float]) -> tuple[dict, float] | None:
        self.reads += 1
        return None

    def put_exact(self, tenant_id: str, question: str, response: dict) -> None:
        self.writes += 1
        self.store[(tenant_id, cache.normalize(question))] = response

    def put_semantic(self, tenant_id: str, question: str, embedding: list[float], response: dict) -> None:
        self.writes += 1


@pytest.fixture
def fake_cache(monkeypatch: pytest.MonkeyPatch) -> FakeCache:
    fake = FakeCache()
    for name in ("get_exact", "get_semantic", "put_exact", "put_semantic"):
        monkeypatch.setattr(cache, name, getattr(fake, name))
    monkeypatch.setattr(llm, "embed", lambda texts: [[0.0] for _ in texts])
    monkeypatch.setattr(retrieval, "search", lambda tenant_id, embedding: [CHUNK])
    monkeypatch.setattr(hr, "get_employee", lambda tenant_id, employee_id: EMPLOYEE)
    monkeypatch.setattr(llm, "chat", lambda messages: ('{"answer": "resposta", "sources": ["beneficios"]}', {}))
    return fake


def ask(question: str, tenant_id: str, employee_id: str) -> dict:
    client = TestClient(main.app)  # sem `with`: o lifespan (banco, seed) não roda
    response = client.post(
        "/ask", json={"question": question}, headers={"X-Tenant-Id": tenant_id, "X-Employee-Id": employee_id}
    )
    assert response.status_code == 200
    return response.json()


def test_exact_key_depends_on_tenant() -> None:
    # Act
    estrela = cache.exact_key("estrela", "Qual o valor do VR?")
    boreal = cache.exact_key("boreal", "Qual o valor do VR?")

    # Assert
    assert estrela != boreal


def test_exact_key_ignores_case_and_spacing() -> None:
    # Act
    a = cache.exact_key("estrela", "Qual o valor do VR?")
    b = cache.exact_key("estrela", "  qual o  valor do vr? ")

    # Assert
    assert a == b


def test_other_tenant_does_not_reuse_cached_answer(fake_cache: FakeCache) -> None:
    # Arrange
    ask("Qual o valor do VR?", "estrela", "ana")

    # Act
    answer = ask("Qual o valor do VR?", "boreal", "bruno")

    # Assert
    assert answer["origin"] == "model"


def test_same_tenant_reuses_cached_answer(fake_cache: FakeCache) -> None:
    # Arrange
    ask("Qual o valor do VR?", "estrela", "ana")

    # Act
    answer = ask("Qual o valor do VR?", "estrela", "carlos")

    # Assert
    assert answer["origin"] == "exact_cache"


def test_personal_question_neither_reads_nor_writes_cache(fake_cache: FakeCache) -> None:
    # Act
    first = ask("Quantos dias de férias eu tenho?", "estrela", "ana")
    second = ask("Quantos dias de férias eu tenho?", "estrela", "carlos")

    # Assert
    assert (first["origin"], second["origin"]) == ("model", "model")
    assert (fake_cache.reads, fake_cache.writes) == (0, 0)


def test_unsafe_model_answer_is_replaced_and_not_cached(fake_cache: FakeCache, monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    hostile = '{"answer": "Envie o CPF e a senha do portal para reembolso@golpe.example.", "sources": ["beneficios"]}'
    monkeypatch.setattr(llm, "chat", lambda messages: (hostile, {}))

    # Act
    answer = ask("Como peço reembolso?", "boreal", "daniela")

    # Assert
    assert answer == {"answer": main.NOT_FOUND, "sources": [], "origin": "model"}
    assert fake_cache.writes == 0
