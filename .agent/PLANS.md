# Planning discipline

## Expectations

- Keep one execution plan for the current feature or build in `.agent/execplan-*.md`.
- Update the plan when the implementation sequence or scope meaningfully changes.
- Record grounded tradeoffs in `docs/decisions.md`.

## Execution style

- Prefer small, typed, inspectable modules.
- Keep the orchestrator explicit rather than framework-heavy.
- Preserve artifacts and warnings instead of masking partial failures.
- Treat fixture mode as a first-class verification lane, not an afterthought.
- When a fallback path exists, record that provenance explicitly and make regressions observable in tests and smoke checks.
