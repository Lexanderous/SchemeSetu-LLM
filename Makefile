.PHONY: install web test test-web lint gold benchmark models demo openapi serve docker up up-gpu

install:
	pip install -e ".[dev]"
	cd web && npm ci

web:
	cd web && npm run build

test:
	pytest -q

test-web:
	cd web && npx tsc --noEmit && npx vitest run

lint:
	ruff check . && ruff format --check .

gold:
	python scripts/build_gold_rules.py && python scripts/build_catalog.py

benchmark:
	schemesetu benchmark

models:
	pip install -e ".[models]" && schemesetu models pull

demo: web
	python scripts/build_static_demo.py --out dist/static-demo
	python -m http.server 8200 --directory dist/static-demo

openapi:
	schemesetu openapi

serve:
	schemesetu serve --port 8000

docker:
	docker build -t schemesetu .

up:
	docker compose up --build

up-gpu:
	docker compose --profile gpu up --build
