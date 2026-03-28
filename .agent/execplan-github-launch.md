# GitHub Launch Execution Plan

## Objective

Prepare AutoCast for a clean first public release as `shaunthebuilder/autocast-ai-podcast-studio` with:

- a canonical installer for macOS on Apple Silicon
- launch-ready documentation
- markdown QA automation
- cleaned repository contents
- initialized git history and published GitHub metadata

## Work Items

- [x] Audit the existing repo, scripts, docs, and publication constraints.
- [x] Add a canonical installer and keep `scripts/bootstrap_mac.sh` as a wrapper.
- [x] Tighten `.gitignore` and remove generated local artifacts before git init.
- [x] Rewrite `README.md` and add the new launch docs set.
- [x] Align existing supporting docs to the current product reality.
- [x] Add markdown QA automation and run release checks.
- [x] Initialize git, create the GitHub repo, push `main`, and verify metadata.

## Notes

- Public launch scope stays explicit: macOS on Apple Silicon, MLX-first, local-first.
- Responsible-use language must be prominent because persona creation can involve uploaded or linked audio.
- The installer must be honest about strict readiness requiring at least two certified personas.
- Verification completed with `scripts/check_docs.py`, `ruff check .`, `ruff format --check .`,
  `pytest -q`, and `pytest tests/e2e -q`.
