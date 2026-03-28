Read `README.md`, `AGENTS.md`, `.agent/PLANS.md`, `.agent/execplan-podcast-studio.md`, and `CODEX_Podcast_Studio_One_Shot_Requirements.md` fully.

Treat `CODEX_Podcast_Studio_One_Shot_Requirements.md` as the source of truth.

Then implement the project end to end without asking follow-up questions.

## Non-negotiable build rules

1. Keep the stack Python-first and local-first.
2. Keep research restricted to **YouTube and Wikipedia only**.
3. Do **not** add SearXNG, Crawl4AI, Playwright crawling, Docker services, or broad web search.
4. Use an **MLX-first** text runtime.
5. Use **`mlx-community/Qwen3.5-27B-4bit`** as the default quality text model.
6. Use **`mlx-community/Qwen3.5-9B-4bit`** as the fast fallback text model.
7. Use the **Qwen3-TTS 1.7B MLX path** as the default quality TTS path, with Kokoro as the fast fallback.
8. Keep the podcast target below **10 minutes total runtime**.
9. Preserve stage artifacts and visible sources.
10. Build fixture mode so you can verify most of the repo without downloading giant models during every test run.

## What to create

1. A minimal root `AGENTS.md`
2. `.agent/PLANS.md`
3. `.agent/execplan-podcast-studio.md`
4. The repo scaffold
5. The research pipeline
6. The verifier and evidence map
7. The outline, script, and dialogue editor
8. The TTS pipeline
9. The FastAPI UI and CLI
10. Tests, linting, bootstrap scripts, and a live smoke script

## Implementation behavior

- Prefer clear, typed, testable modules.
- Prefer a custom typed state machine over a framework-heavy agent stack.
- Prefer reliability over cleverness.
- If a feature becomes brittle, simplify it instead of widening scope.
- Do not leave critical-path TODOs.
- Keep `docs/decisions.md` current when the implementation makes a grounded tradeoff.

## Verification before stopping

Run the verification commands from the spec and fix failures before finishing.

End by summarizing:
- what you built
- what commands to run
- which models are expected
- where the artifacts are written
