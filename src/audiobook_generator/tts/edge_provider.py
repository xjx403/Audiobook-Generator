"""Microsoft Edge-TTS adapter (Free, zero API key, 300+ neural voices)."""

from __future__ import annotations

import edge_tts

from audiobook_generator.config import Emotion
from audiobook_generator.tts.base import (
    BaseTTSProvider,
    ProviderMeta,
    SynthesisRequest,
    SynthesisResult,
    TTSProviderError,
    VoiceInfo,
)

# Emotion subtle prosody offsets for Edge-TTS (which doesn't expose raw SSML express-as)
_EMOTION_PROSODY: dict[Emotion, tuple[float, int]] = {
    Emotion.NEUTRAL: (1.0, 0),
    Emotion.HAPPY: (1.05, 3),
    Emotion.EXCITED: (1.10, 5),
    Emotion.SAD: (0.92, -3),
    Emotion.ANGRY: (1.08, 4),
    Emotion.FEARFUL: (1.04, 2),
    Emotion.WHISPER: (0.90, -2),
    Emotion.TENDER: (0.94, 1),
    Emotion.SERIOUS: (0.96, -2),
    Emotion.SURPRISED: (1.06, 5),
    Emotion.SARCASTIC: (0.97, 2),
}


class EdgeTTSProvider(BaseTTSProvider):
    META = ProviderMeta(
        id="edge",
        name="Microsoft Edge-TTS",
        category="free",
        tier="Free",
        default_model="edge-neural",
        recommended_models=["edge-neural"],
        pricing_summary="完全免费（无需 API Key）",
        zh_quality="4.0/5 清晰稳定，略带播音感",
        en_quality="4.2/5 自然流畅",
        supports_emotion=False,
        supports_cloning=False,
        supports_multi_dialect=True,
        max_chars_per_request=450,
        requires_api_key=False,
        env_vars=[],
        default_base_url="",
        docs_url="https://github.com/rany2/edge-tts",
        best_for="零成本快速验证、长篇小说免费试听、个人日常有声书",
        notes="非官方微软朗读接口，免费无额度计费，但高并发可能触发限流，建议并发数 2~4。",
    )

    @classmethod
    def preset_voices(cls) -> list[VoiceInfo]:
        return [
            VoiceInfo(id="zh-CN-YunyangNeural", name="云扬 (专业男播音/旁白)", gender="male", language="zh-CN", role_hint="narrator", description="沉稳大气新闻/有声书旁白"),
            VoiceInfo(id="zh-CN-YunjianNeural", name="云健 (热血男主/动作解说)", gender="male", language="zh-CN", role_hint="young_male", description="充满力量感与故事张力"),
            VoiceInfo(id="zh-CN-YunxiNeural", name="云希 (阳光少年/青年男)", gender="male", language="zh-CN", role_hint="young_male", description="自然清亮，非常适合网文男主"),
            VoiceInfo(id="zh-CN-YunxiaNeural", name="云夏 (少年/正太)", gender="male", language="zh-CN", role_hint="young_male", description="偏年轻活泼男声"),
            VoiceInfo(id="zh-CN-XiaoxiaoNeural", name="晓晓 (温暖女主/通用)", gender="female", language="zh-CN", role_hint="young_female", description="极高自然度，适合女主与温暖旁白"),
            VoiceInfo(id="zh-CN-XiaoyiNeural", name="晓伊 (灵动少女/活泼)", gender="female", language="zh-CN", role_hint="young_female", description="轻快灵动，适合少女角色"),
            VoiceInfo(id="zh-CN-XiaochenNeural", name="晓辰 (知性御姐/成熟女)", gender="female", language="zh-CN", role_hint="mature_female", description="理性温柔，适合成年女性角色"),
            VoiceInfo(id="zh-CN-liaoning-XiaobeiNeural", name="晓北 (东北方言女)", gender="female", language="zh-CN", role_hint="mature_female", description="特色东北方言"),
            VoiceInfo(id="zh-CN-shaanxi-XiaoniNeural", name="晓妮 (陕西方言女)", gender="female", language="zh-CN", role_hint="mature_female", description="特色陕西方言"),
            VoiceInfo(id="zh-HK-HiuMaanNeural", name="晓曼 (粤语女声)", gender="female", language="zh-HK", role_hint="young_female", description="自然粤语"),
            VoiceInfo(id="zh-TW-YunJheNeural", name="云哲 (台湾腔男声)", gender="male", language="zh-TW", role_hint="mature_male", description="温和台湾普通话"),
            VoiceInfo(id="en-US-AndrewMultilingualNeural", name="Andrew (EN Warm Narrator)", gender="male", language="en-US", role_hint="narrator", description="Warm multilingual English narrator"),
            VoiceInfo(id="en-US-AvaMultilingualNeural", name="Ava (EN Expressive Female)", gender="female", language="en-US", role_hint="young_female", description="Expressive multilingual female"),
            VoiceInfo(id="en-GB-RyanNeural", name="Ryan (British Male)", gender="male", language="en-GB", role_hint="mature_male", description="Classic British male voice"),
        ]

    async def list_voices(self) -> list[VoiceInfo]:
        try:
            raw_voices = await edge_tts.list_voices()
            preset_map = {v.id: v for v in self.preset_voices()}
            results: list[VoiceInfo] = list(preset_map.values())
            for item in raw_voices:
                vid = item.get("ShortName", "")
                locale = item.get("Locale", "")
                if vid in preset_map:
                    continue
                if not (locale.startswith("zh-") or locale.startswith("en-")):
                    continue
                gender = (item.get("Gender") or "neutral").lower()
                results.append(
                    VoiceInfo(
                        id=vid,
                        name=f"{item.get('FriendlyName', vid)}",
                        gender=gender,
                        language=locale,
                        role_hint="young_female" if gender == "female" else "young_male",
                    )
                )
            return results
        except Exception:
            return self.preset_voices()

    async def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        speed_mult, pitch_delta = _EMOTION_PROSODY.get(request.emotion, (1.0, 0))
        effective_speed = max(0.5, min(2.0, request.speed * speed_mult))
        rate_pct = int(round((effective_speed - 1.0) * 100))
        vol_pct = int(round((request.volume - 1.0) * 100))
        pitch_hz = request.pitch + pitch_delta

        rate_str = f"{rate_pct:+d}%"
        volume_str = f"{vol_pct:+d}%"
        pitch_str = f"{pitch_hz:+d}Hz"

        try:
            communicate = edge_tts.Communicate(
                text=request.text,
                voice=request.voice,
                rate=rate_str,
                volume=volume_str,
                pitch=pitch_str,
            )
            chunks: list[bytes] = []
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    chunks.append(chunk["data"])
            audio = b"".join(chunks)
            if not audio:
                raise TTSProviderError("Edge-TTS returned empty audio stream.")
            return SynthesisResult(
                audio_bytes=audio,
                audio_format="mp3",
                provider=self.META.id,
                voice=request.voice,
            )
        except TTSProviderError:
            raise
        except Exception as exc:
            raise TTSProviderError(f"Edge-TTS synthesis failed: {exc}") from exc
