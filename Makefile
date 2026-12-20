.PHONY: install test lint gold eval serve docker up up-gpu

install:
	pip install -e ".[dev]"

test:
	pytest -q

lint:
	ruff check . && ruff format --check .

gold:
	python scripts/build_gold_rules.py

eval:
	schemesetu evaluate --out reports

eval-llm:
	schemesetu evaluate --out reports --llm

serve:
	schemesetu serve --port 8000

docker:
	docker build -t schemesetu .

up:
	docker compose up --build

up-gpu:
	docker compose --profile gpu up --build
