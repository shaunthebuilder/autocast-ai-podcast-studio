# Changes From The Original Plan

## Summary

AutoCast started from a narrower original spec, then evolved into the current release candidate. This document captures the important differences so readers do not confuse the historical spec with the product that is actually shipping.

## 1. Research scope became broader but still curated

### Original direction

- extremely narrow source universe
- fewer current-events and contradiction paths

### Current release

- curated multi-source research across Wikipedia, YouTube, reputable web/news, official material, expert analysis, and social corroboration
- clearer coverage review and evidence gating
- enough range to support richer short-form debate and explanation

## 2. The speech surface became persona-first

### Original direction

- more preset-style voice assumptions
- less product-level treatment of voice identity

### Current release

- reusable certified local personas
- persona creation from uploaded or YouTube-linked audio
- preview, certification, and selection as first-class product flows
- two certified personas required for real generation

## 3. The speech runtime settled on Chatterbox lanes

### Original direction

- earlier thinking around alternate TTS providers and fallback shapes

### Current release

- Chatterbox final for quality renders
- Chatterbox preview for the faster lane
- MLX-Audio-backed local rendering path

## 4. The product stayed local and explicit

### Original direction

- more room for heavier infrastructure or broader service ideas

### Current release

- no Docker on the critical path
- one Python-first app runtime
- SQLite plus filesystem artifacts
- explicit readiness and verification instead of magic setup claims

## 5. The public UX is stricter about lawful voice use

### Original direction

- less emphasis on launch-grade warnings

### Current release

- strong README and documentation warnings around consent, publicity rights, impersonation, and unlawful voice use
- clear statement that local generation does not remove legal risk

## 6. The repository is being packaged as a real public release

### Original direction

- implementation-focused internal build artifact

### Current release

- canonical installer
- launch-ready documentation set
- markdown QA automation
- cleaned repo hygiene for the first public push
