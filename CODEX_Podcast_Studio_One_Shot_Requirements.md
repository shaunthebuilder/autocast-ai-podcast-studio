# Codex One-Shot Build Spec: Local Podcast Studio, YouTube + Wikipedia Only

## Purpose

Build a **local-first, zero-paid-API podcast studio** that takes a topic and produces a **two-host podcast episode with a hard cap of 10 minutes** with:

- source-backed research
- research restricted to **YouTube and Wikipedia only**
- a smart, engaging, curiosity-driven two-character script
- two distinct voices, one male and one female
- fully local generation on **macOS Apple Silicon**, optimized for an **M1 Pro with 32 GB unified memory**
- a simple local web UI and CLI

This is a **focused v1**, not a notebook product, not a general research platform, and not a production DAW replacement. Build the smallest system that runs reliably and sounds good on the target machine.

This document is the **source of truth**. Implement end to end without follow-up questions. When there is ambiguity, choose the **simplest design that preserves quality, source discipline, and local reliability**, and document the choice in `docs/decisions.md`.

---

## How Codex should use this file

1. Read this file fully before making changes.
2. Create a small root `AGENTS.md` with durable repo rules and commands.
3. Create `.agent/PLANS.md` and one execution plan file for this build.
4. Implement the project from scaffold to working product.
5. Keep the repo **Python-first**. Avoid a separate frontend build.
6. Prefer straightforward, typed, debuggable code over framework cleverness.
7. Add tests as you go.
8. Verify the build with lint, unit tests, integration tests, fixture-mode e2e, and one live smoke path.
9. Leave behind a clean local developer experience with one bootstrap script.
10. Do not leave TODO stubs on the critical path.

### Important execution rule

Do **not** over-engineer the agent system. The product is a **single durable workflow with typed stage outputs and evaluation gates**, not an academic multi-agent playground.

---

## What changed from the original plan

The original attached plan targeted a broader web-research workflow with SearXNG, Crawl4AI, Playwright fallback, Ollama, Kokoro, and a target runtime of about 15 minutes.

This rewritten plan makes four deliberate changes:

1. **Research is restricted to YouTube and Wikipedia only**
2. **The runtime target is tightened to 6 to 10 minutes, with 10 minutes as the hard cap**
3. **The model stack is MLX-first on Apple Silicon**
4. **The product is simplified so Codex has a much better chance of producing a repo that actually works in one shot**

### Why these changes are correct

- Narrowing sources reduces crawling complexity and improves inspectability.
- A 10-minute target is easier to keep tight, well-paced, and believable with local TTS.
- MLX is the right default runtime family for Apple Silicon.
- Codex performs best when the task is explicit, verifiable, and broken into focused implementation phases.

---

## Final product definition

### What the product does

A user enters a topic such as:

- `How container shipping changed global trade`
- `Why black holes are not giant vacuum cleaners`
- `What actually happens inside a chip fab`

The app then:

1. plans the research
2. gathers source material from Wikipedia and YouTube only
3. verifies factual support
4. writes a two-host script
5. polishes it for pacing and speech
6. renders two different voices
7. produces final audio plus visible sources and script artifacts

### What the product is not

- not a file-upload analysis tool
- not a browser-wide deep-research system
- not a generic RAG framework
- not a collaborative editor
- not a voice cloning product
- not a DAW
- not a human-clone voice system
- not an unlimited-duration podcast generator

---

## Hard constraints

The build must satisfy all of the following.

### Product constraints

- Input: a topic and optional user controls.
- Output: a 2-host podcast with a target runtime of **6 to 10 minutes**.
- Default target length: **8 minutes**.
- Hard upper bound: **10 minutes**.
- Default language: English.
- Default tone: smart, warm, curious, lightly funny.
- Hosts: one curious host and one explainer host.
- Voice output: one male and one female voice by default.
- The two voices must feel **pleasant and complementary**, not cartoonish.
- Must show research sources in the UI.
- Must allow script inspection and light editing before re-render.

### Technical constraints

- Must run locally on **macOS Apple Silicon**, target **M1 Pro / 32 GB RAM**.
- No paid APIs.
- No cloud dependency required for the happy path.
- Open-source tools and open/open-weight models only.
- Must be **MLX-first** for text and speech.
- Must not require Docker on the critical path.
- Must not require Kubernetes, Redis, Postgres, SearXNG, Crawl4AI, or heavy distributed infra.
- Must not require LangChain or LangGraph for the core pipeline.
- Must not require a JS-heavy frontend build system.
- Must not use any research sources outside **YouTube and Wikipedia**.

### UX constraints

- One bootstrap script for macOS.
- One command to start the app after bootstrap.
- Progress must be visible stage by stage.
- Failures must preserve intermediate artifacts and explain what failed.
- If the source-limited corpus is insufficient, the UI must say so clearly instead of faking completion.

---

## Final stack decisions

These are decisions, not suggestions.

| Concern | Decision | Notes |
|---|---|---|
| Text model runtime | **MLX-first provider** | Hide loader details behind one provider abstraction. |
| Default quality text model | **`mlx-community/Qwen3.5-27B-4bit`** | Best quality local choice that still fits the target machine when used carefully. |
| Fast text model | **`mlx-community/Qwen3.5-9B-4bit`** | Faster fallback and dev-friendly mode. |
| Default mode | **`quality`** | The target machine can handle it if only one major model family is loaded at a time. |
| Research discovery | **`yt-dlp` for YouTube discovery + metadata** | No API key required. |
| Transcript acquisition | **`youtube-transcript-api` first, `yt-dlp` subtitles fallback** | No transcript, no evidence-grade YouTube source in MVP. |
| Wikipedia access | **MediaWiki Action API + MediaWiki REST API** | Do not use the deprecated Core REST path. |
| Retrieval | **SQLite + FTS5 + filesystem artifacts** | No vector DB required for this corpus size. |
| Orchestration | **Custom typed Python state machine** | Easier for Codex to finish and easier to debug. |
| UI | **FastAPI + server-rendered HTML + minimal JS** | Light and practical for one-shot implementation. |
| Storage | **SQLite + filesystem artifacts** | Keep provenance and rerender support simple. |
| Default quality TTS | **`mlx-audio` + Qwen3-TTS 1.7B MLX family** | Use VoiceDesign or CustomVoice path to guarantee one male and one female English voice. |
| Fast/fallback TTS | **Kokoro-82M via `kokoro-mlx`** | Keep a robust low-friction fallback path. |
| Audio stitching | **ffmpeg** | Use subprocess, keep it deterministic. |
| Testing | **pytest + Playwright** | Python-first verification plus browser e2e in fixture mode. |

### Important non-decisions

Do **not** make these part of the critical path:

- generic web crawling
- source expansion beyond YouTube and Wikipedia
- broad search-engine integration
- embeddings-first design
- vector DB
- LangGraph or other agent frameworks
- React or Next.js
- user auth
- voice cloning UX
- document uploads
- background queue infra

---

## Model choices and operating modes

Use the attached MLX model summary as the guiding constraint.

### 1. Text reasoning and generation

#### Default quality mode
- Model: `mlx-community/Qwen3.5-27B-4bit`
- Use for:
  - Orchestrator / Evaluator
  - Research Planner
  - Research synthesis
  - Evidence verification
  - Outline generation
  - Script drafting
  - Dialogue editing

#### Fast mode
- Model: `mlx-community/Qwen3.5-9B-4bit`
- Use for:
  - fast local runs
  - development and fixture-adjacent manual testing
  - lower-latency retries
  - fallback if quality mode is unavailable

#### Explicit non-choice
Do **not** add a second reasoning model like Phi-4 in v1. It may help in some cases, but it adds operational complexity for too little gain in a one-shot build.

### 2. TTS

#### Default quality path
Use the **Qwen3-TTS 1.7B MLX family**, with a provider that can produce:

- one stable male voice profile
- one stable female voice profile
- both in English
- both pleasant and distinct
- both suitable for turn-by-turn podcast dialogue

Preferred implementation path:

1. use `mlx-audio`
2. use the **VoiceDesign** or **CustomVoice** capable 1.7B model path
3. define two fixed persona descriptions in config
4. render all turns with those stable persona descriptions

Do **not** build a user-facing cloning workflow in v1.

#### Fast / fallback path
- `kokoro-mlx`
- use a validated male/female pair
- keep it available as the fallback and fast mode

### 3. Retrieval

For MVP, use:

- SQLite FTS5 over cleaned source text and summaries
- no vector DB
- no required embedding model

This is intentional. Episode research corpora are small enough that good text cleaning, source summaries, evidence maps, and FTS are enough.

---

## Source policy: YouTube and Wikipedia only

This section is non-negotiable.

### Allowed source families

#### Wikipedia
Allowed:
- English Wikipedia article pages
- MediaWiki Action API responses for English Wikipedia
- MediaWiki REST API responses for English Wikipedia

Primary uses:
- definitions
- terminology
- chronology
- high-confidence baseline facts
- summary anchors
- section-level grounding
- page revision timestamps

#### YouTube
Allowed:
- YouTube video metadata
- video descriptions
- chapters when available
- transcripts / subtitles when available
- channel metadata available through the selected tool path

Primary uses:
- explanations
- lectures
- interviews
- demonstrations
- documentaries
- intuition-building examples
- recent takes and updates

### Disallowed sources

The app must **not** use:

- arbitrary web pages
- blog posts
- PDFs
- RSS feeds
- Reddit
- X / Twitter
- direct news sites
- web search engines
- crawler output from non-YouTube pages

### Why this narrow policy exists

The product is easier to trust and easier to inspect when the source universe is explicit. The UI can clearly show where every claim came from. The tradeoff is narrower topic coverage, which is acceptable and must be surfaced honestly.

---

## User experience

### Primary user flow

1. User opens the local web app.
2. User enters:
   - topic
   - optional audience
   - optional angle
   - target length, default **8 minutes**, max **10**
   - mode: `quality` or `fast`
3. User clicks **Generate Podcast**.
4. UI shows stage-by-stage progress:
   - Planning
   - Wikipedia retrieval
   - YouTube discovery
   - Verification
   - Outline
   - Script draft
   - Dialogue polish
   - TTS render
   - Finalization
5. User can inspect:
   - research brief
   - sources
   - final script
   - final audio
6. User can optionally edit the script and click **Re-render Audio**.

### UI requirements

Provide a single local web app with these sections:

- **Create Episode** form
- **Progress / Status** panel
- **Research** tab
- **Script** tab
- **Audio** tab
- **Logs / Debug** tab

Keep the UI simple, clean, and functional.

---

## End-to-end workflow

Implement the pipeline as a durable state machine.

### Stage 0: Request intake

**Input**
- topic
- target_length_min default 8
- optional audience
- optional angle
- generation mode: `fast` or `quality`

**Output**
- `PodcastRequest`
- created job row in SQLite
- working directory for artifacts

### Stage 1: Research planning

**Agent:** `ResearchPlanner`

Responsibilities:
- interpret the topic
- identify 4 to 6 subtopics, because the show is short
- define what Wikipedia grounding is needed
- define what YouTube perspectives are needed
- generate a research design
- generate diversified query sets
- define freshness expectations
- define evidence targets
- define an episode arc suitable for a short podcast

**Output:** `ResearchPlan`

#### Research plan must include
- topic normalization
- 4 to 6 subtopics
- core questions per subtopic
- query sets grouped by intent:
  - overview
  - definitions
  - history / timeline
  - how-it-works
  - case studies / examples
  - numbers / statistics
  - critiques / misconceptions
  - surprising angles
  - recent developments if relevant
- per-subtopic source goals:
  - Wikipedia anchors
  - YouTube evidence targets
- freshness policy
- high-level episode arc
- topic-feasibility signal

### Stage 2: Plan evaluation

**Agent:** `OrchestratorEvaluator`

Evaluate the `ResearchPlan` with both:
- rule checks
- LLM JSON evaluation

**Pass conditions**
- subtopics are non-overlapping
- the topic is likely coverable within the allowed source universe
- there is at least one novelty or surprise angle
- there is enough material for a short but meaningful episode
- freshness-sensitive topics explicitly ask for recent YouTube videos and current Wikipedia revisions

If failed:
- planner gets structured retry instructions
- max 2 retries for this stage

### Stage 3: Source discovery and retrieval loop

**Agent:** `ResearchExecutor`

Run up to **2 retrieval loops** by default. A third loop is allowed only when the evaluator says the topic is close but still under-supported.

Each loop does:

#### 3A. Wikipedia discovery
- search English Wikipedia for candidate pages
- resolve disambiguation when needed
- pick canonical pages
- capture:
  - title
  - URL
  - page id if available
  - revision id
  - last revised timestamp
  - lead summary
  - relevant sections
- clean and chunk text
- generate a per-page summary

#### 3B. YouTube discovery
- search YouTube using `yt-dlp` search mode or an equivalent direct YouTube metadata path with no API key
- gather candidate videos per subtopic and query intent
- normalize by video id and channel id

#### 3C. YouTube ranking and filtering
Rank results using:
- transcript availability
- title relevance
- channel quality heuristics
- duration suitability
- likely explanatory richness
- recency when needed
- channel diversity

Heuristics:
- reject Shorts by default
- prefer videos roughly 4 to 45 minutes unless the topic strongly benefits from another range
- cap early selection to **max 2 videos per channel**
- prefer official institutions, lectures, documentaries, and strong educational explainers
- deprioritize clickbait, low-information commentary, reaction videos, and content with poor or missing transcripts

#### 3D. Transcript acquisition
For each selected video:

1. try manually created English transcript
2. try generated English transcript
3. try a transcript that can be translated to English
4. try subtitle fallback through `yt-dlp`
5. if no usable transcript is available, mark the video as **non-evidence-grade** and exclude it from the verified corpus

Store:
- video id
- URL
- title
- channel
- upload date
- duration
- description
- chapters if available
- transcript segments
- transcript quality marker

#### 3E. Synthesis
Create:
- per-source summary
- per-subtopic synthesis
- short research brief for the UI

#### 3F. Gap analysis
Identify:
- uncovered subtopics
- weakly supported claims
- missing numbers/examples
- insufficient novelty
- freshness gaps
- over-reliance on one YouTube channel
- lack of Wikipedia anchors

#### 3G. Retrieval decision
The Orchestrator decides whether to:
- stop retrieval
- run one more retrieval loop with follow-up queries
- fail early for insufficient source coverage

### Default research targets

Before moving on, aim for:

- at least **2 useful Wikipedia pages**
- at least **4 usable YouTube videos**
- at least **3 distinct YouTube channels**
- every major subtopic anchored by Wikipedia or two independent YouTube sources
- every key claim intended for the episode either:
  - has a Wikipedia anchor and at least one supporting YouTube source, or
  - has support from at least two independent YouTube channels

These are targets, not absolute blockers. If the topic is niche, the system may proceed conservatively, but it must flag low-confidence areas.

### Stage 4: Research evaluation

**Agent:** `OrchestratorEvaluator`

Evaluate:
- coverage
- novelty
- factual adequacy
- source diversity
- freshness fit
- contradictions
- whether the source-limited corpus is actually enough

Return JSON like:

```json
{
  "pass": true,
  "score": 88,
  "missing_subtopics": [],
  "weak_claims": [],
  "retry_queries": [],
  "notes": "Coverage is sufficient for an 8 minute episode."
}
```

If failed and loop count allows:
- run another retrieval cycle

If failed after max loops:
- continue only if the system can still produce a safe, clearly sourced, thinner episode
- otherwise fail gracefully with a clear insufficiency message

### Stage 5: Evidence verification

**Agent:** `EvidenceVerifier`

Create an internal evidence map.

For each planned episode point / claim:
- attach source ids
- attach confidence
- identify contradictions
- identify unsupported claims
- recommend removal or reframing when evidence is weak

**Output:** `VerifiedResearch`

This stage is mandatory.

#### Evidence rules

A claim may be:

- `supported`
- `weak`
- `unsupported`

Use this standard:

- **supported**
  - Wikipedia anchor plus at least one relevant YouTube source, or
  - at least two relevant YouTube sources from different channels, or
  - Wikipedia alone for simple definitional or uncontroversial baseline facts
- **weak**
  - only one YouTube source, or
  - Wikipedia alone for a causal or interpretive claim
- **unsupported**
  - no usable source support inside the allowed corpus

Unsupported claims must be removed before scripting.

### Stage 6: Episode outline

**Agent:** `ScriptWriter`

First create an outline with time budgets before writing the full script.

Outline must include:
- cold open / hook
- setup / context
- deep dive 1
- deep dive 2
- surprise or misconception turn
- why it matters
- concise wrap-up

#### Time budget target

For an 8-minute default episode, target something like:

- Hook: 0.5 to 0.75 min
- Setup: 1.0 to 1.5 min
- Deep dive 1: 2.0 to 2.5 min
- Deep dive 2: 2.0 to 2.5 min
- Surprise / critique / misconception: 1.0 to 1.5 min
- Wrap-up: 0.5 to 0.75 min

Scale proportionally for 6 to 10 minute targets, but never exceed the hard cap.

### Stage 7: Script draft

**Agent:** `ScriptWriter`

Create the first full script draft as a structured list of turns.

#### Host roles
- **Host A:** curious, lively, warm, checks understanding, reacts naturally
- **Host B:** knowledgeable, articulate, grounded, occasionally playful

#### Script style rules
- smart and engaging, not cheesy
- humor should be light and natural
- clear curiosity arc
- progressive “wait, really?” energy
- speakable language, not essay language
- short to medium turn lengths
- include natural verbal reactions
- include pauses, hesitations, quick confirmations, and micro-surprise moments
- avoid long monologues
- avoid unsupported claims

#### Target script shape
- roughly **55 to 90 turns** total
- speaker balance around **45/55 to 55/45**
- the curious host should participate throughout

#### Duration target
The script stage should target:
- estimated duration between **7 and 9.5 minutes**
- actual audio goal between **6.5 and 10 minutes**
- hard upper bound after finalization: **10 minutes**

#### Script data format
Produce both:

1. a human-readable markdown version
2. a structured JSON representation

Each turn should look like:

```json
{
  "turn_id": 12,
  "speaker": "host_a",
  "role": "curious",
  "emotion": "surprised",
  "pause_before_ms": 200,
  "pause_after_ms": 300,
  "speaking_rate": 1.0,
  "text": "Wait. So the whole system worked because someone standardized the box size?",
  "estimated_seconds": 4.2,
  "source_refs": ["src_04", "src_11"]
}
```

### Stage 8: Script evaluation

**Agent:** `OrchestratorEvaluator`

Evaluate for:
- evidence support
- coherence
- pacing
- tone
- host-role fidelity
- TTS friendliness
- estimated duration
- over-length risk

If failed:
- return structured revision guidance
- retry up to 2 times

### Stage 9: Dialogue polish

**Agent:** `DialogueEditor`

This stage improves performance quality for audio.

Responsibilities:
- tighten or expand turns to hit duration target
- smooth transitions
- increase naturalness
- add interruptions where helpful
- add quick confirmations and reactions
- soften overly dense lines
- add pause metadata
- maintain factual support
- make the voice pair pleasant to listen to in audio form

Rules:
- no new unsupported facts
- no fake citations
- do not turn the show into improv chaos
- preserve the curiosity-to-explanation dynamic

### Stage 10: Dialogue evaluation

**Agent:** `OrchestratorEvaluator`

Must pass:
- estimated duration in range
- two hosts are distinct in behavior
- script remains source-grounded
- speech lines are synthesizable
- pause metadata is present and sane
- total estimated length remains under the cap

### Stage 11: TTS rendering

**Agent:** `TTSDirector`

Use the structured script to produce audio.

#### TTS requirements
- default provider: `QwenTTSMLXProvider`
- fallback provider: `KokoroMLXProvider`
- render each turn separately
- insert configured silence gaps between turns
- cache turn-level renders by hash
- stitch all segments into final wav and mp3
- produce subtitle transcript `.srt`

#### Voice requirements
- one default male voice profile
- one default female voice profile
- both should be natural, calm, and complementary
- expose voice config in settings or `.env`
- voice selection must be overrideable
- default pair must be validated with a short preview phrase

#### Speech behavior
The renderer must support these metadata inputs even if the provider cannot natively consume all of them:
- speaker
- emotion
- speaking rate
- pause before
- pause after

If the provider cannot directly consume emotion, approximate it through:
- punctuation
- rate
- phrase shaping already done in the script
- provider-specific style instruction fields when available

### Stage 12: Audio QA and finalization

Do deterministic checks:
- all segments exist
- total duration in range
- no empty segments
- no missing speakers
- final audio file playable
- subtitle file generated
- artifacts manifest written

If final duration exceeds the hard cap:
- run one trim / tighten retry through the dialogue editor and rerender only affected turns
- do not use brute-force time stretching as the primary fix

Optional nice-to-have if time remains:
- local ASR spot check on a short portion of the output

Do not make ASR QA part of the critical path.

---

## Orchestrator / evaluation design

The Orchestrator is not a chat bot. It is a workflow controller.

### Responsibilities

- call each stage in order
- validate typed outputs
- run stage evaluation
- decide retry, continue, or fail-soft
- keep a job log
- save stage artifacts
- preserve provenance from topic to final audio

### Stage evaluation design

Each stage must have:
- deterministic checks
- LLM JSON evaluation prompt
- retry budget
- structured feedback for the prior stage

### Retry policy

Default retry budgets:
- plan stage: 2
- retrieval stage: 2 loops by default, 3 only if clearly justified
- script stage: 2
- dialogue polish stage: 2
- TTS turn render: 2 per failed turn
- over-length trim retry: 1

### Fail-soft principle

If the system cannot reach ideal quality but has enough material to proceed safely:
- proceed conservatively
- surface warnings in the UI
- avoid unsupported claims
- prefer a slightly thinner episode over a fabricated one

If the allowed source universe is not sufficient:
- fail clearly
- preserve artifacts
- do not bluff

---

## Repository structure

Use this as the target repo layout.

```text
podcast-studio/
  AGENTS.md
  README.md
  docs/
    decisions.md
    architecture.md
    model-selection.md
    research-source-policy.md
    test-and-acceptance.md
    changes-from-original.md
    references.md
  .agent/
    PLANS.md
    execplan-podcast-studio.md
  app/
    main.py
    api/
      routes_health.py
      routes_jobs.py
      routes_artifacts.py
    core/
      settings.py
      logging.py
      paths.py
    db/
      models.py
      session.py
      migrations.py
    schemas/
      request.py
      research.py
      script.py
      audio.py
      evals.py
      job.py
    services/
      llm/
        base.py
        mlx_text_provider.py
      orchestrator/
        pipeline.py
        stages.py
        evaluator.py
        state_machine.py
      sources/
        youtube_search.py
        youtube_metadata.py
        youtube_transcripts.py
        wikipedia_action_client.py
        wikipedia_rest_client.py
        wikipedia_parser.py
      research/
        planner.py
        executor.py
        summarizer.py
        verifier.py
        citations.py
        retrieval.py
      script/
        outline.py
        writer.py
        editor.py
        duration.py
      tts/
        base.py
        qwen_tts_mlx_provider.py
        kokoro_mlx_provider.py
        stitcher.py
        subtitles.py
      artifacts/
        manifest.py
        exporter.py
    prompts/
      planner.md
      evaluator_plan.md
      evaluator_research.md
      verifier.md
      outline.md
      script_writer.md
      dialogue_editor.md
    templates/
      index.html
      job.html
    static/
      app.css
      app.js
  scripts/
    bootstrap_mac.sh
    run_dev.sh
    smoke_generate.sh
  tests/
    unit/
    integration/
    e2e/
    fixtures/
  data/
    .gitkeep
  outputs/
    .gitkeep
  pyproject.toml
  Makefile
```

If you need to simplify, preserve the same logical boundaries.

---

## Data model requirements

Use Pydantic models for stage I/O.

### Core entities

#### `PodcastRequest`
Fields:
- `job_id`
- `topic`
- `target_length_min`
- `audience`
- `angle`
- `mode` (`fast` or `quality`)
- `language`
- `created_at`

#### `ResearchPlan`
Fields:
- `topic_normalized`
- `subtopics[]`
- `core_questions[]`
- `query_sets[]`
- `freshness_policy`
- `source_targets`
- `episode_arc`
- `topic_feasibility`

#### `SourceDocument`
Fields:
- `source_id`
- `platform` (`youtube` or `wikipedia`)
- `url`
- `title`
- `source_kind`
- `retrieved_at`
- `content_hash`
- `text_path`
- `summary`
- `quality_score`
- `language`
- `last_updated_at`

Platform-specific optional fields:
- `video_id`
- `channel_name`
- `channel_id`
- `upload_date`
- `duration_seconds`
- `transcript_quality`
- `chapter_titles[]`
- `page_title`
- `page_id`
- `revision_id`
- `section_titles[]`

#### `EvidenceClaim`
Fields:
- `claim_id`
- `claim_text`
- `subtopic`
- `supporting_source_ids[]`
- `confidence`
- `contradictions[]`
- `status` (`supported`, `weak`, `unsupported`)
- `support_reason`

#### `EpisodeOutline`
Fields:
- `segments[]`
- `estimated_minutes_total`
- `hook`
- `surprise_moment`
- `wrap_up`

#### `ScriptTurn`
Fields:
- `turn_id`
- `speaker`
- `role`
- `emotion`
- `pause_before_ms`
- `pause_after_ms`
- `speaking_rate`
- `text`
- `estimated_seconds`
- `source_refs[]`

#### `AudioSegment`
Fields:
- `segment_id`
- `turn_id`
- `speaker`
- `voice_id`
- `wav_path`
- `duration_seconds`

#### `ArtifactsManifest`
Fields:
- `job_id`
- `request_path`
- `research_plan_path`
- `research_report_path`
- `sources_json_path`
- `script_md_path`
- `script_json_path`
- `final_wav_path`
- `final_mp3_path`
- `srt_path`
- `logs_path`

---

## Retrieval strategy for scripting and verification

Do not dump the entire corpus into one giant prompt.

Implement **hierarchical summarization**:

1. per-source summary
2. per-subtopic synthesis
3. evidence claim map
4. outline from verified syntheses
5. script from outline + evidence references

For internal retrieval, use:
- SQLite FTS5 over cleaned source text and summaries
- source-id-based references
- chunk selection based on subtopic and claim relevance

That is enough for this corpus and much lighter than embedding-heavy designs.

---

## Prompt design requirements

Store prompts as editable markdown files in `app/prompts/`.

### Prompting principles

- deterministic tasks use low temperature
- creative tasks use moderately higher temperature
- all evaluator prompts return strict JSON
- no prompt may ask the model to invent sources
- all prompts must remind the model that unsupported claims must be removed or softened
- all prompts must remind the model that **sources are limited to YouTube and Wikipedia only**

### Recommended temperatures

- Planner: `0.2`
- Evaluator / Verifier: `0.1` to `0.2`
- Research synthesis: `0.3`
- Script writer: `0.7`
- Dialogue editor: `0.6`

### Planner prompt must explicitly request
- subtopics
- query plans
- Wikipedia anchor needs
- YouTube evidence needs
- freshness rules
- novelty hooks
- episode arc

### Verifier prompt must explicitly request
- supported vs weak vs unsupported claims
- contradiction detection
- removal suggestions for weak claims
- overclaiming detection

### Script writer prompt must explicitly request
- two-host dynamic
- curiosity arc
- progressive suspense
- light humor
- natural pauses and reactions
- source-backed content only
- short-episode discipline

### Dialogue editor prompt must explicitly request
- TTS-friendliness
- natural turn-taking
- reduced stiffness
- preserved factual support
- hard respect for the runtime cap

---

## TTS provider interface

Implement a provider interface like:

```python
class TTSProvider(Protocol):
    def list_voice_options(self) -> list[VoiceInfo]: ...
    def synthesize_turn(self, turn: ScriptTurn, voice_id: str, out_path: Path) -> AudioSegment: ...
    def healthcheck(self) -> ProviderHealth: ...
```

### Required providers

#### `QwenTTSMLXProvider`
This is the default quality provider.

Requirements:
- local-only
- MLX-based
- no cloud calls
- supports two stable English voice personas
- supports one male and one female default profile
- turn-by-turn synthesis
- good enough quality for the main path

Implementation note:
- It is acceptable to use a stable **voice description** or **voice profile config** rather than a user-facing cloning workflow.
- Keep the voice persona design deterministic and stored in config.

#### `KokoroMLXProvider`
This is the fast / fallback provider.

Requirements:
- local-only
- no cloud calls
- simple dependency surface
- turn-by-turn synthesis
- validated male/female pair

### Audio stitching requirements

Use ffmpeg via subprocess to:
- join turn wav files in order
- insert silence clips
- normalize output level lightly
- produce `final.wav` and `final.mp3`
- preserve segment timing for subtitle output

---

## UI and API requirements

### Web UI

Build a local web interface served by FastAPI.

#### Main page
Fields:
- Topic
- Audience (optional)
- Angle (optional)
- Target length
- Mode: quality / fast
- Generate button

#### Job page
Show:
- stage progress
- current status
- research summary
- source list with platform tags
- script editor textarea or structured view
- audio player
- rerender button
- artifact download links

Use simple polling or SSE. Polling is acceptable for MVP.

### API endpoints

At minimum implement:

- `GET /health`
- `POST /api/jobs`
- `GET /api/jobs/{job_id}`
- `GET /api/jobs/{job_id}/research`
- `GET /api/jobs/{job_id}/sources`
- `GET /api/jobs/{job_id}/script`
- `PUT /api/jobs/{job_id}/script`
- `POST /api/jobs/{job_id}/rerender`
- `GET /api/jobs/{job_id}/artifacts`
- `GET /audio/{job_id}/final.mp3`

### CLI

Provide a Typer-based CLI.

Example commands:

```bash
python -m app.main serve
python -m app.main generate "How container shipping changed global trade"
python -m app.main rerender <job_id>
python -m app.main healthcheck
```

The CLI should reuse the same underlying services as the web app.

---

## Local runtime and installation requirements

### Assumptions

The target user can install:
- Homebrew
- Python 3.11+
- ffmpeg

Do not require more than that for the happy path.

### Bootstrap script

Create `scripts/bootstrap_mac.sh` that:

1. checks for macOS + Apple Silicon
2. checks/install hints for Homebrew, Python, and ffmpeg
3. creates a Python virtual environment
4. installs Python dependencies
5. installs Playwright browser binaries for e2e
6. verifies MLX availability
7. verifies `yt-dlp`
8. verifies `youtube-transcript-api`
9. optionally pre-downloads the quality and fast text models
10. optionally pre-downloads the quality TTS model
11. verifies the fallback TTS path

The script may prompt only for OS-level install steps when strictly necessary.

### Startup command

Create `scripts/run_dev.sh` that:
- loads env
- ensures local dependencies are reachable
- starts the FastAPI app

### Default local port

Use:
- app: `localhost:47173`

Everything else should be in-process unless a library itself does internal work.

---

## Configuration requirements

Use `.env` and `app/core/settings.py`.

Required config keys:

```env
APP_ENV=development
APP_PORT=47173

TEXT_RUNTIME=mlx
TEXT_MODEL_QUALITY=mlx-community/Qwen3.5-27B-4bit
TEXT_MODEL_FAST=mlx-community/Qwen3.5-9B-4bit
DEFAULT_MODE=quality

DEFAULT_TARGET_LENGTH_MIN=8
MIN_TARGET_LENGTH_MIN=6
MAX_TARGET_LENGTH_MIN=10

WIKIPEDIA_ACTION_API=https://en.wikipedia.org/w/api.php
WIKIPEDIA_REST_API=https://en.wikipedia.org/w/rest.php/v1

YOUTUBE_MAX_RESULTS_PER_QUERY=8
RESEARCH_MAX_LOOPS=2

TTS_PROVIDER=qwen3_tts_mlx
QWEN_TTS_MODEL=mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-4bit
ENABLE_KOKORO_FALLBACK=true

OUTPUT_DIR=outputs
DATA_DIR=data
```

Optional config keys:

```env
ENABLE_FIXTURE_MODE=false
ENABLE_AUDIO_QA=false

HOST_A_VOICE_DESC=Warm, thoughtful English male podcast host with a calm mid-low pitch and natural conversational cadence.
HOST_B_VOICE_DESC=Clear, friendly English female podcast host with a warm tone, crisp diction, and natural curiosity.
```

---

## Performance and stability requirements

The system must be designed for smooth operation on M1 Pro 32 GB.

### Stability rules

- only **one large text inference at a time**
- do not keep text and TTS quality models loaded together unless profiling shows it is safe
- cache aggressively
- save stage outputs to disk immediately
- do not lose work on a mid-pipeline failure
- do not use transcript-less YouTube videos as evidence-grade sources in MVP

### Context discipline

Keep prompts compact and staged.
Do not send full raw transcripts and article bodies into one generation call.

### Rerender speed

When the user edits the script:
- do not rerun research by default
- do not rerun unchanged TTS lines
- rerender only changed turns and restitch final audio

---

## Logging and observability

Must implement:
- structured job logs
- stage timing
- retry counts
- saved evaluator outputs
- clear error messages

Store logs per job under `outputs/<job_id>/logs/`.

---

## Testing requirements

Codex must leave behind a repo that can verify itself.

### Tooling

Use:
- `pytest`
- `pytest-asyncio` if needed
- `ruff`
- `mypy` if practical
- `Playwright` for UI e2e

### Verification strategy

Use two lanes:

#### Lane A: fixture mode
This is the default automated verification lane.
Use mocked or canned:
- Wikipedia responses
- YouTube metadata
- YouTube transcripts
- text model outputs
- TTS provider outputs

This lane must be fast and reliable.

#### Lane B: live smoke path
This is manually runnable on the target machine.
It may use real local models and real source retrieval.
Do not make it part of the default quick test suite.

### Unit tests
Cover:
- duration estimator
- source ranking heuristics
- plan schema validation
- evidence schema validation
- script serialization
- cache key generation
- audio manifest generation
- transcript filtering logic
- topic-feasibility logic

### Integration tests
Mock:
- MLX text provider responses
- Wikipedia responses
- YouTube metadata responses
- transcript responses
- TTS provider responses

Verify:
- end-to-end pipeline behavior with fixtures
- retry behavior
- fail-soft behavior
- insufficient-source behavior
- stage artifact creation
- rerender reuse of unchanged audio

### End-to-end tests
Using Playwright:
- load app
- submit a job with fixture mode
- observe progress
- open sources tab
- open script tab
- confirm audio element presence

### Live smoke test

Add a manually runnable smoke script:

```bash
./scripts/smoke_generate.sh "How container shipping changed global trade"
```

Smoke test should:
- create a real episode using the local stack
- save outputs
- assert final artifacts exist
- print artifact paths

Do not run live model / live source tests in the default fast suite.

---

## Acceptance criteria

The build is done only if all of these are true.

1. A developer on an Apple Silicon Mac can bootstrap the project with the provided script and documented prerequisites.
2. The app starts locally and is reachable in a browser.
3. A user can enter a topic and generate a podcast episode without paid APIs.
4. The system uses **YouTube and Wikipedia only** for research.
5. The system clearly shows visible sources and evidence provenance.
6. The Orchestrator evaluates every major stage and can trigger retries.
7. The system fails clearly when the allowed source universe is insufficient.
8. The script is two-host, curiosity-driven, and source-backed.
9. The script can be inspected and edited before rerender.
10. The audio is rendered in two distinct voices, one male and one female.
11. The final audio stays below the 10-minute cap.
12. Intermediate and final artifacts are saved to disk.
13. Rerendering after a script edit reuses unchanged audio segments.
14. The repo contains tests and they pass in fixture mode.
15. The repo contains a clear README.
16. The repo contains a small `AGENTS.md` and a plan document.
17. The repo does not depend on paid APIs or cloud-only services.
18. The default quality mode is realistic for M1 Pro 32 GB when models are used sequentially.
19. The fast mode remains available as a lower-friction fallback.

---

## Non-goals

Do not spend time building these unless all core requirements are complete.

- user auth
- multi-user accounts
- uploads as source material
- browser-wide search
- generic crawling
- long-running background queue infra
- advanced voice cloning UX
- multilingual UI
- 3+ speakers
- episode artwork
- social sharing
- notebook/chat mode
- mobile app

---

## Nice-to-haves after the core path is complete

Only do these after the acceptance criteria pass.

- richer inline citation viewer in the script UI
- configurable host persona presets
- optional local ASR QA
- topic templates
- voice preview page
- channel quality allowlist file
- optional multilingual expansion, but only after the English path is solid

---

## Recommended implementation sequence

Use this order.

1. scaffold repo and config
2. implement SQLite models and artifact paths
3. implement the MLX text provider abstraction
4. implement Wikipedia clients
5. implement YouTube search + transcript acquisition
6. implement typed schemas
7. implement planner and evaluator
8. implement research executor and verifier
9. implement outline and script writer
10. implement dialogue editor
11. implement Qwen TTS MLX provider
12. implement Kokoro fallback provider
13. implement audio stitcher and subtitles
14. implement orchestrator pipeline
15. implement FastAPI routes and HTML UI
16. implement fixture tests
17. implement bootstrap and smoke scripts
18. run full verification

---

## Minimal `AGENTS.md` content to create

Create a small root `AGENTS.md` with roughly this shape:

```md
# Repo guidance

## Build and test
- Bootstrap: `./scripts/bootstrap_mac.sh`
- Run app: `./scripts/run_dev.sh`
- Lint: `ruff check . && ruff format --check .`
- Tests: `pytest -q`
- E2E: `pytest tests/e2e -q`

## Planning
- For any non-trivial feature or refactor, use `.agent/PLANS.md` and keep the execution plan current.

## Conventions
- Keep the repo Python-first.
- Prefer typed Pydantic models for stage I/O.
- Keep the core pipeline local-first and inspectable.
- Research may use only YouTube and Wikipedia.
- Do not add paid APIs or broad web crawling.
```

Keep it small.

---

## Ready-to-copy initial prompt for Codex

Paste this into Codex after placing this file in the repo root:

```text
Read `README.md`, `AGENTS.md`, `.agent/PLANS.md`, `.agent/execplan-podcast-studio.md`, and `CODEX_Podcast_Studio_One_Shot_Requirements.md` fully.

Treat `CODEX_Podcast_Studio_One_Shot_Requirements.md` as the build spec.

Then do the following end to end without asking follow-up questions:

1. Create a minimal root `AGENTS.md` with durable repo rules and commands.
2. Create `.agent/PLANS.md` and an execution plan for this project.
3. Scaffold the repository.
4. Implement the local podcast studio exactly as specified.
5. Keep the stack Python-first and local-first.
6. Keep research restricted to YouTube and Wikipedia only.
7. Use MLX-first text generation with `mlx-community/Qwen3.5-27B-4bit` as the quality default and `mlx-community/Qwen3.5-9B-4bit` as the fast fallback.
8. Use the Qwen3-TTS 1.7B MLX family as the default quality TTS path and Kokoro as the fast fallback.
9. Add tests, linting, bootstrap scripts, and a live smoke script.
10. Run verification commands and fix issues until the repo is in a clean runnable state.
11. Update the plan and docs as you go.
12. End by summarizing what was built, what commands to run, what models are expected, and where the artifacts are.
```

---

## Source grounding to keep in docs

Leave the supporting references in `docs/references.md`. That doc should include at least:

- OpenAI Codex prompting
- OpenAI AGENTS.md guidance
- OpenAI PLANS.md / exec-plan guidance
- MLX
- MLX-LM
- Qwen3.5 Apple Silicon / MLX docs
- Qwen3-TTS docs and model cards
- MLX-Audio
- Kokoro MLX
- yt-dlp
- youtube-transcript-api
- MediaWiki Action API
- MediaWiki REST API
- MediaWiki Core REST deprecation note

---

## Final design summary

Build a **single local application** with:

- a **custom orchestrated workflow**, not a generic agent framework
- **YouTube and Wikipedia only** as the allowed research sources
- **MLX-first text generation** using Qwen3.5 27B in quality mode and 9B in fast mode
- **Qwen3-TTS 1.7B MLX** as the quality TTS path
- **Kokoro** as the fast / fallback TTS path
- **FastAPI + simple server-rendered UI**
- **SQLite + filesystem artifacts + FTS5**
- **strict stage evals** so the system corrects itself before moving forward
- **fixture mode** so Codex can verify the repo without depending on giant live-model runs every time

That is the right balance for a high-quality, narrow, realistic one-shot build on an M1 Pro with 32 GB RAM.
