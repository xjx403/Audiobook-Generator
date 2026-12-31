"""Persistent cross-chapter Cast Manager with automatic role-aware voice matching."""

from __future__ import annotations

from audiobook_generator.drama.models import NARRATOR_SPEAKER, CastRegistry, CharacterProfile
from audiobook_generator.tts.base import VoiceInfo
from audiobook_generator.tts.registry import get_preset_voices


class CastManager:
    """Assigns and maintains consistent voices for narrator and characters across chapters."""

    def __init__(self, registry: CastRegistry) -> None:
        self.registry = registry
        self.ensure_narrator()

    def ensure_narrator(self) -> CharacterProfile:
        if NARRATOR_SPEAKER not in self.registry.characters:
            voice = self.registry.narrator_voice or self._pick_default_narrator_voice(self.registry.default_provider)
            self.registry.narrator_voice = voice
            self.registry.characters[NARRATOR_SPEAKER] = CharacterProfile(
                name=NARRATOR_SPEAKER,
                gender="neutral",
                age_group="adult",
                role_type="narrator",
                provider=None,
                voice=voice,
                speed=1.0,
                pitch=0,
                description="全书旁白叙述者",
            )
        return self.registry.characters[NARRATOR_SPEAKER]

    def register_character(
        self,
        name: str,
        gender: str = "neutral",
        age_group: str = "adult",
        description: str = "",
        increment_lines: int = 1,
    ) -> CharacterProfile:
        clean_name = name.strip() or NARRATOR_SPEAKER
        if clean_name in ("Narrator", "narrator", "旁白", "叙述者"):
            clean_name = NARRATOR_SPEAKER

        existing = self.registry.characters.get(clean_name)
        if existing:
            existing.line_count += increment_lines
            if existing.gender == "neutral" and gender in ("male", "female"):
                existing.gender = gender
                # Re-assign voice if previously neutral and now we know gender
                existing.voice = self._pick_voice_for_character(clean_name, gender, existing.age_group)
            if description and not existing.description:
                existing.description = description
            return existing

        voice = self._pick_voice_for_character(clean_name, gender, age_group)
        profile = CharacterProfile(
            name=clean_name,
            gender=gender,
            age_group=age_group,
            role_type="narrator" if clean_name == NARRATOR_SPEAKER else "character",
            provider=None,
            voice=voice,
            speed=1.0,
            pitch=0,
            line_count=increment_lines,
            description=description,
        )
        self.registry.characters[clean_name] = profile
        return profile

    def reassign_for_provider(self, new_provider: str, new_narrator_voice: str | None = None) -> None:
        """Remap cast voices automatically when the user switches the project's default TTS provider."""
        self.registry.default_provider = new_provider
        self.registry.narrator_voice = new_narrator_voice or self._pick_default_narrator_voice(new_provider)
        used: set[str] = {self.registry.narrator_voice}

        for name, profile in self.registry.characters.items():
            if profile.provider is not None:
                continue  # Respect explicit per-character provider overrides
            if name == NARRATOR_SPEAKER:
                profile.voice = self.registry.narrator_voice
                continue
            profile.voice = self._pick_voice_for_character(
                name, profile.gender, profile.age_group, used_override=used
            )
            used.add(profile.voice)

    def _pick_default_narrator_voice(self, provider_id: str) -> str:
        voices = get_preset_voices(provider_id)
        for v in voices:
            if v.role_hint == "narrator":
                return v.id
        return voices[0].id if voices else ""

    def _pick_voice_for_character(
        self,
        name: str,
        gender: str,
        age_group: str,
        used_override: set[str] | None = None,
    ) -> str:
        voices = get_preset_voices(self.registry.default_provider)
        if not voices:
            return self.registry.narrator_voice

        if name == NARRATOR_SPEAKER:
            return self.registry.narrator_voice or self._pick_default_narrator_voice(self.registry.default_provider)

        used = used_override if used_override is not None else {
            p.voice for n, p in self.registry.characters.items() if n != name and p.voice
        }

        desired_hints: list[str] = []
        if age_group == "elder":
            desired_hints.append("elder")
        if gender == "female":
            desired_hints.extend(["young_female", "mature_female"] if age_group != "adult" else ["mature_female", "young_female"])
        elif gender == "male":
            desired_hints.extend(["young_male", "mature_male"] if age_group != "adult" else ["mature_male", "young_male"])

        def score(v: VoiceInfo) -> tuple[int, int, int, int]:
            not_narrator = 1 if v.id != self.registry.narrator_voice else 0
            unused = 1 if v.id not in used else 0
            gender_match = 1 if (gender in ("male", "female") and v.gender == gender) else 0
            hint_match = 1 if v.role_hint in desired_hints else 0
            return (unused, gender_match, hint_match, not_narrator)

        ranked = sorted(voices, key=score, reverse=True)
        return ranked[0].id
