"""Google Cloud Text-to-Speech (Chirp 3 HD / Neural2 / Standard) adapter."""

from __future__ import annotations

import base64

import httpx

from audiobook_generator.tts.base import (
    BaseTTSProvider,
    ProviderMeta,
    SynthesisRequest,
    SynthesisResult,
    TTSProviderError,
    VoiceInfo,
)


class GoogleCloudTTSProvider(BaseTTSProvider):
    META = ProviderMeta(
        id="google_cloud",
        name="Google Cloud TTS (Chirp 3 HD / Gemini-TTS)",
        category="commercial_global",
        tier="A",
        default_model="chirp3-hd",
        recommended_models=["chirp3-hd", "neural2", "standard"],
        pricing_summary="Standard 仅 $4/100万字符（全网最低），Neural2 $16/1M，Chirp 3 HD $30/1M",
        zh_quality="4.5/5 Chirp 3 HD 自然度极高",
        en_quality="4.8/5 极强多语言与低成本批量生成",
        supports_emotion=True,
        supports_cloning=False,
        supports_multi_dialect=True,
        max_chars_per_request=4000,
        requires_api_key=True,
        env_vars=["GOOGLE_TTS_API_KEY"],
        default_base_url="https://texttospeech.googleapis.com",
        docs_url="https://cloud.google.com/text-to-speech/docs/reference/rest/v1/text/synthesize",
        best_for="超低成本大规模多语种有声书生产、出海多语种配音、高稳定性云服务",
        notes="支持直接通过 Google Cloud API Key 调用 REST 接口，Chirp 3 HD 音色自然度媲美真人。",
    )

    @classmethod
    def preset_voices(cls) -> list[VoiceInfo]:
        return [
            VoiceInfo(id="cmn-CN-Chirp3-HD-Charon", name="Charon (中文 Chirp3-HD 沉稳男)", gender="male", language="cmn-CN", role_hint="narrator", description="沉稳自然的中文男旁白"),
            VoiceInfo(id="cmn-CN-Chirp3-HD-Aoede", name="Aoede (中文 Chirp3-HD 温柔女)", gender="female", language="cmn-CN", role_hint="young_female", description="清亮柔和的中文女声"),
            VoiceInfo(id="cmn-CN-Chirp3-HD-Fenrir", name="Fenrir (中文 Chirp3-HD 活力男)", gender="male", language="cmn-CN", role_hint="young_male", description="青年男声"),
            VoiceInfo(id="cmn-CN-Chirp3-HD-Kore", name="Kore (中文 Chirp3-HD 知性女)", gender="female", language="cmn-CN", role_hint="mature_female", description="知性成熟女声"),
            VoiceInfo(id="en-US-Chirp3-HD-Charon", name="Charon (EN Chirp3-HD Male)", gender="male", language="en-US", role_hint="narrator", description="Expressive English narrator"),
            VoiceInfo(id="en-US-Chirp3-HD-Aoede", name="Aoede (EN Chirp3-HD Female)", gender="female", language="en-US", role_hint="young_female", description="Natural English female voice"),
        ]

    async def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        api_key = self._require_key("GOOGLE_TTS_API_KEY")
        base_url = (self.config.base_url or self.META.default_base_url).rstrip("/")

        parts = request.voice.split("-")
        lang_code = "-".join(parts[:2]) if len(parts) >= 2 else "cmn-CN"

        payload = {
            "input": {"text": request.text},
            "voice": {
                "languageCode": lang_code,
                "name": request.voice,
            },
            "audioConfig": {
                "audioEncoding": "MP3",
                "speakingRate": max(0.25, min(2.0, request.speed)),
                "pitch": max(-20.0, min(20.0, float(request.pitch))),
            },
        }

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                f"{base_url}/v1/text:synthesize",
                params={"key": api_key},
                json=payload,
            )
            if resp.status_code >= 400:
                raise TTSProviderError(f"Google Cloud TTS HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()

        audio_b64 = data.get("audioContent")
        if not audio_b64:
            raise TTSProviderError("Google Cloud TTS response missing audioContent.")

        return SynthesisResult(
            audio_bytes=base64.b64decode(audio_b64),
            audio_format="mp3",
            provider=self.META.id,
            voice=request.voice,
        )
