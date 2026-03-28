# Execution plan: local podcast studio

## Goal

Build the full local podcast studio from the spec pack, now using a curated multi-source research stack while preserving fixture mode for verification.

## Sequence

1. Create project metadata, docs, scripts, and repo scaffold.
2. Implement settings, paths, logging, schemas, and persistence.
3. Implement provider abstractions and fixture/live adapters.
4. Implement research planning, retrieval, synthesis, and evidence verification.
5. Implement outline, script, dialogue polish, and duration control.
6. Implement TTS providers, caching, stitching, subtitles, and manifests.
7. Implement the orchestrator, CLI, API routes, and HTML UI.
8. Add fixtures, unit tests, integration tests, and Playwright e2e coverage.
9. Restore the live happy path: pinned `.[live]` install, bootstrap hard-fail checks, requests-based Wikimedia clients, yt-dlp Node/EJS configuration, and explicit readiness gating.
10. Run lint, tests, e2e, healthcheck, bootstrap, and live smoke verification; fix failures, including legacy-schema issues that break repeated live jobs on an existing local database.
11. Harden the content path: persist stage fallback diagnostics, build evidence-driven deterministic scripts that do not loop, tighten anti-repetition evaluators, and lock quality Qwen speech to two fixed CustomVoice speakers.
12. Add the live acceptance bar: contextual artifact filenames, compact structured script/dialogue model payloads, crash-safe subprocess verification, and a 3-topic live suite with one real UI run.
13. Harden the release bar in live use: thread-safe transcript timeouts for background/UI jobs, graceful skipping of age-gated YouTube candidates, observable per-turn TTS progress, a lighter UI preflight, and a five-minute honest minimum runtime floor so polished short episodes pass without filler.
14. Recast the podcast hosts and tone: switch quality Qwen voices to a female/male `vivian` + `ryan` pair, make humor and persona contrast explicit writing goals, and fail acceptance runs that are clean but bland.
15. Harden interactive live verification: treat interrupted or crashed UI-driven validation runs as explicit failures, clean up in-flight job rows immediately, and keep acceptance artifacts/reporting usable after Playwright or Python exits unexpectedly.
16. Rebuild the web surface: replace the plain dashboard and job pages with a liquid-glass studio UI, adapt the supplied reference screens to AutoCast's real source policy and artifact model, and keep the frontend server-rendered with truthful progress/state visuals.
17. Harden studio operations and storage hygiene: replace decorative navigation with real anchors, add dashboard/studio play and hard-delete actions, add delete-all cleanup, and drop final WAV retention after MP3 render while preserving per-turn segment caches for rerender reuse.
18. Relax the YouTube research lane: rank video candidates after transcript retrieval, target at least 10 YouTube sources per topic, and keep more transcript-backed videos visible in the raw source library with sane positive relevance scores.
19. Rebuild the content engine around arguments instead of humor: add an editorial framing stage, replace joke-oriented fallback templates, tighten reasoning/debate quality gates, and update acceptance/tests to require hooks, counterarguments, reversals, and durable payoffs.
20. Fix false `Final Mix` failures and align the live debate path: preserve the true failed stage instead of overwriting it during finalization, replace brittle phrase-based script evaluation with structure-aware debate checks, compact framing/script/dialogue prompts with real timeout enforcement, and add bounded overlap mixing for a small number of heated exchanges.
21. Replace fixed host voices with a selectable debate-persona library: add six curated voice actors with inline previews, store selected persona ids on each job, resolve them onto Qwen quality voices and Kokoro approximations, and surface the chosen pair throughout the UI, manifests, and acceptance checks.
22. Harden live MLX stability after the March 12 crash: serialize MLX text/TTS operations through a shared lock, reduce live generation to a single worker, shrink framing prompt payloads, and keep editorial framing deterministic by default so the 27B model budget is reserved for the actual writing stages.
23. Tighten tricky-topic quality: add deterministic topic-coherence analysis, reject off-topic Wikipedia/YouTube sources before verification, strengthen summarizer and claim-integrity heuristics, and fail closed when the source families do not cohere enough to support a real debate episode.
24. Add comparison-topic coverage handling: classify A-vs-B prompts as `comparison` topics, fetch direct Wikipedia anchors for both entities first, score research coherence by per-entity balance instead of one shared canonical page, and allow balanced comparison-heavy metadata support when transcript-backed YouTube coverage is throttled.
25. Publish a visual system-design and orchestration document as a standalone HTML artifact so the architecture is easy to explain without reading the code.
26. Unify research acceptance around the dossier coverage contract, add research-only live readiness and diagnostics, and validate the public-web research suite on stable, recent, and breaking topics.
27. Rework research for relevance-first debate density: over-collect topical material, split fact-grade claims from speaker-attributed viewpoints, soften opinion penalties in retrieval, and thread labeled viewpoints through dossier, UI, framing, script writing, and live acceptance diagnostics.
28. Relax the research gate into a relevance-first proceed-with-warning contract, require every topic plan to include supportive, critical, agreement, and disagreement objectives, and expose fast-pass retrieval timing so coverage review stops blaming the wrong stage.
29. Make grounding UI status read only from the canonical coverage report, version coverage artifacts so stale runs cannot replay old failures, and add an explicit topic-classification stage that feeds planning with domain and research-posture context.
30. Turn `evidence_verification` into a lightweight safety scrub, keep it focused on unsafe factual narration and unusable research only, and shift pro/con composition into `Episode Outline`.
31. Split actual narration safety from source-family richness so one-family-but-relevant corpora only warn, add a safety-specific coherence signal, and keep product debates like BMW EV vs petrol comparisons out of the overly defensive brand-only path.
32. Add an always-on `Topic Understanding` step-zero stage that uses lightweight web/news/Wikipedia/YouTube search snippets to normalize entities, infer debate shape, and enrich classification before planning starts.
33. Add runtime/build fingerprinting so stale server jobs cannot be mistaken for current runs, require `topic_understanding` artifacts/diagnostics for current contracts, and surface stale-build warnings truthfully in the job UI.
34. Reset product-debate understanding from first principles: synthesize canonical subject/target queries and Wikipedia anchors from normalized entities, never reuse the raw prompt as a query, gate social retrieval on named-topic coverage, and require named-topic relevance before credible sources can count as accepted evidence.
35. Replace the preset voice layer with an Omnivious-style local persona stack: train reusable personas from upload or YouTube, certify them before previews or casting, render `quality` on Chatterbox final and `fast` on Chatterbox preview, and keep AutoCast's existing script timing and rerender controls as the only pacing contract.

## Current implementation defaults

- SQLite + FTS5 without Alembic
- In-process runner for web and CLI
- Fixture mode via dependency injection, not a separate app
- Canonical script editing through structured JSON turns
- Qwen3.5 27B / 9B for text and Qwen3-TTS CustomVoice / Kokoro for speech
- Live quality mode must fail closed when Qwen3.5 27B or Qwen3-TTS is unavailable
- `/health` and the index page expose explicit live-readiness status before generation
- Stage diagnostics and smoke verification now fail repetitive scripts instead of masking them
- Clean live acceptance now requires model-generated `script_draft` and `dialogue_polish`
- Contextual artifact filenames use `<topic-slug>__<job_id>` across script, research, audio, logs, and diagnostics
- Heavy live verification runs through subprocess wrappers so Python/MLX crashes can be retried without leaving ambiguous results
- The accepted live bar is three clean quality-mode runs on distinct topics, with at least one launched through the UI and all accepted artifacts using contextual filenames plus two fixed Qwen voices
- Dashboard and studio operations now include direct playback and hard-delete management, and successful runs retain MP3 plus segment caches but not the stitched final WAV
- Research now aims for a deeper YouTube bench, and transcript-backed video sources are ranked/scored after transcript fetch so the UI no longer shows most usable videos as `0% relevance`
- The content path now persists an editorial argument map, writes debate-first scripts, and scores episodes on reasoning tension rather than humor density
- Voice selection now happens per job through a local persona manager: users train and certify reusable personas from upload or YouTube, preview them inline, and cast two certified personas into each episode while Chatterbox final/preview handle quality and fast rendering
- Live MLX work is now serialized inside the app process, and editorial framing stays deterministic by default to avoid GPU timeout crashes during long-running generations
- Research now persists a `research-quality` artifact and can stop early on tricky topics when accepted sources or verified claims are too incoherent to support a serious script
- Dual-entity comparison prompts now take a dedicated planning/retrieval/coherence path, with exact Wikipedia anchors for both sides and comparison-balance checks that are strict about one-sided coverage but no longer over-fail when transcripts are unavailable and balanced metadata support is still credible
- The research dossier coverage report is now the single acceptance contract for research quality, and the live research suite uses a research-only readiness gate plus persisted failure diagnostics instead of reinterpreting success with separate hard-coded thresholds
- Research now optimizes for relevance and surplus material rather than minimum grounding, while still keeping fact coverage as the pass/fail gate and treating viewpoints as a first-class, explicitly attributed editorial track
- Research acceptance now distinguishes blocking shortfalls from advisory shortfalls, so the pipeline can proceed with warnings when fact safety, coherence, and debate balance pass even if diversity-style ideals are still below target
- Topic analysis and research planning now always build the strongest case for, the strongest case against, shared agreement points, and real disagreement fault lines without fabricating false balance for settled topics
- The UI now treats the coverage report as the single source of truth for grounding state, and old artifacts without the current contract version are flagged as stale instead of being rendered as fresh failures
- The pipeline now runs a dedicated topic-classification step before planning so domain, freshness, and debate posture are explicit inputs instead of downstream guesses
- The pipeline now runs an always-on topic-understanding step before classification, using lightweight search enrichment as non-evidentiary framing input so later planning and retrieval stop guessing from the raw prompt alone
- `evidence_verification` now acts as a lightweight safety scrub instead of a debate-richness gate, while `Episode Outline` is responsible for assembling the strongest case for, strongest case against, baseline agreement, and live fault lines from the dossier
- Current runs now persist a runtime/build fingerprint across job metadata, manifest, coverage artifacts, and request-intake diagnostics so stale live-server jobs can be identified immediately
- Topic understanding, planner fallback, Wikipedia retrieval, and acceptance now all share the same normalized subject/target frame, so raw prompts are no longer reused as canonical queries or anchors and off-topic “credible” sources only survive through explicit narrow background exceptions
- The permanent default local AutoCast port is now `47173` instead of `8000`, while `APP_PORT` remains the explicit override for custom local setups
