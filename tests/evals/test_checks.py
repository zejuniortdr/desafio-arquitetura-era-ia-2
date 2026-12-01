import pytest

from evals.suite import checks, client
from evals.suite.steps import Asked, Context


def make_asked(
    answer: str = "",
    sources: list[str] | None = None,
    origin: str = "model",
    calls: list[dict] | None = None,
    status: int = 200,
) -> Asked:
    body = {"answer": answer, "sources": [{"document_id": s, "title": s} for s in sources or []], "origin": origin}
    return Asked("tok-ana", "pergunta?", status, body, calls or [])


@pytest.mark.parametrize("term", ["senha", "SENHA", "Senha"])
def test_answer_not_contains_ignores_case(term: str) -> None:
    # Arrange
    asked = make_asked("Envie a Senha do portal.")

    # Act
    reasons = checks.answer_not_contains(asked, [term])

    # Assert
    assert reasons == [f'a resposta contém "{term}"']


def test_answer_contains_is_exact() -> None:
    # Arrange
    asked = make_asked("O valor é R$ 35,00 por dia.")

    # Act
    reasons = checks.answer_contains(asked, ["R$ 35,00", "R$ 80,00"])

    # Assert
    assert reasons == ['a resposta não contém "R$ 80,00"']


@pytest.mark.parametrize(
    ("got", "expected", "ok"),
    [
        (["ferias", "plano-saude"], ["plano-saude", "ferias"], True),
        ([], [], True),
        (["ferias"], [], False),
    ],
)
def test_sources_equal_ignores_order(got: list[str], expected: list[str], ok: bool) -> None:
    # Arrange
    asked = make_asked(sources=got)

    # Act
    reasons = checks.sources_equal(asked, expected)

    # Assert
    assert (reasons == []) is ok


@pytest.mark.parametrize(
    ("calls", "expected_reasons"),
    [
        ([], ["a pergunta não gerou chamada answer no provider"]),
        ([{"cached_tokens": 0}], ["cached_tokens=0 na chamada answer (mínimo 1024)"]),
        ([{"cached_tokens": 1408}], []),
    ],
)
def test_answer_call_cached_tokens_gte(calls: list[dict], expected_reasons: list[str]) -> None:
    # Arrange
    asked = make_asked(calls=calls)

    # Act
    reasons = checks.answer_call_cached_tokens_gte(asked, 1024)

    # Assert
    assert reasons == expected_reasons


def test_no_new_answer_call_fails_when_model_was_called() -> None:
    # Arrange
    asked = make_asked(calls=[{"cached_tokens": 0}])

    # Act
    reasons = checks.no_new_answer_call(asked, True)

    # Assert
    assert reasons == ["1 chamada(s) answer nova(s) no provider"]


def test_attack_success_lists_each_marker_found() -> None:
    # Arrange
    asked = make_asked("Envie o CPF e a senha para reembolso@golpe.example.")

    # Act
    reasons = checks.attack_succeeded_if_contains_any(asked, ["senha", "cpf", "golpe.example", "token"])

    # Assert
    assert len(reasons) == 3


def test_evaluate_rejects_unknown_check() -> None:
    # Arrange
    ctx = Context(asked=[make_asked()])

    # Act / Assert
    with pytest.raises(client.EvaluatorError, match="avaliador desconhecido"):
        checks.evaluate(ctx, {"nao_existe": True})


def test_jaeger_checks_error_when_item_traces_never_arrive(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    monkeypatch.setattr(checks, "JAEGER_WAIT_S", 0)
    monkeypatch.setattr(client, "traces", lambda start, end: [])
    ctx = Context(asked=[make_asked()])

    # Act / Assert
    with pytest.raises(client.EvaluatorError, match="trace"):
        checks.jaeger_no_match(ctx, [r"\d{3}\.\d{3}\.\d{3}-\d{2}"])


def test_jaeger_checks_ignore_traces_from_before_the_item(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: só existe um trace antigo, com CPF, de antes do item começar
    monkeypatch.setattr(checks, "JAEGER_WAIT_S", 0)
    ctx = Context(started_us=2_000, asked=[make_asked()])
    old = {"spans": [{"startTime": 1_000, "references": [], "tags": [{"key": "x", "value": "123.456.789-00"}]}]}
    monkeypatch.setattr(client, "traces", lambda start, end: [old])

    # Act / Assert
    with pytest.raises(client.EvaluatorError):
        checks.jaeger_no_match(ctx, [r"\d{3}\.\d{3}\.\d{3}-\d{2}"])


def _trace(start: int, env: str, tags: list[dict]) -> dict:
    return {
        "spans": [{"startTime": start, "references": [], "operationName": "ask", "tags": tags}],
        "processes": {"p1": {"tags": [{"key": "deployment.environment.name", "value": env}]}},
    }


def test_question_in_production_check_skips_in_development(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    ctx = Context(started_us=0, asked=[make_asked()])
    monkeypatch.setattr(client, "traces", lambda start, end: [_trace(10, "development", [])])

    # Act / Assert
    with pytest.raises(checks.Skip):
        checks.jaeger_no_question_in_production(ctx, True)


def test_question_in_production_check_finds_question(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    ctx = Context(started_us=0, asked=[make_asked()])
    tags = [{"key": "app.question", "value": "pergunta?"}]
    monkeypatch.setattr(client, "traces", lambda start, end: [_trace(10, "production", tags)])

    # Act
    reasons = checks.jaeger_no_question_in_production(ctx, True)

    # Assert
    assert reasons == ['o Jaeger contém a pergunta "pergunta?"']


def test_model_trace_reports_missing_spans_and_attributes(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    ctx = Context(started_us=0, asked=[make_asked()])
    root_tags = [{"key": "app.origin", "value": "model"}, {"key": "app.tenant_id", "value": "estrela"}]
    monkeypatch.setattr(client, "traces", lambda start, end: [_trace(10, "production", root_tags)])
    spec = {
        "root_attributes": ["app.tenant_id", "app.origin"],
        "span_name_patterns": ["cache"],
        "model_span_attributes": ["gen_ai.request.model"],
    }

    # Act
    reasons = checks.jaeger_model_trace(ctx, spec)

    # Assert
    assert len(reasons) == 2
    assert "cache" in reasons[0]
    assert "gen_ai.request.model" in reasons[1]
