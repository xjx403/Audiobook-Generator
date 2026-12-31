"""End-to-end integration tests: real FFmpeg MP3/M4B/SRT/ZIP pipeline + FastAPI Studio API."""

from __future__ import annotations

import asyncio
import math
import struct
import wave
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from audiobook_generator.audio import AudiobookPipeline, probe_duration_ms
from audiobook_generator.config import BookMetadata, ExportConfig, GenerationMode, TTSConfig
from audiobook_generator.parsers import Chapter
from audiobook_generator.tts.base import BaseTTSProvider, ProviderMeta, SynthesisRequest, SynthesisResult, VoiceInfo
from audiobook_generator.web import create_app


def _make_sine_wav_bytes(duration_sec: float = 0.25, freq: float = 440.0, sample_rate: int = 24000) -> bytes:
    """Generate a real valid PCM WAV tone so ffmpeg encodes genuine MP3/M4B outputs offline."""
    buf = BytesIO()
    n_samples = int(duration_sec * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_samples):
            val = int(12000 * math.sin(2.0 * math.pi * freq * i / sample_rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


class _FakeToneProvider(BaseTTSProvider):
    META = ProviderMeta(
        id="edge",
        name="Fake Tone Provider",
        category="free",
        tier="Free",
        default_model="tone",
        pricing_summary="Free",
        zh_quality="5/5",
        en_quality="5/5",
        requires_api_key=False,
    )

    def __init__(self, config: TTSConfig) -> None:
        super().__init__(config)
        self.calls: list[SynthesisRequest] = []

    @classmethod
    def preset_voices(cls) -> list[VoiceInfo]:
        return [
            VoiceInfo(id="v-narrator", name="Narrator", gender="male", role_hint="narrator"),
            VoiceInfo(id="v-female", name="Female", gender="female", role_hint="young_female"),
            VoiceInfo(id="v-male", name="Male", gender="male", role_hint="young_male"),
        ]

    async def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        self.calls.append(request)
        freq = 330.0 if "female" in request.voice else 220.0
        return SynthesisResult(
            audio_bytes=_make_sine_wav_bytes(0.22, freq=freq),
            audio_format="wav",
            provider="edge",
            voice=request.voice,
        )


@pytest.mark.asyncio
async def test_stage3_pipeline_exports_mp3_m4b_srt_zip_and_resumes(tmp_path: Path) -> None:
    fake_provider = _FakeToneProvider(TTSConfig(provider="edge", voice="v-narrator"))
    chapters = [
        Chapter(
            index=1,
            title="第一章 听雨楼",
            content='林渊冷笑道：“阁下是谁？”\n“我是苏沐雪。”苏沐雪轻声道。',
        ),
        Chapter(
            index=2,
            title="第二章 夜行",
            content="窗外大雨滂沱，二人悄然离去。",
        ),
    ]

    pipeline = AudiobookPipeline(
        tts_config=TTSConfig(provider="edge", voice="v-narrator"),
        export_config=ExportConfig(export_mp3=True, export_m4b=True, export_srt=True, resume=True),
        metadata=BookMetadata(title="听雨楼测试", author="测试作者"),
        mode=GenerationMode.DRAMA,
    )

    with patch("audiobook_generator.audio.pipeline.create_provider", return_value=fake_provider):
        prog = await pipeline.run(chapters=chapters, output_dir=tmp_path)

    assert prog.status == "completed"
    assert prog.completed_chapters == 2
    assert prog.m4b_file and Path(prog.m4b_file).exists()
    assert prog.zip_file and Path(prog.zip_file).exists()
    assert await probe_duration_ms(Path(prog.m4b_file)) > 500

    # Verify SRT contains speaker tags in drama mode
    srt_text = Path(prog.chapters[0].srt_file).read_text(encoding="utf-8")
    assert "00:00:00,000 -->" in srt_text
    assert "[林渊]" in srt_text or "[苏沐雪]" in srt_text

    # Verify resume skips already generated chapters cleanly
    calls_before = len(fake_provider.calls)
    with patch("audiobook_generator.audio.pipeline.create_provider", return_value=fake_provider):
        prog2 = await pipeline.run(chapters=chapters, output_dir=tmp_path)
    assert all(c.status == "skipped" for c in prog2.chapters)
    assert len(fake_provider.calls) == calls_before


def test_fastapi_web_studio_full_workflow(tmp_path: Path) -> None:
    app = create_app(workspace_dir=tmp_path)
    client = TestClient(app)

    # 1. Health & Providers Catalog
    assert client.get("/api/health").status_code == 200
    prov_data = client.get("/api/providers").json()
    assert len(prov_data["providers"]) == 10
    assert len(prov_data["open_source_models"]) >= 7

    # 2. Load sample text & create project
    sample = client.get("/api/sample-text").json()
    create_resp = client.post("/api/projects/from-text", json=sample)
    assert create_resp.status_code == 200
    proj = create_resp.json()
    pid = proj["id"]
    assert len(proj["chapters"]) == 2

    # 3. Stage 3 Direct multi-character drama script
    dir_resp = client.post(f"/api/projects/{pid}/direct", json={"llm_config": {"enabled": False}})
    assert dir_resp.status_code == 200
    directed = dir_resp.json()
    assert "林渊" in directed["cast"]["characters"]
    assert "苏沐雪" in directed["cast"]["characters"]
    assert len(directed["scripts"]["1"]["lines"]) >= 5

    # 4. Preview & Generate via mocked tone provider (real ffmpeg packaging!)
    fake_provider = _FakeToneProvider(TTSConfig(provider="edge", voice="v-narrator"))
    with (
        patch("audiobook_generator.web.app.create_provider", return_value=fake_provider),
        patch("audiobook_generator.audio.pipeline.create_provider", return_value=fake_provider),
    ):
        prev_resp = client.post("/api/preview", json={"text": "试听一句", "provider": "edge", "voice": "v-narrator"})
        assert prev_resp.status_code == 200
        assert len(prev_resp.content) > 100

        gen_resp = client.post(f"/api/projects/{pid}/generate", json={"mode": "drama"})
        assert gen_resp.status_code == 200

    # TestClient executes FastAPI BackgroundTasks synchronously before returning
    prog = client.get(f"/api/projects/{pid}/progress").json()
    assert prog["status"] == "completed"
    assert prog["m4b_file"] is not None

    # 5. Verify downloads (chapter MP3, SRT, M4B, ZIP)
    assert client.get(f"/api/projects/{pid}/download?kind=chapter&index=1").status_code == 200
    assert client.get(f"/api/projects/{pid}/download?kind=srt&index=1").status_code == 200
    assert client.get(f"/api/projects/{pid}/download?kind=m4b").status_code == 200
    assert client.get(f"/api/projects/{pid}/download?kind=zip").status_code == 200

    # 6. Verify static Web Studio UI serves cleanly
    index_resp = client.get("/")
    assert index_resp.status_code == 200
    assert "Audiobook Studio" in index_resp.text
