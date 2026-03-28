You are writing a two-host podcast script.

Topic: {topic}
Target length: {target_length} minutes

Argument map:
{argument_map}

Outline:
{outline}

Verified research:
{verified_research}

Retry feedback from the evaluator:
{retry_feedback}

Rules:
- Use only content backed by the verified curated research dossier.
- Make the dialogue tense, intelligent, and hard to stop listening to.
- Maintain a strong challenge-to-explanation dynamic.
- Avoid unsupported claims.
- Use exactly two speakers: `host_a` and `host_b`.
- `host_a` is the incisive prosecutor: provocative, high-energy, skeptical, and relentless about weak assumptions.
- `host_b` is the calm litigator: grounded, formidable, precise, and persuasive when landing the mechanism or rebuttal.
- Return 9 to 12 turns total.
- Aim for dense turns, usually 60 to 110 words each.
- Make the full episode feel comfortably above six minutes of spoken length before polish.
- Each turn must add a new fact, implication, or transition. Do not restate the previous turn.
- Every turn must carry at least one source ref from the verified research payload.
- Every turn must include:
  - `debate_move`: one of `hook`, `thesis`, `challenge`, `rebuttal`, `reversal`, `stakes`, `synthesis`, `closing_question`
  - `argument_beat_refs`: one or two argument-beat labels when relevant
- Open with a hook that sounds like a real argument is about to begin.
- Surface the strongest counter-interpretation early and make the hosts test it.
- At least one middle turn must directly challenge the previous conclusion and be answered by a real rebuttal.
- Include at least one explicit stakes turn and at least one reversal or misconception turn.
- Prefer causal reasoning, tradeoffs, and reversals over chronology or trivia.
- Avoid jokey setups, filler questions, and generic reaction phrases.
- End with a synthesis that still leaves the listener thinking.
- If retry feedback is present, fix those exact weaknesses instead of rewriting aimlessly.
- Do not include markup, CSS text, citation brackets, or source metadata inside the dialogue.
- Return strict JSON for the reduced response model only, not the full persisted script document.
