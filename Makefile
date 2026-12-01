# Atalhos do ambiente, da suíte de avaliação e dos testes. Cada alvo é um comando documentado no README.
.PHONY: up down eval gate test lint roteiro

up:  ## sobe o ambiente do zero (production)
	docker compose down -v
	cp .env.example .env
	docker compose up -d --build --wait

down:
	docker compose down -v

eval:  ## roda a suíte pela borda e grava evals/reports/<run_id>.json
	python3 -m evals.suite.runner

gate:  ## roda a suíte e compara item a item com evals/baselines/v1-baseline.json (exit != 0 reprova)
	python3 -m evals.suite.gate

test:  ## testes unitários (sem compose)
	python3 -m pytest -q

lint:
	ruff check evals tests app/assistant
	ruff format --check evals tests

roteiro:  ## replica o roteiro do avaliador (passos 1 a 7)
	scripts/roteiro-avaliador.sh
