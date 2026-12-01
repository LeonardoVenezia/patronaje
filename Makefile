UV ?= $(HOME)/.local/bin/uv
PY := $(UV) run python
ENV_FILE := $(if $(wildcard .env),--env-file .env,)
export PATH := $(HOME)/.local/bin:$(PATH)

.PHONY: eval-agente eval-fotos patron setup web-install test lint typecheck eval demo dev api web e2e pdf examples clean

setup:
	$(UV) sync --all-groups
	cd web && npm ci

web-install:
	cd web && npm ci

test:
	$(UV) run pytest

lint:
	$(UV) run ruff check engine ai vision api render tests evals scripts
	$(UV) run mypy

typecheck: lint

eval:
	$(PY) -m evals.run_eval

# Fotos reales en evals/photos (ver su README). Usa la IA real del .env.
# Conversaciones guionadas del agente. IA real si el .env la tiene; FAKE_AI=1 = interprete basico.
eval-agente:
	$(UV) run $(ENV_FILE) python -m evals.agente.run

eval-fotos:
	$(UV) run $(ENV_FILE) python -m evals.run_photos

demo:
	$(PY) -m scripts.demo

examples:
	$(PY) -m scripts.generate_examples

dev:
	@echo "Levanta API (8000) y web (3000) en paralelo. Ctrl+C corta ambos."
	@trap 'kill 0' INT TERM; \
	$(PY) -m uvicorn api.main:app --reload --port 8000 $(ENV_FILE) & \
	cd web && npm run dev & \
	wait

api:
	$(PY) -m uvicorn api.main:app --reload --port 8000 $(ENV_FILE)

web:
	cd web && npm run dev

e2e:
	cd web && npx playwright test

clean:
	rm -rf .pytest_cache .ruff_cache .mypy_cache data .ai-cache
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +

# Uso: make patron ARCHIVO=examples/sueter-raglan.yaml TALLE=M
patron:
	$(PY) -m scripts.generar_patron $(ARCHIVO) $(if $(TALLE),--talle $(TALLE),) $(if $(SALIDA),--salida $(SALIDA),)
