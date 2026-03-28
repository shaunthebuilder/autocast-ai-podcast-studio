# Product Requirements Document

## Product Summary

AutoCast: AI Podcast Studio is a local-first production system for creating short, research-backed, two-host podcast episodes on Apple Silicon Macs. It is designed for a careful operator who wants a compact editorial workflow, visible provenance, and audio that feels intentional rather than auto-generated sludge.

The product takes a topic, builds a research case around it, writes a paced dialogue, renders it through two certified voice personas, and preserves the full trail of evidence and artifacts along the way.

## The Problem

Most AI audio tools fail in one of four ways:

- they hide the research and provenance
- they overpromise platform support they do not actually deliver
- they treat voice identity as a throwaway preset instead of a governed asset
- they optimize for quantity when the operator actually needs trust

AutoCast exists to make a different bargain. It does fewer things, but it tries to do them honestly:

- local-first instead of cloud-dependent
- inspectable instead of opaque
- short-form instead of endless
- deliberate instead of frictionless

## Product Vision

Help a user turn a topic into a sharp, well-grounded mini-episode that sounds like a produced conversation rather than a stitched transcript dump.

The emotional target is not “wow, it made content fast.” The emotional target is “I can see how this episode was built, I trust the provenance trail, and I know exactly where I would intervene if I wanted to improve it.”

## Target Users

### Primary user

A technically comfortable solo operator, creator, researcher, strategist, educator, or studio-minded tinkerer who wants:

- local control
- reproducible outputs
- source visibility
- reusable voice personas
- artifact-level debugging

### Secondary user

A builder or evaluator who wants to inspect how a local AI podcast pipeline works end to end without involving paid APIs or hosted orchestration.

## Jobs To Be Done

When I have a topic worth explaining or debating, I want to generate a short two-host episode with real source support, so I can review, refine, and publish something that sounds structured and intentional.

When I create or manage voice personas, I want the system to treat those personas as governed production assets, so I am not casually mixing identity-sensitive audio with an untraceable workflow.

When a topic is weak or under-supported, I want the product to fail honestly and preserve the evidence trail, so I can understand why it stopped instead of being handed synthetic nonsense.

## Core Product Experience

### 1. Topic intake

The user provides:

- a topic
- an optional audience
- an optional angle
- a target runtime
- a render mode
- two persona selections

The product should feel like a studio console, not a generic chatbot prompt box.

### 2. Research planning

The system turns the topic into a focused research plan that identifies:

- the key questions
- the likely source lanes
- the central tension or debate structure
- the claims that must be supported before writing

### 3. Evidence gathering and verification

The system pulls material from the curated source stack, cleans it, groups it, and builds a dossier that distinguishes:

- reliable factual support
- attributed viewpoints and interpretations
- contradictions or tensions worth surfacing
- advisory gaps that should be shown as warnings rather than hidden

### 4. Script creation

The system produces:

- an outline
- a draft conversation
- a polished two-host dialogue
- duration-aware turns

The tone target is smart, warm, vivid, and compact, not overacted.

### 5. Persona-driven rendering

The user works with reusable certified personas instead of ephemeral preset voices. That matters because the product is not just producing audio. It is managing repeatable vocal identities with visible provenance, preview paths, certification status, and render history.

### 6. Reviewable output

Every meaningful step leaves behind something the user can inspect:

- request payloads
- research artifacts
- coverage and evidence diagnostics
- script files
- audio outputs
- manifests and logs

## Functional Requirements

### Content generation

- Generate a two-host episode with a target runtime between 6 and 10 minutes.
- Support both a quality mode and a faster local mode.
- Preserve stage outputs and surface warnings instead of masking them.
- Allow light script edits and rerenders without discarding all prior work.

### Research

- Use a curated, bounded source stack rather than uncontrolled broad crawling.
- Show source families and evidence quality clearly enough for a user to inspect.
- Refuse to fabricate confidence when the topic is weakly supported.

### Persona workflow

- Support persona creation from uploaded audio or YouTube-linked audio.
- Certify personas before they can be relied on for generation.
- Require two distinct certified personas for a real episode.
- Support previewing and reusing personas across jobs.

### Verification and reliability

- Provide a fast automated lane for fixtures and tests.
- Provide a live smoke path for real hardware.
- Provide a stricter live verification suite for release confidence.

## Non-Goals

AutoCast is not trying to be:

- a full DAW
- a consumer mobile app
- a hosted SaaS platform
- a broad web crawler
- an unrestricted voice cloning toy
- a background-queue microservice platform
- a one-click mass-content machine

## Responsible-AI Requirements

This product must be stern where many AI tools are vague.

- The README and key docs must warn users about consent, publicity rights, impersonation, and deceptive use.
- The product should never be described as consequence-free because it runs locally.
- Public materials should explicitly tell users not to use the tool if they are unclear about the legal implications of voice use.
- The product should frame persona creation as a governed workflow, not a casual gimmick.

## UX Requirements

- One primary installer command.
- One primary run command.
- Clear first-run guidance.
- Visible readiness status.
- Simple UI over fancy UI complexity.
- Enough delight in the copy and presentation that the repo feels like a product, not just a lab notebook.

## Success Criteria

The launch is successful when a technically capable user can:

1. install the repo on a supported Mac without guessing hidden prerequisites
2. understand exactly what the product does and does not do
3. create personas lawfully and knowingly
4. run the app, inspect readiness, and understand why a fresh install might still need persona setup
5. verify the repo with documented commands
6. read the docs without hitting broken links, stale architecture claims, or contradictory product descriptions

## Product Tone

AutoCast should feel serious, sharp, and studio-minded. It can be enjoyable to read, but it should never sound careless about research quality, audio identity, or lawful use.
