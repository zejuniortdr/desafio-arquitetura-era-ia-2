# Atalhos do ambiente, da suíte de avaliação e dos testes. Cada alvo é um comando documentado no README.
.PHONY: up up-dev up-prod down eval test lint roteiro

up:  ## sobe o ambiente do zero (production)
	docker compose down -v
	cp .env.example .env
	docker compose up -d --build --wait

down:
	docker compose down -v

eval:  ## roda a suíte pela borda e grava evals/reports/<run_id>.json
	python3 -m evals.suite.runner

test:  ## testes unitários (sem compose)
	python3 -m pytest -q

lint:
	ruff check evals tests
	ruff format --check evals tests

roteiro:  ## replica o roteiro do avaliador (passos 1 a 7)
	scripts/roteiro-avaliador.sh
