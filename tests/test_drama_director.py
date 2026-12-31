"""Tests for Stage 3 Multi-Character Audio Drama Director & CastManager."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from audiobook_generator.config import Emotion, LLMConfig
from audiobook_generator.drama import (
    NARRATOR_SPEAKER,
    CastManager,
    CastRegistry,
    direct_chapter_heuristic,
    direct_chapter_llm,
)
from audiobook_generator.parsers import Chapter


def test_heuristic_chinese_dialogue_speaker_and_emotion() -> None:
    ch1 = Chapter(
        index=1,
        title="第一章 听雨楼",
        content=(
            "细雨打在青瓦上。\n"
            "林渊冷笑一声道：“就凭你也配？”\n"
            "“别冲动！”苏沐雪焦急地喊道。\n"
            "白发长老沉声道：“大家安静，小心埋伏。”"
        ),
    )
    cast = CastRegistry(default_provider="edge", narrator_voice="zh-CN-YunyangNeural")
    cm = CastManager(cast)
    script = direct_chapter_heuristic(ch1, cm)

    speakers = [l.speaker for l in script.lines]
    assert NARRATOR_SPEAKER in speakers
    assert "林渊" in speakers
    assert "苏沐雪" in speakers
    assert "白发长老" in speakers

    lin_line = next(l for l in script.lines if l.speaker == "林渊")
    assert lin_line.is_dialogue is True
    assert lin_line.emotion == Emotion.SARCASTIC

    # Distinct voices assigned across cast
    assert cast.characters["苏沐雪"].gender == "female"
    assert cast.characters["白发长老"].age_group == "elder"
    assert cast.characters["苏沐雪"].voice != cast.characters["林渊"].voice


def test_cast_remaps_cleanly_when_switching_provider() -> None:
    cast = CastRegistry(default_provider="edge", narrator_voice="zh-CN-YunyangNeural")
    cm = CastManager(cast)
    cm.register_character("苏沐雪", gender="female", age_group="young")
    cm.register_character("林渊", gender="male", age_group="young")

    cm.reassign_for_provider("minimax")
    assert cast.default_provider == "minimax"
    assert cast.characters[NARRATOR_SPEAKER].voice == "audiobook_male_1"
    assert cast.characters["苏沐雪"].voice != cast.characters["林渊"].voice


@pytest.mark.asyncio
async def test_llm_director_parses_structured_json() -> None:
    ch = Chapter(index=1, title="第一章", content='林渊低声说：“快躲起来。”')
    cast = CastRegistry(default_provider="minimax")
    cm = CastManager(cast)

    fake_llm_resp = MagicMock()
    fake_llm_resp.raise_for_status = MagicMock()
    fake_llm_resp.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": (
                        '{"characters": [{"name": "林渊", "gender": "male", "age_group": "young", "description": "冷静剑客"}], '
                        '"lines": ['
                        '{"speaker": "旁白", "text": "林渊低声说：", "is_dialogue": false, "emotion": "serious"}, '
                        '{"speaker": "林渊", "text": "快躲起来。", "is_dialogue": true, "emotion": "whisper", "instruction": "压低声音急促提醒"}'
                        "]}"
                    )
                }
            }
        ]
    }

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=fake_llm_resp):
        script = await direct_chapter_llm(
            ch,
            cm,
            LLMConfig(enabled=True, api_key="test-key", base_url="https://api.deepseek.com/v1", model="deepseek-chat"),
        )

    assert script.director_engine == "llm"
    assert any(l.speaker == "林渊" and l.emotion == Emotion.WHISPER and l.instruction == "压低声音急促提醒" for l in script.lines)
    assert cast.characters["林渊"].description == "冷静剑客"
