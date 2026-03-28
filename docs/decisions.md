# Key decisions

## 0. Replace the YouTube-and-Wikipedia-only research lane with a curated multi-source stack
**Decision:** Research now uses a curated stack of Wikipedia, YouTube, reputable web/news reporting, official documents, expert analysis, and social corroboration rather than the original YouTube-and-Wikipedia-only v1 scope.

**Why:**
- the user explicitly wanted richer, more current, more comprehensive research
- the old source universe was too thin for recent or breaking topics
- later writing stages need contradiction, tension, and breadth, not just minimal grounding

**Tradeoff:**
- the product contract is broader and more operationally complex
- social inputs now require strict corroboration rules so the system does not overclaim on weak signals

## 0.1. Make the dossier coverage report the single research acceptance contract
**Decision:** `ResearchCoverageReport` is now the canonical pass/fail contract for research quality, and the pipeline, verifier, dossier builder, and live research suite all read the same thresholds and `coverage_passed` result.

**Why:**
- the old split logic allowed pipeline success while the dossier still reported thin coverage
- live research validation needs one honest answer about whether the research is good enough
- central thresholds make stable, freshness-sensitive, and comparison topics easier to reason about and test

**Tradeoff:**
- some topics now fail one stage later, at evidence verification instead of raw retrieval
- the acceptance contract is stricter about producing enough accepted claims, contradictions, and non-social support before the episode can proceed

## 0.2. Give live research validation its own readiness gate
**Decision:** Live research verification now uses a research-only readiness gate and subprocess isolation instead of borrowing the full quality-generation readiness path.

**Why:**
- research-only validation should not fail just because TTS or audio-render requirements are unavailable
- subprocess retries are still needed because public-web validation can hit crashes or endpoint instability
- diagnostics are clearer when research failures are separated from full episode-generation failures

**Tradeoff:**
- readiness is now intentionally mode-specific
- live research reports carry more explicit failure diagnostics and threshold snapshots than before

## 0.3. Make research relevance-first and split facts from viewpoints
**Decision:** Research now optimizes for topic relevance and content density first, while explicitly separating evidence-grade factual claims from speaker-attributed opinions, interpretations, and frames.

**Why:**
- the user wants packed podcasts with more useful material than the minimum grounding bar
- strong episodes need both facts and clearly attributed viewpoints to create real tension
- the old contract treated opinion mostly as weak support instead of a distinct editorial asset

**Tradeoff:**
- retrieval now keeps more analysis and commentary in the accepted source set, which raises curation complexity
- downstream stages must distinguish what is safe to narrate as fact from what must stay attributed as a speaker's opinion
- coverage reporting is richer because it now carries fact and viewpoint tracks instead of one flattened claim pool

## 0.4. Change the research gate from hard-threshold purity to proceed-with-warning safety
**Decision:** `ResearchCoverageReport` now distinguishes `blocking_shortfalls` from `advisory_shortfalls`, and `coverage_passed` means "safe to proceed" rather than "all ideal thresholds were met."

**Why:**
- the user wanted relevance and richness to matter more than perfect grounding symmetry
- source-family and domain diversity are useful quality goals, but they should not block a clearly relevant, fact-safe episode
- the retrieval stage was doing extra work to satisfy advisory-only targets, which made coverage review look slower and harsher than it needed to be

**Tradeoff:**
- more runs now succeed with warnings instead of failing closed
- the UI and artifacts must clearly explain what is advisory versus what is actually unsafe
- live validation has to preserve honest diagnostics so warnings do not become silent regressions

## 0.5. Make two-sided debate planning mandatory at the topic-analysis stage
**Decision:** Every `ResearchPlan` must now explicitly define the strongest case in favor, the strongest case against, agreement points, and disagreement fault lines before retrieval starts.

**Why:**
- the user wants every episode to have enough divergent material for a meaningful debate
- forcing debate planning earlier produces better query lanes and richer dossiers than adding counterarguments late in writing
- "both sides" needs guardrails so explanatory topics generate tradeoffs, limits, and competing interpretations instead of fake controversy

**Tradeoff:**
- plan evaluation is stricter about missing debate structure
- deterministic planning carries more topic-shaping logic
- downstream stages must preserve consensus points and disagreement points separately instead of inferring them from raw claims alone

## 0.6. Treat source-family diversity as advisory, not a safety blocker
**Decision:** Narrow-but-relevant research corpora no longer fail `Coverage & Relevance Review` or `Safety Scrub` just because the accepted sources land in one family; source-family diversity is advisory, while safety blockers are limited to off-topic, unusable, social-only, or freshness-insufficient research.

**Why:**
- the user explicitly wants relevance to dominate over grounding purity
- the old `source_coherence` path was still turning one-family but credible corpora into hard failures
- safety should mean dangerous or misleading narration risk, not imperfect source-shape symmetry

**Tradeoff:**
- more runs will proceed with warnings when research is credible but narrow
- the coherence layer now needs a separate safety-specific signal instead of reusing source-family count as a proxy
- comparison topics still keep a real balance gate, because one-sided comparisons are a different failure mode than narrow source diversity

## 0.7. Move the default local app port off `8000`
**Decision:** AutoCast now defaults to local port `47173` instead of `8000`, while still honoring `APP_PORT` overrides.

**Why:**
- the user's machine already has other local AI apps that commonly claim `8000`
- repeated collisions with `oMLX` made the web UI look broken even when AutoCast itself was fine
- a high unusual port is less likely to be taken by background developer tools

**Tradeoff:**
- existing habits and old docs that assumed `localhost:8000` need to be updated
- local bookmarks or scripts that hard-code `8000` must switch to `47173` unless they already set `APP_PORT`

## 1. Keep the repo live-first for product use and fixture-first for automated verification
**Decision:** The app treats the MLX-backed quality path as the required happy path for real use, while keeping a deterministic fixture lane for tests, e2e, and explicit developer verification.

**Why:**
- the spec requires a realistic local path
- automated verification should not depend on large-model downloads
- one codepath with injected providers is simpler than a separate mock app

**Tradeoff:**
- the bootstrap path is heavier because it installs and preloads the live stack up front
- fixture mode is no longer an acceptable silent fallback for the smoke or UI happy path

---

## 2. Use SQLAlchemy + startup schema creation instead of Alembic
**Decision:** The database layer uses SQLAlchemy 2.x with startup schema creation and a hand-managed FTS5 virtual table.

**Why:**
- startup friction stays low
- the repo is easier to bootstrap in one shot
- the schema is small and local-first

**Tradeoff:**
- schema evolution is manual
- there is no historical migration chain yet

---

## 3. Keep job execution in-process
**Decision:** Web requests schedule jobs through a local `ThreadPoolExecutor`, and CLI runs the same pipeline synchronously.

**Why:**
- it satisfies the local-first constraint
- it avoids queue infrastructure
- it keeps the app easy to inspect and debug

**Tradeoff:**
- in-flight jobs are not resumable after process restart
- concurrency is intentionally limited

---

## 4. Script editing uses structured turns as the canonical write path
**Decision:** The API writes full structured turn lists, while markdown remains a derived artifact for human inspection.

**Why:**
- rerender reuse depends on stable turn ids and metadata
- freeform markdown parsing would be brittle
- the API can preserve speaker, pause, and rate metadata cleanly

**Tradeoff:**
- the browser editor is simple rather than rich
- manual edits in the UI are line-oriented instead of prose-first

---

## 5. Use `mlx-audio` for both Qwen3-TTS and Kokoro providers
**Decision:** The quality and fast speech providers are both implemented through `mlx-audio`, grounded in the current official examples.

**Why:**
- one MLX-native speech runtime keeps the stack narrower
- the Qwen3-TTS example supports stable voice-description based synthesis
- the Kokoro example gives a practical fallback path

**Tradeoff:**
- live TTS depends on local MLX package availability
- provider wrappers need to tolerate upstream API drift
- quality mode now fails closed instead of silently dropping to Kokoro or fixtures

---

## 7. Use `requests.Session` for Wikimedia live access
**Decision:** The live Wikipedia clients use `requests.Session` with a stable user agent instead of `httpx`.

**Why:**
- Wikimedia's Action API is responding reliably to `requests` on the target machine
- the previous `httpx` combination produced 403s in practice
- using a single normalized client keeps the live Wikipedia path simpler to reason about

**Tradeoff:**
- the repo keeps `httpx` for tests and other non-Wikimedia usage
- the Wikipedia adapters now carry a small amount of custom normalization logic for the REST HTML endpoints

---

## 8. Expose readiness explicitly and gate quality mode on it
**Decision:** The app now performs explicit live readiness checks and blocks non-fixture quality generation when the quality stack is not healthy.

**Why:**
- the user should know before clicking Generate whether the machine is truly provisioned
- the happy path must use Qwen3.5 27B plus Qwen3-TTS, not silent fallbacks
- the smoke command should fail clearly when the live stack is incomplete

**Tradeoff:**
- the first readiness check is slower because it probes binaries, live sources, and model loads
- TTS readiness now performs a short synthesis probe instead of a load-only probe, which is slower but catches upstream API drift before a real job starts
- the index page now depends on an explicit readiness fetch to show actionable status

---

## 9. Use `mlx-vlm` for the required Qwen 3.5 text models
**Decision:** The default and fast text models stay exactly `mlx-community/Qwen3.5-27B-4bit` and `mlx-community/Qwen3.5-9B-4bit`, but the runtime loads them through `mlx-vlm` instead of plain `mlx-lm` because those repos are Qwen 3.5 VL-family models.

**Why:**
- the shipped configs expose `model_type: qwen3_5` and `Qwen3VLProcessor`
- the plain `mlx-lm` path rejects that model type on the target machine
- `mlx-vlm` supports prompt-only generation with the same MLX-first local runtime

**Tradeoff:**
- the live stack now needs `mlx-vlm` in addition to `mlx-lm`
- the bootstrap path intentionally layers `mlx-audio` after the VLM/text install because upstream package pins have not yet converged on a single resolver-clean set

---

## 10. Pin the live bootstrap to Python 3.13
**Decision:** The first-class live bootstrap now creates the project virtualenv with Homebrew `python@3.13`.

**Why:**
- the Kokoro fallback path currently imports `misaki`, which imports spaCy
- on the target machine, spaCy's current stack still fails under Python 3.14 during import
- the user asked for the full happy path, which includes Kokoro readiness, not just the quality-only path

**Tradeoff:**
- the live environment no longer follows the system default Python automatically
- fixture and unit test work can still run on newer Python versions, but the ready-to-use UI/bootstrap path is intentionally stricter

---

## 6. Fail early on under-supported topics, but keep artifacts
**Decision:** If the verifier cannot preserve at least a thin safe episode, the job stops with `insufficient_sources` and writes the plan, partial research, and logs anyway.

**Why:**
- the spec prioritizes honesty over fabricated completeness
- the user can inspect why the topic failed
- preserved artifacts make debugging and prompt tuning easier

**Tradeoff:**
- some jobs end without audio
- the threshold for “enough to continue” is conservative

---

## 11. Scope deterministic source, claim, and segment IDs per job
**Decision:** Deterministic identifiers such as `src_wiki_01`, `claim_01`, and `seg_001` are only unique within a job, not across the whole database.

**Why:**
- repeated runs should preserve human-readable IDs without colliding with earlier jobs
- the pipeline and artifact paths already treat those IDs as per-job labels
- live smoke and UI generation need to work on a reused local database, not only on a clean one

**Tradeoff:**
- startup migrations now rebuild legacy `sources`, `claims`, and `audio_segments` tables in place
- the repo keeps a small amount of manual schema evolution logic until a fuller migration system is warranted

---

## 12. Fail closed on repetitive scripts and keep stage provenance visible
**Decision:** Planning, verification, script drafting, and dialogue polish now persist stage diagnostics and record whether each stage used the model or the deterministic fallback. Script and dialogue evaluation explicitly reject structurally repetitive drafts.

**Why:**
- the previous silent fallback path hid model failures behind apparently successful jobs
- a short podcast should shorten or fail honestly rather than pad itself with repeated sentences
- persisted diagnostics let the UI and artifacts explain why a stage fell back

**Tradeoff:**
- some jobs now fail instead of limping through with generic filler
- the fallback writer and evaluator carry more custom logic than before

---

## 13. Lock quality Qwen speech to two fixed CustomVoice speakers
**Decision:** Quality speech now uses the Qwen `CustomVoice` model with exactly two fixed speakers: `vivian` for `host_a` and `ryan` for `host_b`.

**Why:**
- the earlier `VoiceDesign` path drifted identity across turns and sounded like many actors
- the product is a two-host podcast, not an open-ended voice-design sandbox
- fixed speakers make caching, readiness probes, and smoke assertions deterministic
- the user wanted a clearly female lead paired with a deeper male co-host rather than two similar male narrators

**Tradeoff:**
- quality mode gives up some expressive range from voice-description prompts
- the default pair is opinionated and English-first instead of maximally customizable

---

## 14. Use compact structured model payloads for script and dialogue stages
**Decision:** The live model no longer emits the full persisted `ScriptDocument` during writing stages. Instead, script drafting returns a compact turn list and dialogue polish returns a compact turn rewrite payload, and the application rebuilds the canonical typed script locally.

**Why:**
- the full script schema was expensive for the 27B model to emit reliably
- smaller structured outputs reduce parse failures and keep quality-mode runs moving
- the persisted on-disk artifact is still the same fully typed `ScriptDocument`

**Tradeoff:**
- the app owns more post-processing logic between model output and persisted script
- the prompt contract for the critical writing stages is narrower and more opinionated

---

## 15. Use contextual artifact filenames and a crash-safe live suite
**Decision:** User-facing artifacts now use `<topic-slug>__<job_id>` basenames, and heavy live verification runs execute in subprocesses with one retry on crash or timeout.

**Why:**
- repeated runs should not overwrite each other or download as generic `final.mp3`
- the user asked for a real 3-run live release bar, not a single happy-path smoke
- Python/MLX crashes need to be contained so future builds can recover automatically

**Tradeoff:**
- the acceptance tooling is more elaborate than a single smoke command
- commands that only inspect health should avoid forcibly cleaning running jobs, so interrupted-job recovery is now explicit at worker startup and verification retry boundaries

---

## 16. Use thread-safe timeouts for transcript retrieval
**Decision:** The YouTube transcript client now uses daemon-thread timeouts instead of `signal.setitimer`.

**Why:**
- the UI and async job runner execute the pipeline off the main interpreter thread

---

## 17. Judge scripts by debate structure, not canned phrases
**Decision:** Script writing and dialogue polish now carry explicit debate-structure metadata, and script evaluation scores that structure directly instead of relying mainly on fixed lexical markers.

**Why:**
- the previous evaluator rejected good drafts because the hosts did not use the exact rebuttal phrases the heuristics expected
- the product goal is a logic-led, high-intensity debate, so the contract should live in typed turn metadata as well as prose
- retry feedback is more actionable when it refers to missing structural moves instead of vague style complaints

**Tradeoff:**
- the script schema and writer/editor contracts are slightly richer
- acceptance logic now depends on internal turn metadata staying coherent through draft, polish, UI edit, and rerender flows

---

## 18. Preserve the actual failed stage and keep overlap restrained
**Decision:** Pipeline failures now keep the true failing stage visible, and speech overlap is allowed only as a tightly bounded accent on heated exchanges.

**Why:**
- users should see `script_evaluation` when that is what failed, not a misleading `Final Mix`
- small interruptions can increase dramatic energy, but full overlap would quickly damage intelligibility

**Tradeoff:**
- the job metadata carries more explicit failure provenance
- TTS stitching and subtitle timing now handle a limited overlap path, which adds some audio logic complexity
- `signal`-based timeouts crash in those worker threads
- the pipeline only needs to abandon slow transcript/subtitle fetches, not kill the whole job

**Tradeoff:**
- a timed-out background fetch may continue briefly in a daemon thread
- timeout enforcement is softer than a true process kill, but it works consistently across CLI and UI runs

---

## 17. Skip age-gated or broken YouTube subtitle fallbacks instead of failing the job
**Decision:** If `yt-dlp` cannot extract subtitle metadata for a candidate video, the source is skipped and the research loop continues.

**Why:**
- some otherwise relevant YouTube results are age-gated or extractor-hostile
- the product should fail only when coverage is actually thin, not when one candidate is unusable
- the verifier and ranking logic already expect source pruning

**Tradeoff:**
- the logs still record extractor errors from `yt-dlp`
- some topics may need a few more search candidates to reach the same coverage target

---

## 18. Keep the browser preflight lightweight and validate readiness in-page
**Decision:** The live UI verifier now waits only for the FastAPI index route to respond before loading the page, and the page itself resolves readiness from `/health`.

**Why:**
- polling `/health?refresh=true` before page load was triggering expensive readiness work repeatedly
- the browser acceptance path should validate the same readiness surface the user sees
- avoiding pre-page refresh loops makes UI runs reliable and much easier to diagnose

**Tradeoff:**
- the first browser page load may still spend a few seconds resolving live readiness
- readiness is now treated as a user-visible page concern rather than a hidden server-start gate

---

## 19. Prefer polished five-minute episodes over padded six-minute ones
**Decision:** The minimum runtime floor is now five minutes instead of six, while the writer still aims higher when evidence density supports it.

**Why:**
- the product sounds better when it ends cleanly instead of stretching weak beats
- the user explicitly prioritized pull and polish over a rigid minimum
- the 10-minute hard cap still remains intact

**Tradeoff:**
- some good episodes are shorter than the original floor
- acceptance tooling must evaluate density and payoff, not just length

---

## 20. Treat final WAVs as temporary intermediates and manage jobs with hard delete
**Decision:** The stitched final WAV is deleted immediately after MP3 encoding succeeds, and the UI/CLI now manage jobs through hard-delete actions that remove both SQLite rows and `outputs/<job_id>/` artifacts.

**Why:**
- the user wanted the app to reclaim local disk space aggressively
- the final MP3 and cached per-turn segments are sufficient for playback and rerender reuse
- generated podcasts should be manageable directly from the dashboard and studio, not only from the filesystem

**Tradeoff:**
- `final.wav` is no longer a durable artifact and cannot be linked from the UI after success
- duration and verification paths must rely on stored metadata or the MP3, not the WAV
- delete-all is intentionally destructive and clears historical acceptance/debug outputs under `outputs/`

---

## 21. Rank YouTube sources after transcript fetch and target a deeper video set
**Decision:** The research pipeline now targets at least 10 YouTube videos per topic, fetches transcripts before final YouTube ranking, and maps transcript-backed video quality into a bounded positive relevance score for the UI.

**Why:**
- the previous ordering ranked candidates before transcript retrieval, which pushed many usable videos toward `0% relevance`
- the user wanted the raw source library to show more real YouTube material, not just Wikipedia plus a few surviving clips
- transcript-backed videos should be visibly usable evidence, not punished by a pre-transcript scoring pass

**Tradeoff:**
- YouTube retrieval does more work per topic and can hit subtitle rate limits more often
- subtitle fallback now fails soft on HTTP errors, so some borderline videos are skipped instead of crashing research
- relevance scores are intentionally heuristic and UI-facing, not a formal confidence measure

**Why:**
- live Qwen + Qwen-TTS runs were consistently producing strong, source-backed episodes around five minutes of actual audio
- forcing a six-minute minimum encouraged bridge-padding that polluted good closings
- the spec requires staying below ten minutes, not stretching weak material to hit a longer floor

**Tradeoff:**
- some successful episodes are shorter than the original six-minute implementation target
- evaluation has to rely more on quality and source diversity than on runtime alone

---

## 20. Treat humor and host contrast as first-class quality gates
**Decision:** Script and dialogue evaluation now fail episodes that keep the facts but lose the playful female lead / grounded male co-host contrast or rely on bland, generic humor.

**Why:**
- the user asked for a more entertaining show, not just a technically correct transcript
- episodes can pass repetition and runtime checks while still sounding flat and interchangeable
- the acceptance reports should explain style failures explicitly instead of calling them clean

**Tradeoff:**
- the writing prompts are now more opinionated about host roles and comic texture
- humor and persona checks are heuristic, so live validation still benefits from spot-checking the generated openings and a mid-episode exchange

---

## 21. Fail and clean up interrupted live verification runs immediately
**Decision:** Hidden live verification commands now catch interrupts and launcher failures, write a failure report, and mark any in-flight job rows failed instead of leaving them in `running`.

**Why:**
- the user explicitly called out past Python crashes during heavy verification
- UI-driven acceptance runs can be interrupted by Playwright shutdowns or manual aborts
- stale `running` jobs make later live validations ambiguous and pollute readiness/status views

**Tradeoff:**
- an interrupted validation will fail closed and clean up all in-flight jobs owned by that process
- the cleanup path favors operational clarity over trying to salvage partially completed live jobs

---

## 22. Keep the new studio UI server-rendered and product-faithful
**Decision:** The redesigned UI follows the supplied liquid-glass reference screens, but it stays FastAPI + Jinja + vanilla JS/CSS and adapts any conflicting reference affordances to AutoCast's real product model.

**Why:**
- the user wanted a dramatic visual upgrade, not a frontend stack migration
- the current product is local-first and already exposes the data needed for a rich dashboard and job studio
- copying unsupported reference elements like Spotify deploy or non-YouTube/Wikipedia sources would misrepresent the product

**Tradeoff:**
- the frontend code is richer and more view-model driven than the original thin templates
- some glamorous reference telemetry had to be replaced with truthful derived status, evidence, and artifact data instead of decorative fake numbers

---

## 23. Make the content pipeline argument-first and debate-driven
**Decision:** The podcast writing stack now inserts an `editorial_framing` stage that builds a typed argument map before outlining, and the quality gates prioritize hook strength, counterargument, debate tension, reasoning-chain completeness, and closing aftertaste over humor or playful banter.

**Why:**
- the previous prompts, fallback templates, and acceptance gates were pushing the system toward “funny enough” instead of “impossible to stop listening to”
- the fallback writer was contaminating even good runs with phrases like “the funny part,” “cheat code,” and other shallow rhetorical crutches
- the user explicitly wanted courtroom-level intellectual debate, stronger hooks, better reasoning, and episodes that leave a durable argument behind

**Tradeoff:**
- the pipeline is more opinionated about host roles and will now fail cleanly on flat-but-factual scripts
- the deterministic fallback is denser, shorter, and less forgiving about weak evidence because it now refuses to pad summary beats into a fake argument
- acceptance and fixture tests had to be rewritten around reasoning/tension metrics instead of humor density

---

## 24. Replace fixed host voices with a curated persona library
**Decision:** Voice selection now comes from a first-class persona catalog with six original debate-ready voice actors. Users choose `Voice Actor 1` and `Voice Actor 2` in the request form, and the selected pair flows through request storage, previews, rendering, manifests, and acceptance checks.

**Why:**
- two hard-coded host voices were too limiting for a product that is supposed to feel like a real podcast studio
- the user explicitly asked for authoritative, intellectual, courtroom-drama voices with accent coverage and inline auditioning
- persona-level selection lets the UI and runtime talk about voice actors in product terms instead of leaking provider-specific preset names

**Tradeoff:**
- the TTS layer now carries a small, app-owned catalog and persona-resolution logic instead of treating the provider voice list as the product surface
- fast mode uses mapped approximations for the same personas, so identity is consistent even when the fallback provider cannot match the premium render exactly

---

## 25. Serialize MLX work and keep editorial framing deterministic by default
**Decision:** Live MLX text and TTS operations now run through a shared operation lock, the in-app live job runner is single-worker, and `editorial_framing` defaults to the deterministic argument-map path unless explicitly enabled via settings.

**Why:**
- a real live generation crash on March 12, 2026 showed a Metal GPU timeout inside MLX during `editorial_framing`, which brought the whole Python process down
- the framing stage is important editorially, but it is not the best place to spend the most fragile and expensive 27B model budget
- the repo guidance already prefers loading only one large model family at a time, so serializing MLX work is the safer default for the app server

**Tradeoff:**
- live jobs no longer run in parallel in the same server process; additional jobs wait their turn instead of competing for GPU state
- framing becomes less stylistically expressive by default, but much faster and more reliable, while the model budget remains focused on `script_draft` and `dialogue_polish`
- preview synthesis and generation now serialize against one another, so previews may wait briefly during an active live render instead of risking a crash

---

## 26. Fail closed on tricky topics unless the source set is coherent
**Decision:** The research pipeline now runs a deterministic topic-coherence gate before verification, persists a `research-quality` artifact, and stops early when a tricky topic produces loosely related Wikipedia pages, weak metadata-only YouTube support, or claims that are too generic to support a serious debate.

**Why:**
- tricky topics were able to ingest loosely related source material and then turn it into confident-sounding but shallow or wrong scripts
- the product goal is an addictive, logic-led debate show, which collapses fast if the evidence set is even slightly incoherent
- a deterministic coherence gate is cheaper and more reliable than spending extra 27B model budget trying to rescue bad retrieval

**Tradeoff:**
- some previously “good enough” runs now fail earlier as `insufficient_sources`
- the pipeline is more opinionated about topic fit, especially for brand, current-event, and normative prompts
- accepted source counts may be lower on noisy topics because the analyzer rejects weak but superficially related material instead of letting it leak downstream

---

## 27. Treat two-entity comparisons as a first-class topic shape
**Decision:** Topics like `Henry Cavill or Chris Hemsworth` now use a dedicated `comparison` topic kind, fetch direct Wikipedia anchors for both entities first, allow balanced comparison-heavy metadata support when YouTube transcripts are rate-limited, and evaluate coverage by per-entity balance instead of requiring one shared canonical page.

**Why:**
- the tricky-topic gate was misclassifying dual-entity comparisons as `brand` topics, which produced irrelevant planner subtopics and caused coverage review to fail even when there were usable sources
- Wikipedia entity pages are the stable anchor for this kind of episode, so comparison topics need exact-entity retrieval before broader search results
- celebrity and other A-vs-B debates often have enough safe comparison coverage even when YouTube transcript availability is patchy or rate-limited

**Tradeoff:**
- the comparison path is more specialized and carries extra topic-shape logic instead of one generic tricky-topic policy
- metadata-only YouTube evidence is now acceptable for comparison topics only when both Wikipedia anchors are present and the accepted comparison corpus is balanced across both entities
- the pipeline still fails closed on one-sided comparison corpora, but the failure reason is now a coverage imbalance or missing direct comparison coverage rather than a generic source-family mismatch

---

## 28. Make grounding UI read from the canonical coverage contract and mark old runs stale
**Decision:** The studio UI now reads grounding state only from `ResearchCoverageReport`, treats advisory shortfalls as warnings instead of failures, and marks artifacts without the current contract version as stale rather than replaying pre-change failure semantics.

**Why:**
- the relevance-first acceptance contract already made source-family diversity advisory, but the job page was still mixing in older `research_quality` metadata and generic failed-job rules
- users were seeing red `Evidence Grounding` failures for advisory misses like `source-family diversity is below target (3/4)` even though the canonical coverage report would have allowed the run to proceed
- old artifacts from earlier contract versions need to be obvious so the UI does not silently misrepresent them as current decisions

**Tradeoff:**
- the UI layer now carries an explicit compatibility path for stale research artifacts instead of assuming every stored result uses the current contract
- some older failed jobs will now show a rerun recommendation rather than their original grounding failure copy
- coverage-version plumbing had to be added to research outputs so the backend can tell current and legacy runs apart deterministically

---

## 29. Add explicit topic classification before research planning
**Decision:** The pipeline now runs a dedicated `topic_classification` stage before planning, classifying each topic by kind, domain, freshness hint, debate shape, and research posture so planning and downstream reasoning have explicit context.

**Why:**
- relying on downstream heuristics alone makes it too easy for planning to miss the kind of research a topic really needs
- the user explicitly wanted a reasoning model to understand the domain of the topic early so it can make more informed source and debate decisions
- classification is cheap, deterministic, and useful both for prompt context and for UI observability

**Tradeoff:**
- the visible pipeline is one stage longer, and manifests now carry an extra classification artifact
- the planner prompt and fallback planner are slightly more opinionated because they now inherit a domain-specific research posture
- domain classification is heuristic, so it is intentionally coarse and advisory rather than pretending to be a perfect ontology

---

## 30. Lighten `evidence_verification` into a safety scrub and move debate composition into outline
**Decision:** The `evidence_verification` stage now exists to keep unsafe factual narration and clearly unusable research out of the pipeline, not to prove that the dossier already contains a rich counter-position. The actual assembly of strongest case for, strongest case against, baseline agreement, and live fault lines now happens in `Episode Outline` using dossier material.

**Why:**
- the old stage was still creating hard failures for thin counter-position coverage even when the research set was safe enough to write from
- the user explicitly wanted this stage removed or made very light, with viewpoints and counterviews composed later from the research material
- outline and later editorial stages are a better place to judge whether the episode is flat, because they can build tension from tradeoffs, contradictions, and attributed opinions instead of demanding perfect opposition up front

**Tradeoff:**
- the safety stage is less opinionated about debate richness and will allow more runs to continue with warnings
- outline generation is now responsible for synthesizing opposition when explicit counter-view material is thin, which makes it more editorially important than before
- debate weakness now surfaces later in framing/script quality checks rather than as an early research stop, so failures move closer to where the actual arc is built

---

## 31. Add a step-zero topic-understanding stage with non-evidentiary search enrichment
**Decision:** The pipeline now runs an always-on `topic_understanding` stage before classification. It uses a small bundle of broad web/news search queries plus lightweight Wikipedia and YouTube metadata to normalize entities, infer the likely domain and debate frame, and enrich classification before planning starts.

**Why:**
- repeated research and eval failures were rooted in weak topic framing at the very start of the pipeline, especially for ambiguous prompts, product debates, and prompts with freshness language
- raw-topic heuristics alone were not reliable enough to infer the right domain, comparison shape, or likely disagreement axis
- current retrieval practice strongly benefits from query rewriting and expansion before the main retrieval loop, so the highest-leverage fix is to add lightweight understanding before classification rather than more downstream rules

**Tradeoff:**
- the visible pipeline is one stage longer and adds a small amount of network latency to every run
- step-zero search snippets are intentionally non-evidentiary, so they improve framing but cannot satisfy factual grounding or accepted-source thresholds by themselves
- classification and planning are now more robust, but they also depend on one more persisted artifact and versioned contract that needs to stay inspectable in tests and UI diagnostics

---

## 32. Make runtime/build truth explicit and refuse to treat stale jobs as current
**Decision:** Every current run now carries a runtime fingerprint across job metadata, manifest, coverage artifacts, and stage diagnostics. The job view treats missing `topic_understanding`, missing runtime fingerprinting, or mismatched contract versions as a `stale server build` warning instead of replaying the run as if it used the current stack.

**Why:**
- repeated investigations were being poisoned by stale live-server jobs that predated the current topic-understanding and relevance-first logic
- the user needed the app to prove which build and contract actually produced a run before any diagnosis could be trusted
- stale runtime problems should be surfaced as stale-runtime problems, not disguised as research or safety failures

**Tradeoff:**
- manifests and coverage artifacts now carry more version metadata than before
- the UI has to reason about current-vs-stale runtime state in addition to pass/warn/fail coverage state
- old jobs are noisier but much more truthful because they are explicitly marked as stale instead of being silently misread

---

## 33. Named-topic relevance outranks source prestige in product-debate retrieval
**Decision:** Product-review and product-vs-class topics now synthesize canonical subject/target queries and Wikipedia anchors from normalized entities, never from the full raw prompt, and accepted evidence must match the normalized subject or comparison class unless it qualifies as a narrow background exception.

**Why:**
- the BMW iX3 failures showed that credible-but-irrelevant sources such as off-topic Wikipedia pages were getting through because source prestige was overpowering topical fit
- using the full raw prompt as a search or Wikipedia anchor amplified malformed intent framing instead of correcting it
- the user explicitly asked for a first-principles step zero where the topic is understood first and only dangerous or unusable research hard-fails later

**Tradeoff:**
- social retrieval is now delayed until named-topic coverage exists, which can reduce early-source volume on noisy topics
- direct background/context sources are admitted through a much narrower path and may require more explicit entity mentions than before
- planner and executor logic are more opinionated about canonical entities, but the resulting runs are much more inspectable and much less likely to drift into irrelevant research

---

## 34. Replace preset voices with certified local personas and Chatterbox render lanes
**Decision:** The speech product surface now centers on reusable local voice personas rather than a fixed preset voice catalog. Users create personas from either a YouTube link or an uploaded local file, AutoCast ingests and certifies them locally, previews are only available after certification, and podcast jobs require two distinct certified personas. `quality` renders with Chatterbox final, `fast` renders with Chatterbox preview, and both use one internal `podcast_dramatic` profile while AutoCast keeps ownership of pause timing, overlaps, subtitles, and rerender behavior.

**Why:**
- the user explicitly asked to swap the AutoCast audio layer over to the Omnivious persona workflow rather than keep provider-specific preset speakers
- persona-first casting makes the product contract stable even if the underlying TTS backend changes, and it keeps identity tied to local source material instead of to hidden provider ids
- certification and profile-version tracking give the app a robust cache invalidation story for previews, per-turn audio, rerenders, manifests, and acceptance diagnostics

**Tradeoff:**
- readiness is stricter because speech generation is no longer considered ready until at least two personas have successfully certified
- the UI and local persistence are more complex because they now need persona jobs, progress polling, source handling, certification failures, preview caches, and profile-version metadata
- old provider-specific assumptions remain as compatibility shims in a few places, but they are no longer the user-facing product surface
