from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.core.hashing import stable_hash
from app.core.settings import Settings
from app.db.persona_repository import PersonaRepository
from app.schemas.script import ScriptTurn
from app.schemas.voice import SelectedVoicePair, VoicePersona, VoicePersonaSummary

DEFAULT_PREVIEW_TEXT = (
    "The argument gets interesting when the evidence survives pressure, "
    "not when the headline gets louder."
)


@dataclass(frozen=True)
class ResolvedPersonaVoice:
    persona: VoicePersona
    provider_name: str
    provider_voice_id: str
    approximate: bool


class VoicePersonaLibrary:
    def __init__(self, persona_repository: PersonaRepository, settings: Settings) -> None:
        self.persona_repository = persona_repository
        self.settings = settings

    def list_personas(self) -> list[VoicePersona]:
        return self.persona_repository.list_personas()

    def list_certified_personas(self) -> list[VoicePersona]:
        return [
            persona
            for persona in self.list_personas()
            if persona.certification_status == "certified"
        ]

    def certified_persona_count(self) -> int:
        return len(self.list_certified_personas())

    def default_pair(self) -> SelectedVoicePair:
        personas = self.list_certified_personas()
        if len(personas) < self.settings.persona_min_ready_count:
            raise RuntimeError(
                "At least two certified personas are required before podcast generation."
            )
        return SelectedVoicePair(
            host_a_persona_id=personas[0].persona_id,
            host_b_persona_id=personas[1].persona_id,
        )

    def get(self, persona_id: str) -> VoicePersona:
        persona = self.persona_repository.get_persona(persona_id)
        if persona is None:
            raise KeyError(f"Unknown voice persona: {persona_id}")
        return persona

    def validate_pair(
        self,
        host_a_persona_id: str,
        host_b_persona_id: str,
        *,
        require_certified: bool = True,
    ) -> SelectedVoicePair:
        pair = SelectedVoicePair(
            host_a_persona_id=host_a_persona_id,
            host_b_persona_id=host_b_persona_id,
        )
        host_a = self.get(pair.host_a_persona_id)
        host_b = self.get(pair.host_b_persona_id)
        if require_certified and (
            host_a.certification_status != "certified" or host_b.certification_status != "certified"
        ):
            raise ValueError("Both selected personas must be certified before podcast generation.")
        return pair

    def resolve_for_provider(self, persona_id: str, provider_name: str) -> ResolvedPersonaVoice:
        persona = self.get(persona_id)
        return ResolvedPersonaVoice(
            persona=persona,
            provider_name=provider_name,
            provider_voice_id=persona.persona_id,
            approximate=False,
        )

    def summary(self, persona_id: str) -> VoicePersonaSummary:
        persona = self.get(persona_id)
        return VoicePersonaSummary(
            persona_id=persona.persona_id,
            display_name=persona.display_name,
            source_type=persona.source_type,
            training_status=persona.training_status,
            training_progress=persona.training_progress,
            certification_status=persona.certification_status,
            training_audio_seconds=persona.training_audio_seconds,
            training_source_duration_seconds=persona.training_source_duration_seconds,
            certified_profile_version=persona.certified_profile_version,
            fixture_seed=persona.fixture_seed,
        )

    def build_turn_prompt(self, persona_id: str, host_slot: str, turn: ScriptTurn) -> str:
        persona = self.get(persona_id)
        host_role = (
            "Lead with crisp pressure and editorial urgency."
            if host_slot == "host_a"
            else "Counter with calm authority and precise reasoning."
        )
        return (
            f"Render {persona.display_name} as a podcast host with one controlled dramatic style. "
            f"{host_role} Keep the delivery natural, evidence-driven, and never cartoonish. "
            f"Current turn tone: {(turn.emotion or 'measured').replace('_', ' ')}."
        )

    def build_preview_prompt(self, persona_id: str) -> str:
        persona = self.get(persona_id)
        return (
            f"Render {persona.display_name} as a short podcast audition "
            "with serious, dramatic clarity."
        )

    def preview_filename(
        self,
        persona_id: str,
        provider_name: str,
        voice_id: str,
        *,
        certified_profile_version: int,
    ) -> str:
        hash_token = stable_hash(
            {
                "persona_id": persona_id,
                "provider_name": provider_name,
                "voice_id": voice_id,
                "profile_version": certified_profile_version,
                "preview_text": DEFAULT_PREVIEW_TEXT,
            }
        )[:12]
        return (
            f"{persona_id}__{provider_name}__v{certified_profile_version}"
            f"__{voice_id}__{hash_token}.mp3"
        )

    def preview_path(
        self,
        root: Path,
        persona_id: str,
        provider_name: str,
        voice_id: str,
        *,
        certified_profile_version: int,
    ) -> Path:
        return root / self.preview_filename(
            persona_id,
            provider_name,
            voice_id,
            certified_profile_version=certified_profile_version,
        )
