# Prerequisites

AutoCast is intentionally narrow about what it supports. That is a feature, not a marketing problem. The project is built around a real local MLX workflow on Apple Silicon, so the prerequisites below are the ones that make that path honest and repeatable.

## Required Platform

| Requirement | Why AutoCast needs it | Notes |
| --- | --- | --- |
| macOS | The installer, scripts, and local runtime are built for macOS conventions. | The public release does not target Linux or Windows. |
| Apple Silicon (`arm64`) | The default text and audio stack depends on MLX, which is built around Apple Silicon acceleration. | Intel Macs are out of scope for this release. |
| Enough unified memory and disk | Large local models, preview clips, caches, and artifact exports take real space. | A machine in the M1 Pro / 32 GB class is the intended target. |

## Toolchain Requirements

| Requirement | Why AutoCast needs it | Notes |
| --- | --- | --- |
| Xcode Command Line Tools | Homebrew, Python native builds, and several local dependencies rely on Apple’s developer toolchain. | The installer prompts you to install it if it is missing. |
| Homebrew | AutoCast uses Homebrew to install and standardize system packages such as Python, Node, and ffmpeg. | The installer bootstraps Homebrew if needed. |
| Homebrew `python@3.13` | The live speech stack is currently pinned around Python 3.13 for the supported path. | This is the first-class runtime for the public release. |
| Node.js | `yt-dlp-ejs` uses a JavaScript runtime for remote component support during YouTube extraction. | Installed through Homebrew. |
| `ffmpeg` and `ffprobe` | Audio normalization, stitching, inspection, previews, and exports all depend on ffmpeg tooling. | Installed through Homebrew. |

## Python and Browser Dependencies

| Requirement | Why AutoCast needs it | Notes |
| --- | --- | --- |
| Project virtual environment | Keeps the repo’s Python dependencies isolated from the rest of the machine. | The installer creates `.venv` automatically. |
| `.[dev,live]` dependencies | Installs the FastAPI app, research stack, verification tools, and MLX runtime dependencies. | Installed by the installer. |
| `mlx-audio` | Drives the Chatterbox-backed local speech path. | Installed as a separate step to keep resolution predictable. |
| Playwright Chromium | Used by e2e verification and rendered-page extraction fallback paths. | Installed automatically during setup. |

## Network Expectations

AutoCast is local-first, not offline-first.

- You need network access during installation to fetch Homebrew packages, Python packages, and optional model downloads.
- You need network access during real research runs because the product queries Wikipedia, YouTube, web/news sources, and other curated source families.
- If you choose to preload models during install, the first run can download several large artifacts.

## Operational Prerequisites

These are not install blockers, but they are real requirements for useful output.

| Requirement | Why AutoCast needs it | Notes |
| --- | --- | --- |
| Two distinct certified personas | Episode generation requires one persona for each host slot. | A fresh install is not generation-ready until you certify them. |
| Lawful source audio | Persona creation can involve uploaded or YouTube-linked audio. | You must have the right and consent to use that audio. |
| A realistic topic | The system only works when the topic can be supported by the curated source stack. | Weak or under-supported topics should fail honestly. |

## Why The Setup Is Opinionated

AutoCast is trying to be dependable, not universal.

- A pinned platform means fewer mysterious failures.
- A known Python version means fewer runtime surprises in the audio stack.
- Explicit binary dependencies mean cleaner debugging.
- Certified personas mean the speech contract is visible and testable instead of hidden behind provider magic.

If you want a repo that claims to run everywhere and silently degrades when it cannot, this is not that repo.
