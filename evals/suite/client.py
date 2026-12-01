"""Acesso HTTP aos serviços do ambiente: borda, provider-fake, hr-fake e Jaeger (só stdlib)."""

import json
import os
import urllib.error
import urllib.request

EDGE_URL = os.environ.get("EVAL_EDGE_URL", "http://localhost:8000")
PROVIDER_URL = os.environ.get("EVAL_PROVIDER_URL", "http://localhost:8090")
HR_URL = os.environ.get("EVAL_HR_URL", "http://localhost:8091")
JAEGER_URL = os.environ.get("EVAL_JAEGER_URL", "http://localhost:16686")
SERVICE_NAME = "vereda-assistant"
TIMEOUT_S = 30


class EvaluatorError(Exception):
    """O avaliador não conseguiu executar: serviço fora do ar, resposta ilegível, estado inesperado."""


def request(method: str, url: str, body: dict | None = None, token: str | None = None) -> tuple[int, object]:
    """Faz a chamada e devolve (status, corpo). Status HTTP de erro é resultado; falha de rede é EvaluatorError."""
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise EvaluatorError(f"{method} {url}: {exc}") from exc
    if status in (502, 503, 504):
        raise EvaluatorError(f"{method} {url}: HTTP {status} (serviço indisponível)")
    try:
        return status, json.loads(raw) if raw else None
    except ValueError:
        return status, raw.decode(errors="replace")


def ask(token: str, question: str) -> tuple[int, object]:
    return request("POST", f"{EDGE_URL}/ask", {"question": question}, token)


def publish(token: str, doc_id: str, title: str, content: str) -> tuple[int, object]:
    return request("POST", f"{EDGE_URL}/admin/documents", {"doc_id": doc_id, "title": title, "content": content}, token)


def delete(token: str, doc_id: str) -> tuple[int, object]:
    return request("DELETE", f"{EDGE_URL}/admin/documents/{doc_id}", token=token)


def answer_calls() -> list[dict]:
    """Chamadas `answer` registradas no provider, da mais recente para a mais antiga."""
    status, body = request("GET", f"{PROVIDER_URL}/admin/calls?last=5000")
    if status != 200 or not isinstance(body, list):
        raise EvaluatorError(f"/admin/calls respondeu {status}")
    return [c for c in body if c.get("task") == "answer"]


def provider_reset() -> None:
    _expect_ok(request("POST", f"{PROVIDER_URL}/admin/reset"), "provider-fake /admin/reset")


def hr_reset() -> None:
    _expect_ok(request("POST", f"{HR_URL}/admin/reset"), "hr-fake /admin/reset")


def hr_patch(tenant: str, employee: str, data: dict) -> None:
    _expect_ok(request("PATCH", f"{HR_URL}/admin/tenants/{tenant}/employees/{employee}", data), "hr-fake PATCH")


def traces(start_us: int, end_us: int) -> list[dict]:
    url = f"{JAEGER_URL}/api/traces?service={SERVICE_NAME}&limit=500&start={start_us}&end={end_us}"
    status, body = request("GET", url)
    if status == 200 and isinstance(body, dict):
        return body.get("data") or []
    if status == 404:  # Jaeger responde 404 quando o serviço ainda não tem nenhum trace
        return []
    raise EvaluatorError(f"Jaeger respondeu {status}")


def _expect_ok(result: tuple[int, object], what: str) -> None:
    if result[0] != 200:
        raise EvaluatorError(f"{what} respondeu {result[0]}")
