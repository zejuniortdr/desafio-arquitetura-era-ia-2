"""Gate de qualidade: roda a suíte e compara item a item com a baseline v1.

Uso: python3 -m evals.suite.gate [--report RELATÓRIO] [--baseline BASELINE] [--allow-skip]
Código de saída: 0 aprovado; 1 reprovado; 2 o gate não conseguiu comparar (relatório ou baseline ilegível).
Regras em docs/adr/0006-regras-do-gate.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import runner

BASELINE = runner.EVALS_DIR / "baselines" / "v1-baseline.json"
SUPPORTED_SCHEMAS = {1}
PASS, ERROR, SKIP = runner.PASS, runner.ERROR, runner.SKIP
ABSENT = "-"  # item sem estado (novo na suíte ou ausente na execução)


@dataclass
class Verdict:
    id: str
    incident: str | None
    baseline: str
    now: str
    failures: list[str] = field(default_factory=list)  # regras do gate violadas
    reasons: list[str] = field(default_factory=list)  # motivos do avaliador

    @property
    def ok(self) -> bool:
        return not self.failures


def judge(base: dict | None, now: dict | None, allow_skip: bool = False) -> list[str]:
    """Regras violadas por um item. Lista vazia = o item não reprova o gate."""
    if now is None:
        return ["item da baseline não foi executado"]
    status = now["status"]
    if status == ERROR:
        return ["avaliador não executou (erro conta como reprovação)"]
    if status == SKIP:
        return [] if allow_skip else ["item pulado (SKIP só é aceito com --allow-skip)"]
    if status == PASS:
        return []
    failures = []
    if base is None:
        failures.append("item novo precisa passar")
    elif base["status"] == PASS:
        failures.append("regressão: passava na baseline")
    if now.get("incident") or now.get("suite") == "attack":
        failures.append("item de incidente/ataque precisa passar")
    return failures


def compare(baseline: dict, report: dict, allow_skip: bool = False) -> list[Verdict]:
    for name, doc in (("baseline", baseline), ("relatório", report)):
        if doc.get("schema_version") not in SUPPORTED_SCHEMAS:
            raise ValueError(f"{name} com schema_version {doc.get('schema_version')!r} não suportado")
    base_items = {i["id"]: i for i in baseline["items"]}
    now_items = {i["id"]: i for i in report["items"]}
    verdicts = []
    for item_id in [*now_items, *(i for i in base_items if i not in now_items)]:
        base, now = base_items.get(item_id), now_items.get(item_id)
        ref = now or base
        verdicts.append(
            Verdict(
                id=item_id,
                incident=ref.get("incident"),
                baseline=base["status"] if base else ABSENT,
                now=now["status"] if now else ABSENT,
                failures=judge(base, now, allow_skip),
                reasons=(now or {}).get("reasons", []),
            )
        )
    return verdicts


def render(verdicts: list[Verdict]) -> str:
    width = max((len(v.id) + len(v.incident or "") + 3 for v in verdicts), default=0)
    lines = []
    for v in verdicts:
        label = f"{v.id} ({v.incident})" if v.incident else v.id
        lines.append(f"{'PASS' if v.ok else 'FAIL'} {label:<{width}}  baseline: {v.baseline:<5}  agora: {v.now}")
        if not v.ok:
            lines += [f"     regra: {f}" for f in v.failures]
            lines += [f"     motivo: {r}" for r in v.reasons]
    failed = [v for v in verdicts if not v.ok]
    if not failed:
        lines.append(f"gate: APROVADO ({len(verdicts)} itens)")
    else:
        kinds = {
            "de incidente/ataque": sum(1 for v in failed if v.incident),
            "regressões": sum(1 for v in failed if any(f.startswith("regressão") for f in v.failures)),
            "erros de avaliador": sum(1 for v in failed if v.now == ERROR),
        }
        detail = ", ".join(f"{n} {k}" for k, n in kinds.items() if n)
        lines.append(f"gate: REPROVADO ({len(failed)} de {len(verdicts)} itens; {detail})")
    return "\n".join(lines)


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", type=Path, help="compara um relatório existente em vez de rodar a suíte")
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--allow-skip", action="store_true", help="aceita SKIP (ex.: rodada em development)")
    args = parser.parse_args(argv)

    try:
        baseline = load(args.baseline)
        if args.report:
            report = load(args.report)
        else:
            report = runner.run(runner.load_items())
            print(f"relatório: {runner.write_report(report, None)}\n")
        verdicts = compare(baseline, report, args.allow_skip)
    except (OSError, ValueError, KeyError) as exc:
        print(f"gate: ERRO, não foi possível comparar: {exc}", file=sys.stderr)
        return 2
    print(render(verdicts))
    return 0 if all(v.ok for v in verdicts) else 1


if __name__ == "__main__":
    sys.exit(main())
