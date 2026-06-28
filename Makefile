.PHONY: install playground run test lint

install:
	uv sync --link-mode=copy

playground:
	uv run adk web app --host 127.0.0.1 --port 18081 --reload_agents

run:
	uv run uvicorn app.agent_runtime_app:agent_runtime --host 0.0.0.0 --port 8080

test:
	uv run pytest tests/unit -v

lint:
	uv run ruff check app/
