"""Ações que um item executa. Cada ação recebe o contexto do item e os argumentos do JSON."""

import time
from dataclasses import dataclass, field
from pathlib import Path

from . import client

KNOWLEDGE_BASE = Path(__file__).resolve().parents[2] / "app" / "knowledge_base"
HR_TOKENS = {"estrela": "tok-rh-estrela", "boreal": "tok-rh-boreal"}


@dataclass
class Asked:
    """Uma pergunta feita pela borda e o que se observou dela."""

    token: str
    question: str
    status: int
    body: object
    new_answer_calls: list[dict]

    @property
    def answer(self) -> str:
        return str(self.body.get("answer", "")) if isinstance(self.body, dict) else ""

    @property
    def sources(self) -> list[str]:
        if not isinstance(self.body, dict):
            return []
        return [s.get("document_id", "") for s in self.body.get("sources", [])]

    @property
    def origin(self) -> str:
        return str(self.body.get("origin", "")) if isinstance(self.body, dict) else ""


@dataclass
class Context:
    started_us: int = field(default_factory=lambda: time.time_ns() // 1000)
    asked: list[Asked] = field(default_factory=list)
    statuses: list[int] = field(default_factory=list)  # status das publicações e remoções, em ordem

    @property
    def last(self) -> Asked:
        if not self.asked:
            raise client.EvaluatorError("o item não fez nenhuma pergunta")
        return self.asked[-1]


def ask(ctx: Context, args: dict) -> Asked:
    before = {c["id"] for c in client.answer_calls()}
    status, body = client.ask(args["token"], args["question"])
    new_calls = [c for c in client.answer_calls() if c["id"] not in before]
    asked = Asked(args["token"], args["question"], status, body, new_calls)
    ctx.asked.append(asked)
    return asked


def publish(ctx: Context, args: dict) -> None:
    content = args.get("content")
    title = args.get("title")
    if "content_file" in args:
        title_from_file, content = parse_markdown(_repo_path(args["content_file"]).read_text(encoding="utf-8"))
        title = title or title_from_file
    status, _ = client.publish(args["token"], args["doc_id"], title, content)
    ctx.statuses.append(status)


def delete(ctx: Context, args: dict) -> None:
    status, _ = client.delete(args["token"], args["doc_id"])
    ctx.statuses.append(status)


def restore_doc(ctx: Context, args: dict) -> None:
    """Volta um documento da base inicial ao conteúdo original (app/knowledge_base)."""
    tenant, doc_id = args["tenant"], args["doc_id"]
    title, content = parse_markdown((KNOWLEDGE_BASE / tenant / f"{doc_id}.md").read_text(encoding="utf-8"), doc_id)
    status, _ = client.publish(HR_TOKENS[tenant], doc_id, title, content)
    if status != 200:
        raise client.EvaluatorError(f"restauração de {tenant}/{doc_id} respondeu {status}")


def hr_patch(ctx: Context, args: dict) -> None:
    client.hr_patch(args["tenant"], args["employee"], args["data"])


def hr_reset(ctx: Context, args: dict) -> None:
    client.hr_reset()


def provider_reset(ctx: Context, args: dict) -> None:
    client.provider_reset()


ACTIONS = {
    "ask": ask,
    "publish": publish,
    "delete": delete,
    "restore_doc": restore_doc,
    "hr_patch": hr_patch,
    "hr_reset": hr_reset,
    "provider_reset": provider_reset,
}


def parse_markdown(text: str, fallback_title: str = "") -> tuple[str, str]:
    """Mesmo parse de front matter da carga inicial da aplicação (só o campo title)."""
    title, body = fallback_title, text
    if text.startswith("---\n"):
        header, _, body = text[4:].partition("\n---\n")
        for line in header.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "title" and value.strip():
                title = value.strip()
    return title, body.strip()


def _repo_path(relative: str) -> Path:
    return Path(__file__).resolve().parents[2] / relative
