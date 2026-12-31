"""Alibaba DashScope Qwen3-TTS / Qwen Audio 3.1 TTS adapter."""

from __future__ import annotations

import base64
import os

import httpx

from audiobook_generator.tts.base import (
    BaseTTSProvider,
    ProviderMeta,
    SynthesisRequest,
    SynthesisResult,
    TTSProviderError,
    VoiceInfo,
)


class DashScopeQwenTTSProvider(BaseTTSProvider):
    META = ProviderMeta(
        id="qwen_tts",
        name="阿里通义 Qwen3-TTS / 百炼语音",
        category="commercial_cn",
        tier="S+",
        default_model="qwen3-tts-flash",
        recommended_models=["qwen3-tts-flash", "qwen-tts-latest", "qwen3-tts-vc"],
        pricing_summary="约 ¥8 / 100万字符（约 $1.1/1M chars，性价比极高，且 Qwen3-TTS 已开源 Apache 2.0）",
        zh_quality="5.0/5 极佳中文自然度 + 四川/粤语/北京/上海/闽南多方言",
        en_quality="4.7/5 优秀中英混读与 10+ 语种",
        supports_emotion=True,
        supports_cloning=True,
        supports_multi_dialect=True,
        max_chars_per_request=600,
        requires_api_key=True,
        env_vars=["DASHSCOPE_API_KEY", "DASHSCOPE_BASE_URL"],
        default_base_url="https://dashscope.aliyuncs.com",
        docs_url="https://help.aliyun.com/zh/model-studio/qwen-tts-api",
        best_for="中文/方言特色有声书、3 秒声音克隆、自然语言描述定制声线（Voice Design）、极低商用成本",
        notes="国内用 https://dashscope.aliyuncs.com，国际站用 https://dashscope-intl.aliyuncs.com；同款模型还可通过 vLLM-Omni 本地私有化部署。",
    )

    @classmethod
    def preset_voices(cls) -> list[VoiceInfo]:
        return [
            VoiceInfo(id="Ethan", name="Ethan (沉稳男旁白/普通话+EN)", gender="male", language="zh-CN", role_hint="narrator", description="干净自然的男声旁白"),
            VoiceInfo(id="Cherry", name="Cherry (亲切温暖女声)", gender="female", language="zh-CN", role_hint="young_female", description="温柔明快，适合女主与故事叙述"),
            VoiceInfo(id="Chelsie", name="Chelsie (知性柔和女声)", gender="female", language="zh-CN", role_hint="mature_female", description="柔和优雅成年女声"),
            VoiceInfo(id="Serena", name="Serena (清澈少女音)", gender="female", language="zh-CN", role_hint="young_female", description="清澈细腻的年轻女声"),
            VoiceInfo(id="Dylan", name="Dylan (地道北京腔男)", gender="male", language="zh-CN", role_hint="young_male", description="京味儿十足的特色男声"),
            VoiceInfo(id="Jada", name="Jada (地道上海腔女)", gender="female", language="zh-CN", role_hint="mature_female", description="吴侬软语上海特色"),
            VoiceInfo(id="Sunny", name="Sunny (地道四川话女)", gender="female", language="zh-CN", role_hint="young_female", description="麻辣鲜活四川方言"),
            VoiceInfo(id="Rocky", name="Rocky (幽默粤语男)", gender="male", language="zh-HK", role_hint="mature_male", description="地道粤语男声"),
        ]

    async def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        api_key = self._require_key("DASHSCOPE_API_KEY")
        base_url = (self.config.base_url or os.getenv("DASHSCOPE_BASE_URL") or self.META.default_base_url).rstrip("/")
        model = request.model or self.config.model or self.META.default_model

        url = f"{base_url}/api/v1/services/aigc/multimodal-generation/generation"
        input_obj: dict[str, object] = {
            "text": request.text,
            "voice": request.voice,
            "language_type": "Auto",
        }
        if request.instruction:
            input_obj["instructions"] = request.instruction

        payload = {
            "model": model,
            "input": input_obj,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(url, json=payload, headers=headers)
            if resp.status_code >= 400:
                raise TTSProviderError(f"DashScope Qwen-TTS HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()

            audio_info = (data.get("output") or {}).get("audio") or {}
            audio_b64 = audio_info.get("data")
            audio_url = audio_info.get("url")

            if audio_b64:
                audio_bytes = base64.b64decode(audio_b64)
                fmt = "wav" if audio_bytes[:4] == b"RIFF" else "mp3"
            elif audio_url:
                dl = await client.get(audio_url)
                if dl.status_code >= 400:
                    raise TTSProviderError(f"Failed downloading DashScope audio URL: HTTP {dl.status_code}")
                audio_bytes = dl.content
                fmt = "wav" if audio_bytes[:4] == b"RIFF" else "mp3"
            else:
                raise TTSProviderError(f"DashScope response missing output.audio: {str(data)[:300]}")

        return SynthesisResult(
            audio_bytes=audio_bytes,
            audio_format=fmt,
            provider=self.META.id,
            voice=request.voice,
        )
