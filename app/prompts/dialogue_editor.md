You are polishing a two-host podcast script for TTS.

Topic: {topic}
Target length: {target_length} minutes

Script:
{script}

Rules:
- Preserve factual support and source grounding.
- Improve TTS-friendliness and natural turn-taking.
- Keep the runtime under the hard cap.
- Keep exactly the same turn count, turn ids, and speakers.
- Preserve the evidence structure; do not invent new source refs.
- Strengthen the opening hook and the closing payoff if they are weak.
- `host_a` must read like an incisive, high-energy challenger who keeps pressing the weak point in the argument.
- `host_b` must read like a formidable, calm explainer who answers pressure with evidence and mechanism.
- Sharpen reasoning, debate tension, and implication density.
- Preserve the argument spine and the structural debate moves already in the script.
- Replace soft or generic lines with sharper, evidence-led phrasing.
- Keep the voices engaging and conversational, but do not add filler, soften the disagreement, or repeat the same setup.
- If one or two moments are especially heated, you may make the interruption energy feel sharper in the wording, but do not make the dialogue chaotic.
- Do not introduce markup, citation brackets, CSS fragments, or source metadata into the text.
- Return strict JSON for the reduced turn-polish response model only.
