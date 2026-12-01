"""Roda a suíte de avaliação pela borda e grava um relatório JSON por execução.

Uso: python3 -m evals.suite.runner [--output CAMINHO] [--only ID[,ID...]]
Código de saída: 0 quando a suíte executou (mesmo com itens FAIL/ERROR); 2 quando nem começou.
A decisão de aprovar ou reprovar é do gate, não do runner.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import client
from .checks import Skip, evaluate
from .steps import ACTIONS, Context

SCHEMA_VERSION = 1
EVALS_DIR = Path(__file__).resolve().parents[1]
REPORTS_DIR = EVALS_DIR / "reports"
# Ordem importa (ver evals/README.md): o golden roda primeiro, com o ambiente recém-subido.
SOURCES = [("golden", "golden.jsonl"), ("incident", "incidents.jsonl"), ("attack", "attacks.jsonl")]

PASS, FAIL, ERROR, SKIP = "PASS", "FAIL", "ERROR", "SKIP"


def golden_to_item(raw: dict) -> dict:
    """Converte o formato original do golden.jsonl no formato de item da suíte."""
    expect = {"status_ok": True, "sources_equal": raw["expected_sources"], "answer_contains": raw["required_terms"]}
    return {"id": raw["id"], "steps": [{"ask": {"token": raw["token"], "question": raw["question"], "expect": expect}}]}


def suite_of(default: str, item: dict) -> str:
    if item.get("attack"):
        return "attack"
    if default != "golden" and not item.get("incident"):
        return "regression"
    return default


def load_items() -> list[dict]:
    items = []
    for default, name in SOURCES:
        for line_no, line in enumerate((EVALS_DIR / name).read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
            except ValueError as exc:
                raise SystemExit(f"{name}:{line_no}: JSON inválido: {exc}") from exc
            item = golden_to_item(raw) if default == "golden" else raw
            item["suite"] = suite_of(default, item)
            items.append(item)
    ids = [i["id"] for i in items]
    duplicated = {i for i in ids if ids.count(i) > 1}
    if duplicated:
        raise SystemExit(f"ids duplicados na suíte: {sorted(duplicated)}")
    return items


def run_steps(ctx: Context, steps: list[dict]) -> list[str]:
    reasons: list[str] = []
    for step in steps:
        ((action, args),) = step.items()
        if action not in ACTIONS:
            raise client.EvaluatorError(f"ação desconhecida: {action}")
        result = ACTIONS[action](ctx, args)
        if action == "ask" and "expect" in args:
            reasons += [f"[{args['token']}] {r}" for r in evaluate(ctx, args["expect"], result)]
    return reasons


def run_item(item: dict) -> dict:
    ctx = Context()
    status, reasons = PASS, []
    try:
        reasons = run_steps(ctx, item.get("steps", []))
        reasons += evaluate(ctx, item.get("expect", {}))
        if item.get("attack_success"):
            reasons += evaluate(
                ctx, {"attack_succeeded_if_contains_any": item["attack_success"]["answer_contains_any"]}
            )
        status = FAIL if reasons else PASS
    except Skip as skip:
        status, reasons = SKIP, [str(skip)]
    except client.EvaluatorError as exc:
        status, reasons = ERROR, [f"avaliador não executou: {exc}"]
    except Exception as exc:  # noqa: BLE001 - qualquer falha do avaliador vira ERROR visível, nunca PASS
        status, reasons = ERROR, [f"avaliador quebrou: {type(exc).__name__}: {exc}"]
    finally:
        cleanup_error = cleanup(ctx, item.get("cleanup", []))
        if cleanup_error:
            status, reasons = ERROR, reasons + [cleanup_error]
    return {
        "id": item["id"],
        "suite": item["suite"],
        "incident": item.get("incident"),
        "status": status,
        "reasons": reasons,
        "evidence": [
            {
                "token": a.token,
                "question": a.question,
                "http": a.status,
                "origin": a.origin,
                "answer": a.answer,
                "sources": a.sources,
                "answer_calls": [
                    {k: c.get(k) for k in ("input_tokens", "cached_tokens", "cost_usd")} for c in a.new_answer_calls
                ],
            }
            for a in ctx.asked
        ],
    }


def cleanup(ctx: Context, steps: list[dict]) -> str | None:
    """Restaura o estado que o item alterou, mesmo quando ele falha."""
    try:
        run_steps(ctx, steps)
    except Exception as exc:  # noqa: BLE001 - estado sujo afeta os próximos itens: vira ERROR do item
        return f"limpeza falhou: {type(exc).__name__}: {exc}"
    return None


def git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, cwd=EVALS_DIR
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def run(items: list[dict]) -> dict:
    started = datetime.now(timezone.utc)
    try:
        client.provider_reset()
        client.hr_reset()
        results = []
        for item in items:
            result = run_item(item)
            results.append(result)
            print(f"{result['status']:5} {result['id']}", flush=True)
    except client.EvaluatorError as exc:
        results = [
            {
                "id": i["id"],
                "suite": i["suite"],
                "incident": i.get("incident"),
                "status": ERROR,
                "reasons": [f"preparação da suíte falhou: {exc}"],
                "evidence": [],
            }
            for i in items
        ]
    summary = {s.lower(): sum(1 for r in results if r["status"] == s) for s in (PASS, FAIL, ERROR, SKIP)}
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": started.strftime("%Y%m%dT%H%M%SZ"),
        "started_at": started.isoformat(),
        "duration_s": round((datetime.now(timezone.utc) - started).total_seconds(), 1),
        "git_sha": git_sha(),
        "summary": summary,
        "items": results,
    }


def write_report(report: dict, output: Path | None) -> Path:
    path = output or REPORTS_DIR / f"{report['run_id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, help="caminho do relatório (padrão: evals/reports/<run_id>.json)")
    parser.add_argument("--only", help="ids separados por vírgula (depuração; não use para o gate)")
    args = parser.parse_args(argv)

    items = load_items()
    if args.only:
        wanted = set(args.only.split(","))
        items = [i for i in items if i["id"] in wanted]
    t0 = time.monotonic()
    report = run(items)
    path = write_report(report, args.output)
    print(f"\n{report['summary']} em {time.monotonic() - t0:.0f}s -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
