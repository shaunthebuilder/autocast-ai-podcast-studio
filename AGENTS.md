# Repo guidance

## Build and test
- Bootstrap: `./scripts/bootstrap_mac.sh`
- Run app: `./scripts/run_dev.sh`
- Lint: `ruff check . && ruff format --check .`
- Tests: `pytest -q`
- E2E: `pytest tests/e2e -q`
- Live smoke: `./scripts/smoke_generate.sh "How container shipping changed global trade"`
- Live suite: `./scripts/verify_live_suite.sh`

## Planning
- For any non-trivial feature or refactor, use `.agent/PLANS.md` and keep the execution plan current.
- Keep `docs/decisions.md` updated when implementation details differ from the spec.

## Conventions
- Keep the repo Python-first.
- Prefer typed Pydantic models for stage I/O.
- Keep the core pipeline deterministic, inspectable, and local-first.
- Research may use a curated stack of Wikipedia, YouTube, reputable web/news sources, official documents, and social corroboration.
- Default runtime is **MLX-first on Apple Silicon**.
- Load only one large model family at a time unless the current step proves a second one is needed.
- Do not add paid APIs, cloud-only services, or broad web crawling without updating the spec and docs.
- Do not introduce paid APIs or broad uncontrolled crawling without updating the spec and docs.
- For heavy live verification, prefer the subprocess-based suite/commands over ad hoc direct runs because Python/MLX can abort under load.
