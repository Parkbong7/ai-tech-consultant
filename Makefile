.PHONY: up down dev test eval

up:
	docker compose up --build

down:
	docker compose down

dev:
	./scripts/dev.sh

test:
	pytest knowledge-brain/tests tests/integration

eval:
	python tests/evals/runner.py
