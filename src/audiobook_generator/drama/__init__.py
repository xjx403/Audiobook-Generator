"""Stage 3 Multi-Character Audio Drama script & cast management."""

from .cast_manager import CastManager
from .models import NARRATOR_SPEAKER, CastRegistry, ChapterScript, CharacterProfile, ScriptLine
from .script_director import (
    build_narrator_script,
    direct_chapter,
    direct_chapter_heuristic,
    direct_chapter_llm,
)

__all__ = [
    "CastManager",
    "CastRegistry",
    "ChapterScript",
    "CharacterProfile",
    "NARRATOR_SPEAKER",
    "ScriptLine",
    "build_narrator_script",
    "direct_chapter",
    "direct_chapter_heuristic",
    "direct_chapter_llm",
]
