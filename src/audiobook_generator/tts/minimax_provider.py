"""MiniMax Speech 2.8 HD / Speech 02 HD adapter (T2A v2 HTTP API)."""

from __future__ import annotations

import os

import httpx

from audiobook_generator.config import Emotion
from audiobook_generator.tts.base import (
    BaseTTSProvider,
    ProviderMeta,
    SynthesisRequest,
    SynthesisResult,
    TTSProviderError,
    VoiceInfo,
)

# MiniMax native emotion mapping
_EMOTION_MAP: dict[Emotion, str] = {
    Emotion.NEUTRAL: "calm",
    Emotion.HAPPY: "happy",
    Emotion.EXCITED: "happy",
    Emotion.SAD: "sad",
    Emotion.ANGRY: "angry",
    Emotion.FEARFUL: "fearful",
    Emotion.SURPRISED: "surprised",
    Emotion.WHISPER: "whisper",
    Emotion.TENDER: "calm",
    Emotion.SERIOUS: "calm",
    Emotion.SARCASTIC: "disgusted",
}


class MiniMaxTTSProvider(BaseTTSProvider):
    META = ProviderMeta(
        id="minimax",
        name="MiniMax Speech (海螺语音 2.8 HD)",
        category="commercial_cn",
        tier="S+",
        default_model="speech-2.8-hd",
        recommended_models=["speech-2.8-hd", "speech-2.8-turbo", "speech-02-hd", "speech-02-turbo"],
        pricing_summary="约 $50~$100 / 100万字符（Turbo 版更低，国内站约 ¥2~¥3.5/万字）",
        zh_quality="5.0/5 全球盲测榜首级中文韵律与呼吸感",
        en_quality="4.9/5 顶级多语言（40+ 语种）",
        supports_emotion=True,
        supports_cloning=True,
        supports_multi_dialect=True,
        max_chars_per_request=4000,
        requires_api_key=True,
        env_vars=["MINIMAX_API_KEY", "MINIMAX_GROUP_ID", "MINIMAX_BASE_URL"],
        default_base_url="https://api.minimax.io",
        docs_url="https://platform.minimax.io/docs/api-reference/speech-t2a-http",
        best_for="精品中文/双语有声书、情绪饱满的广播剧、拟真呼吸/停顿/叹气效果",
        notes="国内账号可将 base_url 设为 https://api.minimaxi.com，海外站默认 https://api.minimax.io；支持 9 种原生情绪与 10 秒声音克隆。",
    )

    @classmethod
    def preset_voices(cls) -> list[VoiceInfo]:
        return [
            VoiceInfo(id="audiobook_male_1", name="有声书磁性男旁白 1", gender="male", language="zh-CN", role_hint="narrator", description="专为长篇小说朗读调校的磁性男声"),
            VoiceInfo(id="audiobook_male_2", name="有声书沉稳男旁白 2", gender="male", language="zh-CN", role_hint="mature_male", description="厚重深沉，适合悬疑/历史题材"),
            VoiceInfo(id="audiobook_female_1", name="有声书温婉女旁白 1", gender="female", language="zh-CN", role_hint="narrator", description="细腻耐听的女性旁白"),
            VoiceInfo(id="audiobook_female_2", name="有声书知性女旁白 2", gender="female", language="zh-CN", role_hint="mature_female", description="清晰知性，适合现代都市/散文"),
            VoiceInfo(id="male-qn-qingse", name="青涩青年男声", gender="male", language="zh-CN", role_hint="young_male", description="少年/年轻男主角"),
            VoiceInfo(id="male-qn-jingying", name="精英青年男声", gender="male", language="zh-CN", role_hint="young_male", description="干练果决男角色"),
            VoiceInfo(id="male-qn-badao", name="霸道总裁男声", gender="male", language="zh-CN", role_hint="mature_male", description="低沉霸气男声"),
            VoiceInfo(id="female-shaonv", name="灵动少女音", gender="female", language="zh-CN", role_hint="young_female", description="清甜活泼女角色"),
            VoiceInfo(id="female-yujie", name="高冷御姐音", gender="female", language="zh-CN", role_hint="mature_female", description="成熟独立女性角色"),
            VoiceInfo(id="Wise_Woman", name="Wise Woman (EN/Multilingual)", gender="female", language="en-US", role_hint="elder", description="Warm mature multilingual storyteller"),
            VoiceInfo(id="Deep_Voice_Man", name="Deep Voice Man (EN/Multilingual)", gender="male", language="en-US", role_hint="elder", description="Authoritative deep male voice"),
        ]

    async def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        api_key = self._require_key("MINIMAX_API_KEY")
        base_url = (self.config.base_url or os.getenv("MINIMAX_BASE_URL") or self.META.default_base_url).rstrip("/")
        group_id = request.extra.get("group_id") or self.config.extra.get("group_id") or os.getenv("MINIMAX_GROUP_ID")
        url = f"{base_url}/v1/t2a_v2"
        if group_id:
            url = f"{url}?GroupId={group_id}"

        model = request.model or self.config.model or self.META.default_model
        voice_setting: dict[str, object] = {
            "voice_id": request.voice,
            "speed": max(0.5, min(2.0, request.speed)),
            "vol": max(0.1, min(10.0, request.volume)),
            "pitch": max(-12, min(12, request.pitch)),
        }
        if request.emotion != Emotion.NEUTRAL:
            voice_setting["emotion"] = _EMOTION_MAP.get(request.emotion, "calm")

        payload = {
            "model": model,
            "text": request.text,
            "stream": False,
            "voice_setting": voice_setting,
            "audio_setting": {
                "sample_rate": 32000,
                "bitrate": 128000,
                "format": "mp3",
                "channel": 1,
            },
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(url, json=payload, headers=headers)
            if resp.status_code >= 400:
                raise TTSProviderError(f"MiniMax API HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()

        base_resp = data.get("base_resp", {})
        if base_resp and base_resp.get("status_code", 0) != 0:
            raise TTSProviderError(f"MiniMax API error {base_resp.get('status_code')}: {base_resp.get('status_msg')}")

        hex_audio = (data.get("data") or {}).get("audio")
        if not hex_audio:
            raise TTSProviderError("MiniMax API response missing data.audio hex payload.")

        audio_bytes = bytes.fromhex(hex_audio)
        return SynthesisResult(
            audio_bytes=audio_bytes,
            audio_format="mp3",
            provider=self.META.id,
            voice=request.voice,
        )
