# Testing and acceptance

## Philosophy

This repo must verify itself in a way that is realistic for Codex and useful for a human maintainer.

That means:
- fast fixture tests for day-to-day confidence
- one clear live smoke path for real hardware confidence
- one stricter 3-run live suite for release confidence

## Test lanes

### Lane A: fixture mode
This is the main automated lane.

Use fixtures and mocks for:
- Wikipedia search and page fetch
- YouTube search and metadata
- transcript fetch
- text generation
- TTS generation

Goal:
- make the full pipeline testable without giant model downloads or network dependence

### Lane B: live smoke path
This is a manual or opt-in verification lane.

Goal:
- validate that the real local stack can generate a real episode on Apple Silicon

### Lane C: live acceptance suite
This is the release bar for the happy path.

Goal:
- complete 3 distinct quality-mode live runs
- require one real UI-launched run
- reject runs where `script_draft` or `dialogue_polish` fell back
- reject generic filenames, >10 minute audio, repeated scripts, or voice drift beyond two voices

## Required coverage

### Unit tests
Must cover:
- settings loading
- duration estimation
- YouTube ranking
- topic feasibility checks
- evidence map logic
- cache key generation
- script serialization
- artifact manifest generation

### Integration tests
Must cover:
- request to verified research
- verified research to outline
- outline to script
- script to rerender delta behavior
- fail-soft behavior
- insufficient-source behavior

### E2E tests
Must cover:
- opening the app
- submitting a fixture job
- seeing stage progress
- opening research and script tabs
- confirming audio element presence

## Required commands

At minimum, the finished repo should support:

```bash
ruff check .
ruff format --check .
pytest -q
pytest tests/e2e -q
python -m app.main healthcheck
```

## Live smoke command

The repo must include:

```bash
./scripts/smoke_generate.sh "How container shipping changed global trade"
./scripts/verify_live_suite.sh
```

That script should:
- run a real generation
- verify final artifacts
- print final artifact paths

The live suite should additionally:
- run all fast checks before the long runs
- isolate each live run in a subprocess
- retry once on crash or hard timeout
- write `outputs/acceptance/live_suite_report.json`

The live research suite should additionally:
- run `verify-live-research-suite` against three topics: stable, recent, and breaking-style
- isolate each research run in a subprocess
- retry once on crash or hard timeout
- write `outputs/acceptance/live_research_suite_report.json`
- persist a per-run acceptance report plus dossier, coverage report, evidence graph, source clusters, and fetch log

## Acceptance checklist

The implementation is not done unless all of the following are true:

- bootstrap script exists and is documented
- the app runs locally
- fixture tests pass
- e2e tests pass in fixture mode
- a live smoke path exists
- a 3-topic live acceptance suite exists
- a 3-topic live research suite exists
- research uses the curated multi-source policy from `docs/research-source-policy.md`
- the dossier coverage report is the single research acceptance contract
- the final episode stays under 10 minutes
- contextual artifact filenames prevent overwrites across runs
- exactly two voices are used in the final audio metadata
- sources and warnings are visible in the UI
- rerender reuses unchanged turn audio
- failures keep artifacts for debugging
