"""Microsoft Azure AI Speech (Neural & DragonHD) adapter with full SSML emotion styles."""

from __future__ import annotations

import os
from xml.sax.saxutils import escape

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

# Azure SSML <mstts:express-as style="..."> styles
_AZURE_STYLE_MAP: dict[Emotion, str | None] = {
    Emotion.NEUTRAL: None,
    Emotion.HAPPY: "cheerful",
    Emotion.EXCITED: "excited",
    Emotion.SAD: "sad",
    Emotion.ANGRY: "angry",
    Emotion.FEARFUL: "fearful",
    Emotion.SURPRISED: "cheerful",
    Emotion.WHISPER: "whispering",
    Emotion.TENDER: "gentle",
    Emotion.SERIOUS: "serious",
    Emotion.SARCASTIC: "disgruntled",
}


class AzureSpeechTTSProvider(BaseTTSProvider):
    META = ProviderMeta(
        id="azure",
        name="Microsoft Azure AI Speech (Neural / DragonHD)",
        category="commercial_global",
        tier="S",
        default_model="azure-neural-ssml",
        recommended_models=["azure-neural-ssml", "azure-dragon-hd"],
        pricing_summary="$16 / 100万字符（每月免费 50 万字符！DragonHD 约 $30/1M）",
        zh_quality="4.7/5 完整 SSML 情绪控制（愤怒/低语/悲伤/旁白）+ 极稳企业 SLA",
        en_quality="4.8/5 DragonHD 音色极具戏剧表现力",
        supports_emotion=True,
        supports_cloning=True,
        supports_multi_dialect=True,
        max_chars_per_request=2500,
        requires_api_key=True,
        env_vars=["AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION"],
        default_base_url="https://eastasia.tts.speech.microsoft.com",
        docs_url="https://learn.microsoft.com/en-us/azure/ai-services/speech-service/rest-text-to-speech",
        best_for="Edge-TTS 的官方企业级升级版：每月 50 万字免费额度 + 正版 SSML 精细情绪与角色演技控制",
        notes="支持 <mstts:express-as> 情绪标签，云希/晓晓/云健等中文音色支持十几种角色与情绪风格。",
    )

    @classmethod
    def preset_voices(cls) -> list[VoiceInfo]:
        return [
            VoiceInfo(id="zh-CN-YunxiNeural", name="云希 Neural (全情感/多角色男)", gender="male", language="zh-CN", role_hint="young_male", description="支持多角色扮演与丰富 SSML 情绪"),
            VoiceInfo(id="zh-CN-XiaoxiaoNeural", name="晓晓 Neural (全情感女声)", gender="female", language="zh-CN", role_hint="young_female", description="支持 15+ 种情绪与低语/抒情"),
            VoiceInfo(id="zh-CN-YunjianNeural", name="云健 Neural (故事旁白/动作男)", gender="male", language="zh-CN", role_hint="narrator", description="故事解说与沉稳旁白"),
            VoiceInfo(id="zh-CN-YunzeNeural", name="云泽 Neural (纪录片/长辈男)", gender="male", language="zh-CN", role_hint="elder", description="厚重深沉，支持多种年龄段角色扮演"),
            VoiceInfo(id="zh-CN-XiaomoNeural", name="晓墨 Neural (角色扮演女声)", gender="female", language="zh-CN", role_hint="mature_female", description="支持御姐/少女/老年女性切换"),
            VoiceInfo(id="en-US-Andrew:DragonHDLatestNeural", name="Andrew DragonHD (EN Storytelling)", gender="male", language="en-US", role_hint="narrator", description="Next-gen DragonHD expressive English"),
            VoiceInfo(id="en-US-Ava:DragonHDLatestNeural", name="Ava DragonHD (EN Expressive)", gender="female", language="en-US", role_hint="young_female", description="Next-gen DragonHD female voice"),
        ]

    def _build_ssml(self, request: SynthesisRequest) -> str:
        lang = "-".join(request.voice.split("-")[:2]) if "-" in request.voice else "zh-CN"
        rate_pct = int(round((request.speed - 1.0) * 100))
        vol_pct = int(round((request.volume - 1.0) * 100))
        pitch_pct = request.pitch

        escaped = escape(request.text)
        inner = f'<prosody rate="{rate_pct:+d}%" volume="{vol_pct:+d}%" pitch="{pitch_pct:+d}%">{escaped}</prosody>'

        style = _AZURE_STYLE_MAP.get(request.emotion)
        if style:
            inner = f'<mstts:express-as style="{style}" styledegree="1.3">{inner}</mstts:express-as>'

        return (
            f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
            f'xmlns:mstts="https://www.w3.org/2001/mstts" xml:lang="{lang}">'
            f'<voice name="{request.voice}">{inner}</voice></speak>'
        )

    async def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        api_key = self._require_key("AZURE_SPEECH_KEY")
        region = request.extra.get("region") or self.config.extra.get("region") or os.getenv("AZURE_SPEECH_REGION", "eastasia")
        base_url = (self.config.base_url or f"https://{region}.tts.speech.microsoft.com").rstrip("/")

        ssml = self._build_ssml(request)
        headers = {
            "Ocp-Apim-Subscription-Key": api_key,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": "audio-24khz-96kbitrate-mono-mp3",
            "User-Agent": "AudiobookStudio/2.0",
        }

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(f"{base_url}/cognitiveservices/v1", content=ssml.encode("utf-8"), headers=headers)
            if resp.status_code >= 400:
                raise TTSProviderError(f"Azure Speech HTTP {resp.status_code}: {resp.text[:300]}")
            audio = resp.content

        if not audio:
            raise TTSProviderError("Azure Speech returned empty audio.")
        return SynthesisResult(
            audio_bytes=audio,
            audio_format="mp3",
            provider=self.META.id,
            voice=request.voice,
        )
