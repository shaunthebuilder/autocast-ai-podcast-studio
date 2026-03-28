# Model Selection

## Goal

Pick a model stack that feels credible on an Apple Silicon Mac, matches the current implementation, and keeps the repo support statement honest.

## Current Default Stack

### Quality mode

- Text: `mlx-community/Qwen3.5-27B-4bit`
- Speech: `mlx-community/chatterbox-fp16`

### Fast mode

- Text: `mlx-community/Qwen3.5-9B-4bit`
- Speech: `mlx-community/chatterbox-turbo-fp16`

## Why These Choices Fit AutoCast

### Text side

The product needs one strong model for planning, evidence synthesis, scripting, and polish, plus one lighter mode for faster local iteration. The two Qwen 3.5 MLX models provide a clean quality-versus-speed split without forcing the runtime into a model zoo.

### Speech side

The current speech contract is built around certified local personas and Chatterbox-backed rendering lanes. That makes the speech surface more consistent with the product’s actual UX than older preset-speaker or mixed-provider descriptions.

## Persona Requirement

The speech stack is not just a model choice. It is a product contract.

- The app requires two distinct certified personas for real generation.
- The persona identity is owned by the application layer.
- Preview and final renders stay aligned with the selected persona rather than depending on a loose provider preset list.

## Memory Discipline

The system is designed around sequential heavy-model use.

1. run the text-heavy planning and writing stages
2. release pressure where possible
3. render audio afterward

That is how the quality mode stays realistic on the target hardware.

## Legacy and Experimental Paths

The codebase still contains some legacy fields and compatibility hooks for older speech-model experiments. Those are implementation residue, not the public product story. The GitHub release should be read through the current defaults above.

## Bottom Line

AutoCast works best when it is opinionated:

- one strong quality text model
- one faster text mode
- one speech family for the public contract
- persona certification as part of readiness
