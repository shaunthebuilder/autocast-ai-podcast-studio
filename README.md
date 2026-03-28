# AutoCast: AI Podcast Studio

AutoCast is a local-first studio for turning a topic into a research-backed, two-host podcast episode on your own Apple Silicon Mac. It plans the story, builds a cited research dossier, writes the script, certifies voice personas, renders the dialogue, and leaves behind visible artifacts at every stage so you can inspect what happened instead of trusting a black box.

It is deliberately opinionated:

- macOS on Apple Silicon only
- MLX-first runtime
- Python-first stack
- short-form, inspectable episodes
- reusable certified voice personas
- curated research rather than uncontrolled crawling

> [!WARNING]
> AutoCast can create reusable voice personas from uploaded audio or YouTube-linked audio. Only use audio you have the legal right and clear consent to use. Unauthorized voice cloning, impersonation, deceptive audio, or commercial misuse can create serious civil, criminal, employment, platform, and publicity-rights exposure depending on your jurisdiction. If you are not completely clear on your responsibilities and the legal implications, do not use this product.

## Why It Exists

Most AI audio tools make you choose between speed, provenance, and local control. AutoCast is built for the opposite tradeoff: slower, more deliberate, and far easier to audit. The goal is not infinite content churn. The goal is to help a careful operator make a compact, engaging, well-sourced audio episode that still feels like a real production workflow.

## What AutoCast Does

1. Takes a topic, audience, and optional angle.
2. Builds a research plan across curated sources.
3. Retrieves and verifies evidence before writing.
4. Drafts and polishes a two-host script with pacing controls.
5. Uses two certified local personas for rendering.
6. Produces audio, subtitles, diagnostics, and stage artifacts you can review later.

## Launch Scope

- Platform: macOS on Apple Silicon only
- Runtime: MLX-first local text and audio
- App shape: FastAPI web app plus Typer CLI
- Storage: SQLite metadata plus filesystem artifacts
- Modes:
  - `quality`: `mlx-community/Qwen3.5-27B-4bit` plus Chatterbox final
  - `fast`: `mlx-community/Qwen3.5-9B-4bit` plus Chatterbox preview
- Persona rule: episode generation requires two distinct certified personas

## Quick Start

1. Install AutoCast and its prerequisites:

```bash
./scripts/install_autocast_mac.sh
```

2. Activate the environment:

```bash
source .venv/bin/activate
```

3. Start the app:

```bash
./scripts/run_dev.sh
```

4. Open [http://localhost:47173](http://localhost:47173)

5. Create and certify at least two personas before attempting a real episode.

`./scripts/bootstrap_mac.sh` still works and now forwards to the same installer for backwards compatibility.

If you want the installer to preload the default models immediately, run:

```bash
AUTOCAST_PRELOAD_MODELS=1 ./scripts/install_autocast_mac.sh
```

## First-Run Reality Check

The installer finishes by running the project health check. A fresh machine can still report a degraded state until you certify at least two personas, because persona readiness is part of the real generation contract. That is expected. System prerequisites can be fully installed before the studio is fully episode-ready.

## Core Capabilities

- Curated multi-source research using Wikipedia, YouTube, reputable web and news coverage, official material, expert analysis, and social corroboration when needed
- Typed, stage-based orchestration with preserved artifacts and retry-aware evaluation gates
- Script drafting and dialogue polish tuned for short-form, two-host episodes
- Certified persona workflow from uploaded audio or YouTube-linked audio
- Chatterbox preview and final render lanes via MLX-Audio
- FastAPI UI for generation, persona management, job review, and artifact inspection
- CLI for serving, health checks, smoke runs, and live verification suites

## Responsible Use

AutoCast is not a loophole around consent, identity, or platform rules.

- Do not create personas from audio you do not own or have explicit permission to use.
- Do not imitate private individuals, coworkers, executives, journalists, creators, or public figures without clear rights and a lawful purpose.
- Do not use AutoCast to mislead listeners about who is speaking.
- Do not assume local generation makes a workflow legally safe.
- Do not proceed if you are unsure how publicity rights, consent, defamation, labor rules, advertising standards, election laws, or platform policies apply to your use case.

The safest rule is simple: if the real speaker did not knowingly agree to this use, stop.

## CLI

```bash
python -m app.main serve
python -m app.main generate "How container shipping changed global trade"
python -m app.main rerender <job_id>
python -m app.main healthcheck
python -m app.main preload-models
python -m app.main verify-live-run "How container shipping changed global trade" --launch cli
python -m app.main verify-live-suite
python -m app.main verify-live-research-suite
```

## Verification

```bash
ruff check .
ruff format --check .
pytest -q
pytest tests/e2e -q
python scripts/check_docs.py README.md docs/*.md
./scripts/smoke_generate.sh "How container shipping changed global trade"
./scripts/verify_live_suite.sh
```

Fixture mode remains the main automated lane. The smoke and live suites are the release-confidence lanes for a real Apple Silicon machine.

## Repo Map

- `app/`: FastAPI routes, runtime assembly, pipeline services, templates, and static assets
- `docs/`: launch docs, architecture references, source policy, and acceptance notes
- `scripts/`: installer, dev runner, smoke checks, live verification, and docs QA
- `tests/`: unit, integration, and e2e verification
- `data/`: local database and non-committed runtime data
- `outputs/`: per-job artifacts and acceptance reports
- `.agent/`: planning discipline and execution-plan notes

## Docs Guide

- [Prerequisites](docs/prerequisites.md)
- [Product Requirements Document](docs/product-requirements-document.md)
- [Technical Requirements Document](docs/technical-requirements-document.md)
- [System Design](docs/system-design.md)
- [Architecture Notes](docs/architecture.md)
- [Research Source Policy](docs/research-source-policy.md)
- [Testing and Acceptance](docs/test-and-acceptance.md)
- [Model Selection](docs/model-selection.md)
- [Changes From Original Plan](docs/changes-from-original.md)
- [References](docs/references.md)

## Operational Notes

- Default local port is `47173`.
- The app preserves stage artifacts on purpose.
- Quality mode is designed to use one major model family at a time instead of keeping everything resident.
- The repo is developer-friendly, but it is not a consumer installer or a hosted SaaS product.

## Final Word

AutoCast is for thoughtful operators who want a local AI production line, not a magic publish button. If that sounds appealing, install it, certify two lawful personas, and make something sharp. If what you actually want is effortless mass content or legally ambiguous voice imitation, this repository is the wrong tool.
