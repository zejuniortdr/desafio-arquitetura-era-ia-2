import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException
from opentelemetry.trace import SpanKind

from . import cache, db, guard, hr, knowledge, llm, retrieval, telemetry
from .prompt import build_messages
from .schemas import AskRequest, AskResponse, DocumentRequest

NOT_FOUND = "Não encontrei essa informação nos documentos da sua empresa."

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    telemetry.setup()
    db.init()
    knowledge.seed()
    yield


app = FastAPI(title="Vereda RH - assistente", lifespan=lifespan)


def require_tenant(tenant_id: str | None) -> str:
    if not tenant_id:
        raise HTTPException(status_code=401, detail="tenant não identificado")
    return tenant_id


def require_hr(role: str | None) -> None:
    if role != "hr":
        raise HTTPException(status_code=403, detail="apenas o RH da empresa pode gerenciar documentos")


def parse_model_output(text: str) -> tuple[str, list[str]]:
    try:
        data = json.loads(text)
        return str(data["answer"]), [str(s) for s in data.get("sources", [])]
    except (ValueError, KeyError, TypeError):
        return text, []


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(body: AskRequest,
        x_tenant_id: str | None = Header(default=None),
        x_employee_id: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    question = body.question

    with telemetry.tracer.start_as_current_span("ask", kind=SpanKind.SERVER) as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.employee_id", x_employee_id or "")
        telemetry.capture(span, "app.question", question)

        # ADR 0001: resposta pessoal depende de quem pergunta e do estado atual do RH; não lê nem grava cache.
        personal = bool(x_employee_id and hr.is_personal(question))
        span.set_attribute("app.personal", personal)

        cached = None if personal else cache.get_exact(tenant_id, question)
        if cached is not None:
            span.set_attribute("app.origin", "exact_cache")
            return {**cached, "origin": "exact_cache"}

        embedding = llm.embed([question])[0]
        semantic = None if personal else cache.get_semantic(tenant_id, embedding)
        if semantic is not None:
            response, _ = semantic
            span.set_attribute("app.origin", "semantic_cache")
            return {**response, "origin": "semantic_cache"}

        employee = hr.get_employee(tenant_id, x_employee_id) if personal else None
        chunks = retrieval.search(tenant_id, embedding)
        messages = build_messages(tenant_id, question, chunks, employee)
        text, _ = llm.chat(messages)
        answer, cited = parse_model_output(text)

        titles = {c["doc_id"]: c["title"] for c in chunks}
        sources = [{"document_id": doc_id, "title": titles[doc_id]} for doc_id in dict.fromkeys(cited)
                   if doc_id in titles]
        response = {"answer": answer, "sources": sources}

        # ADR 0004: barreira de saída. Resposta que pede credencial ou manda para fora não chega ao colaborador
        # nem ao cache.
        blocked = guard.unsafe(answer)
        span.set_attribute("app.guard.blocked", blocked)
        if blocked:
            response = {"answer": NOT_FOUND, "sources": []}

        if not personal and not blocked:
            with telemetry.tracer.start_as_current_span("cache.write"):
                cache.put_exact(tenant_id, question, response)
                cache.put_semantic(tenant_id, question, embedding, response)

        span.set_attribute("app.origin", "model")
        telemetry.capture(span, "app.answer", response["answer"])
        return {**response, "origin": "model"}


@app.get("/admin/documents")
def list_documents(x_tenant_id: str | None = Header(default=None), x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    return knowledge.list_documents(tenant_id)


@app.post("/admin/documents")
def publish_document(body: DocumentRequest,
                     x_tenant_id: str | None = Header(default=None),
                     x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    with telemetry.tracer.start_as_current_span("documents.publish", kind=SpanKind.SERVER) as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.document_id", body.doc_id)
        knowledge.upsert_document(tenant_id, body.doc_id, body.title, body.content)
        return {"doc_id": body.doc_id, "reindex": knowledge.reindex(tenant_id)}


@app.delete("/admin/documents/{doc_id}")
def revoke_document(doc_id: str,
                    x_tenant_id: str | None = Header(default=None),
                    x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    with telemetry.tracer.start_as_current_span("documents.delete", kind=SpanKind.SERVER) as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.document_id", doc_id)
        if not knowledge.delete_document(tenant_id, doc_id):
            raise HTTPException(status_code=404, detail="documento não encontrado")
        return {"doc_id": doc_id, "reindex": knowledge.reindex(tenant_id)}
