"""Domain models for Stage 3 Multi-Character Audio Drama scripts and cast registry."""

from __future__ import annotations

from pydantic import BaseModel, Field

from audiobook_generator.config import Emotion


NARRATOR_SPEAKER = "旁白"


class ScriptLine(BaseModel):
    """A single spoken utterance (narration or character dialogue) inside a chapter script."""

    id: str
    speaker: str = NARRATOR_SPEAKER
    text: str
    is_dialogue: bool = False
    emotion: Emotion = Emotion.NEUTRAL
    pause_after_ms: int = Field(default=320, ge=0, le=3000)
    instruction: str | None = None


class CharacterProfile(BaseModel):
    """Persistent character voice assignment shared across chapters."""

    name: str
    gender: str = "neutral"  # male | female | neutral
    age_group: str = "adult"  # child | young | adult | elder
    role_type: str = "character"  # narrator | protagonist | character
    provider: str | None = None  # None = inherit project default provider
    voice: str = ""
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    pitch: int = Field(default=0, ge=-20, le=20)
    line_count: int = 0
    description: str = ""


class ChapterScript(BaseModel):
    """Complete directed audio drama script for one chapter."""

    chapter_index: int
    chapter_title: str
    director_engine: str = "heuristic"  # narrator | heuristic | llm
    lines: list[ScriptLine] = Field(default_factory=list)


class CastRegistry(BaseModel):
    """Book-wide cast table ensuring consistent voices across chapters."""

    default_provider: str = "edge"
    narrator_voice: str = "zh-CN-YunyangNeural"
    characters: dict[str, CharacterProfile] = Field(default_factory=dict)
