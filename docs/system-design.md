# System Design

AutoCast is a local production line. The system is designed to make every major step visible, typed, and reviewable rather than hiding the work behind one giant “generate” action.

## High-Level Flow

```mermaid
flowchart TD
    User["User Input\nTopic + audience + angle + 2 personas"] --> UI["FastAPI UI / Typer CLI"]
    UI --> Runtime["Runtime Assembly\nsettings + repositories + services"]
    Runtime --> Pipeline["Typed Podcast Pipeline"]

    Pipeline --> Intake["Request Intake"]
    Intake --> ResearchPlan["Topic Analysis + Research Plan"]
    ResearchPlan --> Retrieval["Curated Retrieval\nWikipedia + YouTube + web/news + official + analysis + social corroboration"]
    Retrieval --> Verify["Evidence Verification + Coverage Review"]
    Verify --> Outline["Outline Generation"]
    Outline --> Draft["Script Draft"]
    Draft --> Polish["Dialogue Polish + Duration Control"]
    Polish --> Render["Persona-Aware TTS Render"]
    Render --> Finalize["Artifact Finalization"]
    Finalize --> Outputs["Audio + subtitles + script + diagnostics + manifest"]

    Verify -->|insufficient support| Failure["Honest Failure\nwarnings + preserved artifacts"]
    Render --> Cache["Turn Audio Cache"]
    Cache --> Finalize
```

## Component View

```mermaid
flowchart LR
    subgraph Interfaces
        Web["FastAPI routes + templates"]
        CLI["Typer CLI"]
    end

    subgraph Core
        Settings["Pydantic Settings"]
        Runtime["Runtime Builder"]
        Runner["Job Runner"]
        Readiness["Readiness Service"]
    end

    subgraph Research
        Planner["Research Planner"]
        Executor["Research Executor"]
        Sources["Source Clients"]
        Verifier["Evidence Verifier"]
        Dossier["Coverage + Dossier Builder"]
    end

    subgraph Script
        Framer["Editorial Framer"]
        Outline["Outline Generator"]
        Writer["Script Writer"]
        Editor["Dialogue Editor"]
        Duration["Duration Estimator"]
    end

    subgraph Speech
        Personas["Persona Manager + Library"]
        TTS["Chatterbox Providers"]
        Stitcher["Audio Stitcher + Subtitles"]
    end

    subgraph Storage
        DB["SQLite"]
        Files["Filesystem Artifacts"]
    end

    Web --> Runtime
    CLI --> Runtime
    Settings --> Runtime
    Runtime --> Runner
    Runtime --> Readiness
    Runtime --> Planner
    Runtime --> Executor
    Runtime --> Verifier
    Runtime --> Framer
    Runtime --> Outline
    Runtime --> Writer
    Runtime --> Editor
    Runtime --> Duration
    Runtime --> Personas
    Runtime --> TTS
    Runtime --> Stitcher
    Runner --> DB
    Planner --> Sources
    Executor --> Sources
    Verifier --> Dossier
    Personas --> DB
    Personas --> Files
    TTS --> Files
    Stitcher --> Files
    Runtime --> DB
    Runtime --> Files
```

## Readiness and Verification Loops

```mermaid
flowchart TD
    Install["Installer"] --> Health["Healthcheck"]
    Health --> Binaries["Binary Checks"]
    Health --> Sources["Live Source Reachability"]
    Health --> Models["Model Load Probes"]
    Health --> Personas["Persona Readiness"]

    Personas -->|fewer than 2 certified| Degraded["Degraded but explainable state"]
    Personas -->|2 or more certified| Ready["Generation-ready state"]

    Ready --> Fixture["Fixture Tests"]
    Ready --> Smoke["Live Smoke Run"]
    Ready --> Suite["Live Verification Suite"]
```

## Storage Model

- SQLite stores job and persona metadata, operational state, and lightweight searchable records.
- The filesystem stores the heavy artifacts: research dumps, scripts, audio, subtitles, manifests, diagnostics, and logs.
- The split keeps local persistence portable while preserving enough structure for UI queries and rerender behavior.

## Key Design Principles

- One clear runtime assembly point.
- Typed contracts between stages.
- Honest failure behavior.
- Persona identity managed by the application, not delegated blindly to provider presets.
- Local artifacts preserved as first-class outputs.
