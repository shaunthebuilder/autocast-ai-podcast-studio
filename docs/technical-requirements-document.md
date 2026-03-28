# Technical Requirements Document

## Overview

AutoCast is a Python-first local application that orchestrates research, writing, persona management, and speech rendering into one inspectable pipeline. The implementation is intentionally explicit: typed models, visible stage outputs, SQLite-backed metadata, filesystem artifacts, and a small set of well-bounded runtimes instead of a sprawling service mesh.

This document describes the current build as it exists for the GitHub launch.

## Technical Goals

- Keep the happy path local-first and MLX-first.
- Make every major step observable and debuggable.
- Separate fast automated verification from expensive live verification.
- Preserve enough structure that rerenders and diagnostics are reliable.
- Keep the web app and CLI on the same runtime contract.

## Runtime Entry Points

### Web app

`app/main.py` builds a FastAPI application that mounts:

- health routes
- job routes
- persona routes
- artifact routes
- static assets and server-rendered templates

The web layer is intentionally thin. It delegates almost all real work to the runtime object assembled in `app/core/runtime.py`.

### CLI

The Typer CLI exposes the same system through commands such as:

- `serve`
- `generate`
- `rerender`
- `healthcheck`
- `preload-models`
- `verify-live-run`
- `verify-live-suite`
- `verify-live-research-suite`

This matters because the CLI is not a second implementation. It is another window into the same runtime and pipeline.

## Core Runtime Assembly

`app/core/runtime.py` is the dependency composition root.

It is responsible for:

- loading settings
- preparing the SQLite engine and repositories
- constructing the persona manager and persona library
- constructing text, research, orchestration, and speech services
- wiring the readiness service
- exposing synchronous and asynchronous job execution helpers

The design choice here is deliberate. There is one concrete place where the app comes together, which makes release debugging much easier than a framework-heavy inversion tree.

## Configuration Contract

`app/core/settings.py` uses Pydantic Settings to read `.env` values and default values for:

- model ids
- ports
- research limits
- persona thresholds
- artifact locations
- verification budgets
- fixture toggles

The launch-ready defaults make the public support statement explicit:

- default port `47173`
- Apple Silicon MLX text models
- Chatterbox final and preview speech models
- persona readiness threshold of two certified personas

## Research Architecture

### Source policy

The current build uses a curated multi-source research stack rather than the original YouTube-and-Wikipedia-only prototype scope. The main source families are:

- Wikipedia
- YouTube
- reputable web and news coverage
- official or primary sources
- expert analysis
- social corroboration when needed

The reason for this shift is product quality. A broader but still curated source universe gives the research stages enough tension, recency, and contradiction to build a credible short-form episode.

### Retrieval and extraction

Research services live under `app/services/research/` and `app/services/sources/`.

The retrieval path combines:

- Wikipedia Action and MediaWiki REST clients
- YouTube discovery and transcript acquisition
- SearXNG and GDELT search clients where configured
- article fetching and text extraction
- rendered-page fallback via Playwright when needed
- source classification, summarization, and dossier assembly

### Acceptance contract

The research path is not judged by raw source count alone. It is judged by a coverage and evidence contract that decides whether the system can proceed honestly, proceed with warnings, or stop with an insufficient-source result.

That choice is central to the product philosophy: the system should fail narrow and truthful rather than invent confidence.

## Orchestration Design

The core generation path is a typed state machine implemented under `app/services/orchestrator/`.

Conceptually, the pipeline moves through:

1. request intake
2. topic analysis and planning
3. research retrieval
4. evidence verification
5. outline generation
6. script drafting
7. dialogue polish
8. TTS rendering
9. artifact finalization

Each stage can persist artifacts, diagnostics, warnings, and structured outputs. This is why the product can support rerenders, postmortems, and live verification with concrete evidence rather than hand-wavy logging.

## Script Pipeline

The script subsystem lives under `app/services/script/`.

It is split into smaller responsibilities:

- framing and editorial positioning
- outline generation
- script writing
- dialogue editing
- duration estimation

The important implementation detail is that structured turns are the canonical script contract. Markdown is a derived human-readable output, not the source of truth. That decision keeps speaker assignment, pauses, estimated duration, and rerender reuse stable.

## Persona and TTS Architecture

### Persona lifecycle

Persona management is a first-class subsystem.

The persona flow supports:

- creation from uploaded audio
- creation from a YouTube link
- retraining
- recertification
- preview generation
- deletion and metadata lookup

Certification exists to make the voice surface accountable. The system is not supposed to treat any arbitrary clip as instantly safe or ready.

### Persona data model

`app/schemas/voice.py` defines typed persona records with fields such as:

- source type
- training status and progress
- certification status
- reference and anchor paths
- embedding path
- certification report
- profile version

That model is persisted through the persona repository and surfaced to both the UI and runtime logic.

### Rendering lanes

The current default speech lanes are:

- `quality`: Chatterbox final via MLX-Audio
- `fast`: Chatterbox preview via MLX-Audio

The runtime keeps persona identity at the app layer and passes persona-specific prompts or ids into the rendering providers. This is a crucial design choice. It prevents the product contract from being tied directly to a provider’s preset voice list.

### Stitching and subtitles

After per-turn generation, the audio subsystem:

- caches turn renders
- stitches segments
- manages pauses and overlaps
- writes final audio outputs
- generates subtitle assets

`ffmpeg` remains the deterministic boundary for audio assembly and inspection.

## Storage Design

AutoCast splits storage between SQLite and the filesystem.

### SQLite responsibilities

- job metadata
- persona records
- searchable lightweight metadata
- state needed for UI status and rerender coordination

### Filesystem responsibilities

- request artifacts
- research source dumps
- cleaned source text
- coverage and evidence artifacts
- script JSON and Markdown
- per-turn audio
- stitched audio
- subtitles
- logs and manifests

This split keeps structured metadata queryable without forcing large media or research payloads into the database.

## Readiness and Verification

### Readiness service

`app/services/readiness.py` exposes a concrete readiness report that checks:

- database access
- required binaries
- required Python modules
- live source reachability
- text model loadability
- speech model loadability
- persona library readiness
- preview resolution

Strict live readiness includes the persona contract. A machine with every binary installed but zero certified personas is not yet ready to generate a real episode.

### Verification lanes

The repository intentionally keeps multiple verification lanes:

- fixture-mode unit and integration tests
- fixture-mode e2e tests
- live smoke generation
- live multi-run verification suites
- live research-only verification

This separation is important because release confidence and day-to-day developer confidence are related but not identical. The repo needs both.

## Why These Design Choices Were Made

### Python-first

The project favors one language and one primary runtime to reduce coordination cost and keep the implementation approachable.

### FastAPI plus server-rendered UI

This is enough interface for the product without introducing a frontend build pipeline that would complicate a local-first repo.

### Typed Pydantic models

The pipeline moves structured information between many stages. Typed models make drift easier to catch and diagnostics easier to inspect.

### SQLite plus artifacts

Local-first systems benefit from simple, portable storage. SQLite and filesystem artifacts are a good fit for a single-machine workflow.

### Explicit persona certification

Voice identity is high-risk. Certification gives the repo a concrete gate instead of a vibes-based assumption that any input clip is good enough.

### Curated multi-source research

The project needs more editorial richness than a two-source universe can provide, but it still needs guardrails. A curated stack is the compromise.

## Release Constraints

The GitHub launch is honest about the following constraints:

- supported platform is macOS on Apple Silicon
- the live stack is centered on Python 3.13
- first-run installation may finish before persona readiness is complete
- the repo is not a mass-scale content system or a consumer product installer

## Acceptance Bar

The release is technically ready when:

- the installer can provision a supported machine cleanly
- the docs match the real implementation
- markdown QA passes
- lint, tests, and e2e verification pass
- git history is clean
- GitHub metadata matches the repo’s actual scope and positioning
