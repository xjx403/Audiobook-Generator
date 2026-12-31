"""ByteDance Volcengine / Doubao Seed-TTS (火山引擎豆包语音合成) adapter."""

from __future__ import annotations

import base64
import os
import uuid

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

_DOUBAO_EMOTION_MAP: dict[Emotion, str] = {
    Emotion.NEUTRAL: "neutral",
    Emotion.HAPPY: "happy",
    Emotion.EXCITED: "excited",
    Emotion.SAD: "sad",
    Emotion.ANGRY: "angry",
    Emotion.FEARFUL: "fear",
    Emotion.SURPRISED: "surprised",
    Emotion.WHISPER: "whisper",
    Emotion.TENDER: "tender",
    Emotion.SERIOUS: "coldness",
    Emotion.SARCASTIC: "hate",
}


class VolcengineDoubaoTTSProvider(BaseTTSProvider):
    META = ProviderMeta(
        id="volcengine",
        name="字节火山引擎·豆包语音 (Seed-TTS)",
        category="commercial_cn",
        tier="S+",
        default_model="volcano_tts",
        recommended_models=["volcano_tts", "volcano_icl"],
        pricing_summary="约 ¥1.5~¥4.5 / 万字（大模型音色按包更低，中文网文批量配音极具优势）",
        zh_quality="5.0/5 番茄小说/抖音同源，中文叙事与情感演技极强",
        en_quality="4.5/5 中英双语流畅",
        supports_emotion=True,
        supports_cloning=True,
        supports_multi_dialect=True,
        max_chars_per_request=1000,
        requires_api_key=True,
        env_vars=["VOLCENGINE_APP_ID", "VOLCENGINE_ACCESS_TOKEN", "VOLCENGINE_CLUSTER"],
        default_base_url="https://openspeech.bytedance.com",
        docs_url="https://www.volcengine.com/docs/6561/79823",
        best_for="中文长篇网文有声书、番茄风格说书旁白、带强烈情绪演绎的短视频/广播剧配音",
        notes="需在火山引擎语音技术控制台开通语音合成并获取 APP ID 与 Access Token；支持多情感与声音复刻（volcano_icl）。",
    )

    @classmethod
    def preset_voices(cls) -> list[VoiceInfo]:
        return [
            VoiceInfo(id="zh_male_wenrouxiaoge_mars_bigtts", name="温柔小哥 (豆包大模型)", gender="male", language="zh-CN", role_hint="narrator", description="极高自然度，适合都市/叙事旁白"),
            VoiceInfo(id="zh_male_yangguangqingnian_moon_bigtts", name="阳光青年 (豆包大模型)", gender="male", language="zh-CN", role_hint="young_male", description="活力男主角音色"),
            VoiceInfo(id="zh_male_shaonianzixin_moon_bigtts", name="少年梓辛 (少年/青春男)", gender="male", language="zh-CN", role_hint="young_male", description="热血青春少年音"),
            VoiceInfo(id="zh_male_yuanboxiaoshu_moon_bigtts", name="渊博小叔 (成熟/长辈男)", gender="male", language="zh-CN", role_hint="elder", description="醇厚稳重，适合历史/玄幻/长辈"),
            VoiceInfo(id="zh_female_shuangkuaisisi_moon_bigtts", name="爽快思思 (豆包大模型女)", gender="female", language="zh-CN", role_hint="young_female", description="清脆自然，适合现代女主"),
            VoiceInfo(id="zh_female_wanwanxiaohe_moon_bigtts", name="湾湾小何 (温柔甜美)", gender="female", language="zh-CN", role_hint="young_female", description="温柔细腻少女音"),
            VoiceInfo(id="zh_female_gaolengyujie_moon_bigtts", name="高冷御姐 (成熟/强气场女)", gender="female", language="zh-CN", role_hint="mature_female", description="高冷有压迫感的成熟女角色"),
            VoiceInfo(id="zh_male_aojiaobazong_moon_bigtts", name="傲娇霸总 (低沉霸气男)", gender="male", language="zh-CN", role_hint="mature_male", description="自带戏感的低沉男声"),
        ]

    async def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        token = self._require_key("VOLCENGINE_ACCESS_TOKEN")
        app_id = request.extra.get("app_id") or self.config.extra.get("app_id") or os.getenv("VOLCENGINE_APP_ID")
        if not app_id:
            raise TTSProviderError("Volcengine Doubao TTS requires `VOLCENGINE_APP_ID` in .env or extra settings.")
        cluster = request.model or self.config.model or os.getenv("VOLCENGINE_CLUSTER") or self.META.default_model
        base_url = (self.config.base_url or self.META.default_base_url).rstrip("/")

        audio_cfg: dict[str, object] = {
            "voice_type": request.voice,
            "encoding": "mp3",
            "speed_ratio": max(0.5, min(2.0, request.speed)),
            "volume_ratio": max(0.5, min(2.0, request.volume)),
            "pitch_ratio": max(0.5, min(2.0, 1.0 + request.pitch * 0.03)),
        }
        if request.emotion != Emotion.NEUTRAL:
            audio_cfg["emotion"] = _DOUBAO_EMOTION_MAP.get(request.emotion, "neutral")
            audio_cfg["enable_emotion"] = True

        payload = {
            "app": {
                "appid": app_id,
                "token": token,
                "cluster": cluster,
            },
            "user": {"uid": "audiobook-studio"},
            "audio": audio_cfg,
            "request": {
                "reqid": str(uuid.uuid4()),
                "text": request.text,
                "text_type": "plain",
                "operation": "query",
            },
        }
        headers = {
            "Authorization": f"Bearer;{token}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(f"{base_url}/api/v1/tts", json=payload, headers=headers)
            if resp.status_code >= 400:
                raise TTSProviderError(f"Volcengine TTS HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()

        if data.get("code") != 3000:
            raise TTSProviderError(f"Volcengine TTS error {data.get('code')}: {data.get('message')}")
        b64_audio = data.get("data")
        if not b64_audio:
            raise TTSProviderError("Volcengine TTS returned empty audio payload.")

        return SynthesisResult(
            audio_bytes=base64.b64decode(b64_audio),
            audio_format="mp3",
            provider=self.META.id,
            voice=request.voice,
        )
