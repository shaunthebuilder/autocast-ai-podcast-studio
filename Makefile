.PHONY: bootstrap lint test e2e run smoke

bootstrap:
	./scripts/bootstrap_mac.sh

lint:
	ruff check .
	ruff format --check .

test:
	pytest -q

e2e:
	pytest tests/e2e -q

run:
	./scripts/run_dev.sh

smoke:
	./scripts/smoke_generate.sh "How container shipping changed global trade"
