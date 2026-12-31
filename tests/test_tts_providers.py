"""Unit tests verifying all 10 TTS provider adapters' payloads, headers, and catalog metadata."""

from __future__ import annotations

import base64
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from audiobook_generator.config import Emotion, TTSConfig
from audiobook_generator.tts import (
    OPEN_SOURCE_TTS_CATALOG,
    PROVIDER_CLASSES,
    SynthesisRequest,
    create_provider,
    list_provider_catalog,
)


def test_registry_lists_all_10_providers_and_oss_catalog() -> None:
    catalog = list_provider_catalog()
    ids = {p["id"] for p in catalog}
    assert len(PROVIDER_CLASSES) == 10
    assert ids == {
        "edge",
        "minimax",
        "fish_audio",
        "volcengine",
        "qwen_tts",
        "elevenlabs",
        "cartesia",
        "azure",
        "google_cloud",
        "openai_compat",
    }
    assert len(OPEN_SOURCE_TTS_CATALOG) >= 7
    for entry in catalog:
        assert len(entry["preset_voices"]) >= 4


@pytest.mark.asyncio
async def test_minimax_provider_request_and_hex_decode() -> None:
    fake_mp3 = b"ID3fake-minimax-audio"
    mock_resp = MagicMock(status_code=200)
    mock_resp.json.return_value = {"base_resp": {"status_code": 0}, "data": {"audio": fake_mp3.hex()}}

    prov = create_provider(TTSConfig(provider="minimax", api_key="mm-key", model="speech-2.8-hd"))
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_resp) as mock_post:
        res = await prov.synthesize(SynthesisRequest(text="你好世界", voice="audiobook_male_1", emotion=Emotion.ANGRY))

    assert res.audio_bytes == fake_mp3
    sent_json = mock_post.call_args.kwargs["json"]
    assert sent_json["model"] == "speech-2.8-hd"
    assert sent_json["voice_setting"]["emotion"] == "angry"


@pytest.mark.asyncio
async def test_fish_audio_provider_headers_and_emotion_tag() -> None:
    mock_resp = MagicMock(status_code=200, content=b"ID3fish-audio")
    prov = create_provider(TTSConfig(provider="fish_audio", api_key="fish-key", model="drama-3"))
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_resp) as mock_post:
        res = await prov.synthesize(SynthesisRequest(text="小心！", voice="ref123", emotion=Emotion.WHISPER))

    assert res.audio_bytes == b"ID3fish-audio"
    assert mock_post.call_args.kwargs["headers"]["model"] == "drama-3"
    assert mock_post.call_args.kwargs["json"]["reference_id"] == "ref123"
    assert "(whispering)" in mock_post.call_args.kwargs["json"]["text"]


@pytest.mark.asyncio
async def test_elevenlabs_provider_payload() -> None:
    mock_resp = MagicMock(status_code=200, content=b"ID3eleven")
    prov = create_provider(TTSConfig(provider="elevenlabs", api_key="el-key", model="eleven_v4"))
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_resp) as mock_post:
        res = await prov.synthesize(SynthesisRequest(text="Hello", voice="JBFqnCBsd6RMkjVDRZzb", emotion=Emotion.EXCITED))

    assert res.audio_bytes == b"ID3eleven"
    assert mock_post.call_args.kwargs["headers"]["xi-api-key"] == "el-key"
    assert mock_post.call_args.kwargs["json"]["model_id"] == "eleven_v4"


@pytest.mark.asyncio
async def test_dashscope_qwen_tts_provider_downloads_url() -> None:
    mock_post_resp = MagicMock(status_code=200)
    mock_post_resp.json.return_value = {"output": {"audio": {"url": "https://oss.example/audio.wav"}}}
    mock_get_resp = MagicMock(status_code=200, content=b"RIFFfakewav")

    prov = create_provider(TTSConfig(provider="qwen_tts", api_key="ds-key", model="qwen3-tts-flash"))
    with (
        patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_post_resp),
        patch("httpx.AsyncClient.get", new_callable=AsyncMock, return_value=mock_get_resp),
    ):
        res = await prov.synthesize(SynthesisRequest(text="巴适得板", voice="Sunny"))

    assert res.audio_bytes == b"RIFFfakewav"
    assert res.audio_format == "wav"


@pytest.mark.asyncio
async def test_volcengine_doubao_provider_payload() -> None:
    fake_mp3 = b"ID3doubao"
    mock_resp = MagicMock(status_code=200)
    mock_resp.json.return_value = {"code": 3000, "data": base64.b64encode(fake_mp3).decode()}

    prov = create_provider(
        TTSConfig(provider="volcengine", api_key="tok-123", extra={"app_id": "app-999"})
    )
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_resp) as mock_post:
        res = await prov.synthesize(
            SynthesisRequest(text="风云突变", voice="zh_male_wenrouxiaoge_mars_bigtts", emotion=Emotion.SAD)
        )

    assert res.audio_bytes == fake_mp3
    sent = mock_post.call_args.kwargs["json"]
    assert sent["app"]["appid"] == "app-999"
    assert sent["audio"]["emotion"] == "sad"


@pytest.mark.asyncio
async def test_cartesia_azure_google_and_openai_compat_providers() -> None:
    # Cartesia
    mock_cart = MagicMock(status_code=200, content=b"ID3cart")
    prov_cart = create_provider(TTSConfig(provider="cartesia", api_key="cart-key", model="sonic-3.6"))
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_cart) as p:
        res = await prov_cart.synthesize(SynthesisRequest(text="Fast!", voice="v1", emotion=Emotion.HAPPY))
        assert res.audio_bytes == b"ID3cart"
        assert p.call_args.kwargs["headers"]["X-API-Key"] == "cart-key"

    # Azure SSML
    mock_az = MagicMock(status_code=200, content=b"ID3azure")
    prov_az = create_provider(TTSConfig(provider="azure", api_key="az-key", extra={"region": "japaneast"}))
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_az) as p:
        res = await prov_az.synthesize(SynthesisRequest(text="低语测试", voice="zh-CN-XiaoxiaoNeural", emotion=Emotion.WHISPER))
        assert res.audio_bytes == b"ID3azure"
        assert b'style="whispering"' in p.call_args.kwargs["content"]

    # Google Cloud
    mock_gc = MagicMock(status_code=200)
    mock_gc.json.return_value = {"audioContent": base64.b64encode(b"ID3google").decode()}
    prov_gc = create_provider(TTSConfig(provider="google_cloud", api_key="gc-key"))
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_gc):
        res = await prov_gc.synthesize(SynthesisRequest(text="Hello", voice="cmn-CN-Chirp3-HD-Charon"))
        assert res.audio_bytes == b"ID3google"

    # OpenAI-Compatible local server (no API key needed when base_url is local)
    mock_oa = MagicMock(status_code=200, content=b"ID3kokoro")
    prov_oa = create_provider(
        TTSConfig(provider="openai_compat", base_url="http://127.0.0.1:8880/v1", model="kokoro")
    )
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_oa) as p:
        res = await prov_oa.synthesize(SynthesisRequest(text="本地开源测试", voice="zm_yunjian"))
        assert res.audio_bytes == b"ID3kokoro"
        assert p.call_args.args[0] == "http://127.0.0.1:8880/v1/audio/speech"
