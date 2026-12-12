.PHONY: up down dev test eval

up:
	docker compose up --build

down:
	docker compose down

dev:
	python scripts/start.py

test:
	pytest knowledge-brain/tests -v
	pytest meeting-to-scope/tests -v
	pytest tests/evals/test_eval_framework.py tests/integration -v
	npm --prefix inbox-agent test
	npm --prefix frontend test

eval:
	python tests/evals/runner.py
