# Architecture

The current AutoCast architecture is the combination of a thin interface layer, a typed orchestration pipeline, a persona-aware speech subsystem, and a storage model that keeps artifacts visible.

For the release-level view, use:

- [System Design](system-design.md)
- [Technical Requirements Document](technical-requirements-document.md)

## Core Idea

AutoCast is a single local production line with typed stage outputs and preserved artifacts.

1. request intake
2. topic analysis and research planning
3. curated retrieval across allowed source families
4. evidence verification and coverage review
5. outline generation
6. script drafting
7. dialogue polish and duration control
8. persona-aware TTS rendering
9. artifact finalization

It is not a generic agent sandbox, not a broad crawler framework, and not a DAW replacement.

## Main Layers

### Interface layer

FastAPI routes and a Typer CLI expose the same runtime contract.

### Runtime layer

`app/core/runtime.py` assembles repositories, research services, script services, TTS services, persona management, and readiness checks in one place.

### Research layer

The research subsystem plans queries, retrieves material from the curated source stack, classifies and summarizes material, and produces a dossier plus coverage report that determines whether the pipeline can proceed safely.

### Script layer

The script subsystem frames the episode, writes structured turns, estimates duration, and supports rerender-safe edits.

### Speech layer

The speech subsystem manages persona ingest, certification, previewing, turn rendering, stitching, subtitles, and audio artifact output.

### Storage layer

SQLite stores operational metadata. The filesystem stores heavy artifacts such as research payloads, script outputs, audio files, diagnostics, and manifests.

## Current Runtime Strategy

The public release is MLX-first and Apple Silicon-first.

### Quality mode

- text: `mlx-community/Qwen3.5-27B-4bit`
- speech: `mlx-community/chatterbox-fp16`

### Fast mode

- text: `mlx-community/Qwen3.5-9B-4bit`
- speech: `mlx-community/chatterbox-turbo-fp16`

The runtime is designed to avoid treating all large model families as permanently resident. The intended operating model is sequential use, not maximum memory pressure all at once.

## Research Scope

The current product uses a curated multi-source stack:

- Wikipedia
- YouTube
- reputable web and news coverage
- official or primary sources
- expert analysis
- social corroboration when needed

That broader source universe is still bounded. The product does not rely on uncontrolled broad crawling.

## Persona Contract

The speech surface is built around certified local personas.

- Personas can come from uploaded audio or YouTube-linked audio.
- Certification is required before the persona is treated as generation-ready.
- Episode generation requires two distinct certified personas.
- Preview resolution is part of readiness, not an afterthought.

## Failure Behavior

AutoCast is built to fail honestly.

- under-supported topics should stop with preserved evidence artifacts
- warnings should remain visible
- failing stages should be diagnosable from the saved outputs
- degraded readiness should be explicit instead of hidden by silent fallback
