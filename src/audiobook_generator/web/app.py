"""FastAPI backend for Audiobook-Generator v2.0 Studio."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from audiobook_generator import __version__
from audiobook_generator.audio.pipeline import AudiobookPipeline, PipelineProgress
from audiobook_generator.config import (
    BookMetadata,
    Emotion,
    ExportConfig,
    GenerationMode,
    LLMConfig,
    TTSConfig,
    get_workspace_dir,
)
from audiobook_generator.drama.cast_manager import CastManager
from audiobook_generator.drama.models import CastRegistry, ChapterScript, CharacterProfile
from audiobook_generator.drama.script_director import direct_chapter
from audiobook_generator.parsers.book_parser import Chapter, decode_text_bytes, parse_book_file, parse_text_string
from audiobook_generator.tts.base import SynthesisRequest
from audiobook_generator.tts.registry import (
    OPEN_SOURCE_TTS_CATALOG,
    create_provider,
    list_provider_catalog,
)


class StudioProject(BaseModel):
    """Persistent studio project aggregating book chapters, Stage 3 cast/scripts, configs, and progress."""

    id: str
    metadata: BookMetadata
    source_format: str = "txt"
    mode: GenerationMode = GenerationMode.DRAMA
    tts_config: TTSConfig = Field(default_factory=TTSConfig)
    llm_config: LLMConfig = Field(default_factory=LLMConfig)
    export_config: ExportConfig = Field(default_factory=ExportConfig)
    chapters: list[Chapter] = Field(default_factory=list)
    cast: CastRegistry = Field(default_factory=CastRegistry)
    scripts: dict[int, ChapterScript] = Field(default_factory=dict)
    progress: PipelineProgress = Field(default_factory=PipelineProgress)


class TextImportRequest(BaseModel):
    title: str = "未命名有声书"
    author: str = "佚名"
    text: str
    source_format: str = "txt"
    custom_regex: str | None = None


class SettingsUpdateRequest(BaseModel):
    metadata: BookMetadata | None = None
    mode: GenerationMode | None = None
    tts_config: TTSConfig | None = None
    llm_config: LLMConfig | None = None
    export_config: ExportConfig | None = None
    chapters: list[Chapter] | None = None
    remap_cast_voices: bool = False


class DirectRequest(BaseModel):
    chapter_indices: list[int] | None = None
    llm_config: LLMConfig | None = None


class CastUpdateRequest(BaseModel):
    characters: dict[str, CharacterProfile]


class GenerateRequest(BaseModel):
    force_chapters: list[int] | None = None
    tts_config: TTSConfig | None = None
    export_config: ExportConfig | None = None
    mode: GenerationMode | None = None


class PreviewRequest(BaseModel):
    text: str = "风雪夜归人，长剑出鞘的刹那，整个茶楼鸦雀无声。"
    provider: str = "edge"
    model: str | None = None
    voice: str = "zh-CN-YunyangNeural"
    speed: float = 1.0
    volume: float = 1.0
    pitch: int = 0
    emotion: Emotion = Emotion.NEUTRAL
    instruction: str | None = None
    api_key: str | None = None
    base_url: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class ProjectStore:
    """Disk-backed project store inside workspace directory."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or get_workspace_dir()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._cache: dict[str, StudioProject] = {}
        self._tasks: dict[str, asyncio.Task[Any]] = {}

    def project_dir(self, project_id: str) -> Path:
        p = self.base_dir / project_id
        p.mkdir(parents=True, exist_ok=True)
        return p

    def output_dir(self, project_id: str) -> Path:
        p = self.project_dir(project_id) / "output"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def save(self, project: StudioProject) -> None:
        self._cache[project.id] = project
        state_file = self.project_dir(project.id) / "project.json"
        # Persist without leaking transient raw API keys to disk
        safe_project = project.model_copy(deep=True)
        safe_project.tts_config.api_key = None
        safe_project.llm_config.api_key = None
        state_file.write_text(safe_project.model_dump_json(indent=2), encoding="utf-8")

    def get(self, project_id: str) -> StudioProject:
        if project_id in self._cache:
            return self._cache[project_id]
        state_file = self.base_dir / project_id / "project.json"
        if not state_file.exists():
            raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
        proj = StudioProject.model_validate_json(state_file.read_text(encoding="utf-8"))
        self._cache[project_id] = proj
        return proj

    def list_projects(self) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for entry in sorted(self.base_dir.iterdir(), reverse=True):
            state_file = entry / "project.json"
            if entry.is_dir() and state_file.exists():
                try:
                    proj = self.get(entry.name)
                    results.append(
                        {
                            "id": proj.id,
                            "title": proj.metadata.title,
                            "author": proj.metadata.author,
                            "chapter_count": len(proj.chapters),
                            "mode": proj.mode.value,
                            "provider": proj.tts_config.provider,
                            "status": proj.progress.status,
                        }
                    )
                except Exception:
                    continue
        return results


SAMPLE_DRAMA_TEXT = """第一章 听雨楼

细雨打在听雨楼的青瓦上，茶香混着淡淡的铁锈味在空气中弥漫。

林渊坐在窗边，缓缓放下茶杯，冷笑一声道：“阁下跟了在下三条街，连一口热茶都不打算喝吗？”

角落里走出一位身披玄色斗篷的少女，她摘下兜帽，眉眼间带着几分警惕。

“林公子果然好耳力。”苏沐雪压低声音轻声说道，“今夜子时，黑风寨的人会对城南粮仓动手，我需要你帮我拦住领头的三当家。”

林渊微微一愣，随即正色问道：“苏姑娘，你我素昧平生，凭什么相信在下会替你趟这浑水？”

“就凭这个！”苏沐雪突然将一枚刻着青龙纹的玉佩拍在桌上，语气焦急地喊道，“这是你师父当年留下的信物，他老人家现在正被困在黑风峡！”

窗外惊雷炸响，林渊瞳孔骤缩，霍然起身。

第二章 夜行黑风峡

夜色如墨，山道泥泞不堪。

“前面就是黑风峡谷口了，大家脚步放轻点！”白发长老沉声叮嘱道，“切莫惊动山崖上的暗哨。”

苏沐雪紧跟在林渊身后，轻声问：“林渊，等会儿真打起来，你有几成把握？”

林渊握紧剑柄，嘴角扬起一抹自信的笑意，笑道：“放心，区区山匪，还留不住我。”
"""


def create_app(workspace_dir: Path | None = None) -> FastAPI:
    app = FastAPI(
        title="Audiobook Studio v2.0",
        version=__version__,
        description="Multi-Engine AI Audiobook & Multi-Character Audio Drama Studio",
    )
    store = ProjectStore(workspace_dir)
    app.state.store = store

    static_dir = Path(__file__).parent / "static"

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/providers")
    async def get_providers() -> dict[str, Any]:
        return {
            "providers": list_provider_catalog(),
            "open_source_models": [m.model_dump() for m in OPEN_SOURCE_TTS_CATALOG],
            "emotions": [e.value for e in Emotion],
        }

    @app.get("/api/providers/{provider_id}/voices")
    async def get_provider_voices(provider_id: str) -> dict[str, Any]:
        try:
            provider = create_provider(TTSConfig(provider=provider_id))
            voices = await provider.list_voices()
            return {"provider": provider_id, "voices": [v.model_dump() for v in voices]}
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/preview")
    async def preview_voice(req: PreviewRequest) -> Response:
        if not req.text.strip():
            raise HTTPException(status_code=400, detail="Preview text cannot be empty.")
        try:
            cfg = TTSConfig(
                provider=req.provider,
                model=req.model,
                voice=req.voice,
                speed=req.speed,
                volume=req.volume,
                pitch=req.pitch,
                api_key=req.api_key,
                base_url=req.base_url,
                extra=req.extra,
            )
            provider = create_provider(cfg)
            syn = await provider.synthesize(
                SynthesisRequest(
                    text=req.text[:400],
                    voice=req.voice,
                    model=req.model,
                    speed=req.speed,
                    volume=req.volume,
                    pitch=req.pitch,
                    emotion=req.emotion,
                    instruction=req.instruction,
                    extra=req.extra,
                )
            )
            media = "audio/wav" if syn.audio_format == "wav" else "audio/mpeg"
            return Response(content=syn.audio_bytes, media_type=media)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/sample-text")
    async def sample_text() -> dict[str, str]:
        return {
            "title": "听雨楼夜话（多角色示范剧本）",
            "author": "Audiobook Studio Demo",
            "text": SAMPLE_DRAMA_TEXT,
        }

    @app.get("/api/projects")
    async def list_projects() -> dict[str, Any]:
        return {"projects": store.list_projects()}

    @app.post("/api/projects/from-text")
    async def create_project_from_text(req: TextImportRequest) -> StudioProject:
        parsed = parse_text_string(
            req.text,
            book_title=req.title,
            source_format=req.source_format,
            custom_regex=req.custom_regex,
        )
        if not parsed.chapters:
            raise HTTPException(status_code=400, detail="未能从文本中解析出有效内容。")
        pid = uuid.uuid4().hex[:10]
        tts_cfg = TTSConfig()
        cast = CastRegistry(default_provider=tts_cfg.provider, narrator_voice=tts_cfg.voice)
        CastManager(cast)
        project = StudioProject(
            id=pid,
            metadata=BookMetadata(title=req.title or parsed.title, author=req.author or parsed.author),
            source_format=parsed.source_format,
            tts_config=tts_cfg,
            chapters=parsed.chapters,
            cast=cast,
        )
        store.save(project)
        return project

    @app.post("/api/projects/upload")
    async def upload_book_file(
        file: UploadFile = File(...),
        title: str | None = Form(default=None),
        author: str | None = Form(default=None),
        custom_regex: str | None = Form(default=None),
    ) -> StudioProject:
        filename = file.filename or "book.txt"
        suffix = Path(filename).suffix.lower()
        if suffix not in (".txt", ".md", ".markdown", ".epub"):
            raise HTTPException(status_code=400, detail="仅支持 .txt / .md / .epub 格式电子书。")

        pid = uuid.uuid4().hex[:10]
        pdir = store.project_dir(pid)
        raw_bytes = await file.read()
        saved_path = pdir / f"source{suffix}"
        saved_path.write_bytes(raw_bytes)

        if suffix == ".epub":
            parsed = parse_book_file(saved_path)
        else:
            decoded = decode_text_bytes(raw_bytes)
            fmt = "md" if suffix in (".md", ".markdown") else "txt"
            parsed = parse_text_string(decoded, book_title=Path(filename).stem, source_format=fmt, custom_regex=custom_regex)

        if not parsed.chapters:
            raise HTTPException(status_code=400, detail="解析失败：文件中未找到可朗读的文本内容。")

        cover_path: str | None = None
        if parsed.cover_bytes:
            cpath = pdir / "cover.jpg"
            cpath.write_bytes(parsed.cover_bytes)
            cover_path = str(cpath)

        tts_cfg = TTSConfig()
        cast = CastRegistry(default_provider=tts_cfg.provider, narrator_voice=tts_cfg.voice)
        CastManager(cast)
        project = StudioProject(
            id=pid,
            metadata=BookMetadata(
                title=title or parsed.title,
                author=author or parsed.author,
                cover_path=cover_path,
            ),
            source_format=parsed.source_format,
            tts_config=tts_cfg,
            chapters=parsed.chapters,
            cast=cast,
        )
        store.save(project)
        return project

    @app.get("/api/projects/{project_id}")
    async def get_project(project_id: str) -> StudioProject:
        return store.get(project_id)

    @app.put("/api/projects/{project_id}/settings")
    async def update_project_settings(project_id: str, req: SettingsUpdateRequest) -> StudioProject:
        proj = store.get(project_id)
        if req.metadata is not None:
            proj.metadata = req.metadata
        if req.mode is not None:
            proj.mode = req.mode
        if req.tts_config is not None:
            old_provider = proj.tts_config.provider
            proj.tts_config = req.tts_config
            if req.remap_cast_voices or old_provider != req.tts_config.provider:
                cm = CastManager(proj.cast)
                cm.reassign_for_provider(req.tts_config.provider, req.tts_config.voice)
        if req.llm_config is not None:
            proj.llm_config = req.llm_config
        if req.export_config is not None:
            proj.export_config = req.export_config
        if req.chapters is not None:
            proj.chapters = req.chapters
        store.save(proj)
        return proj

    @app.post("/api/projects/{project_id}/direct")
    async def direct_project_drama(project_id: str, req: DirectRequest) -> StudioProject:
        proj = store.get(project_id)
        if req.llm_config is not None:
            proj.llm_config = req.llm_config

        proj.mode = GenerationMode.DRAMA
        cm = CastManager(proj.cast)
        target_set = set(req.chapter_indices) if req.chapter_indices else None

        for ch in proj.chapters:
            if target_set is not None and ch.index not in target_set:
                continue
            if not ch.enabled and target_set is None:
                continue
            script = await direct_chapter(ch, cm, proj.llm_config)
            proj.scripts[ch.index] = script

        store.save(proj)
        return proj

    @app.put("/api/projects/{project_id}/cast")
    async def update_cast(project_id: str, req: CastUpdateRequest) -> StudioProject:
        proj = store.get(project_id)
        proj.cast.characters = req.characters
        store.save(proj)
        return proj

    @app.put("/api/projects/{project_id}/chapters/{chapter_index}/script")
    async def update_chapter_script(project_id: str, chapter_index: int, script: ChapterScript) -> StudioProject:
        proj = store.get(project_id)
        proj.scripts[chapter_index] = script
        cm = CastManager(proj.cast)
        for line in script.lines:
            if line.speaker not in proj.cast.characters:
                cm.register_character(line.speaker, increment_lines=1)
        store.save(proj)
        return proj

    @app.post("/api/projects/{project_id}/generate")
    async def start_generation(
        project_id: str,
        req: GenerateRequest,
        background_tasks: BackgroundTasks,
    ) -> dict[str, Any]:
        proj = store.get(project_id)
        if proj.progress.status == "running":
            raise HTTPException(status_code=409, detail="该项目正在合成中，请稍候。")

        if req.tts_config is not None:
            proj.tts_config = req.tts_config
        if req.export_config is not None:
            proj.export_config = req.export_config
        if req.mode is not None:
            proj.mode = req.mode

        proj.progress = PipelineProgress(
            status="running",
            total_chapters=sum(1 for c in proj.chapters if c.enabled),
            completed_chapters=0,
            message="正在启动音频合成流水线...",
        )
        store.save(proj)

        async def _run_job() -> None:
            pipeline = AudiobookPipeline(
                tts_config=proj.tts_config,
                export_config=proj.export_config,
                metadata=proj.metadata,
                mode=proj.mode,
                llm_config=proj.llm_config,
                cast_registry=proj.cast,
            )

            def _cb(prog: PipelineProgress) -> None:
                proj.progress = prog

            try:
                final_prog = await pipeline.run(
                    chapters=proj.chapters,
                    output_dir=store.output_dir(project_id),
                    scripts=proj.scripts if proj.mode == GenerationMode.DRAMA else None,
                    force_chapters=set(req.force_chapters) if req.force_chapters else None,
                    on_progress=_cb,
                )
                proj.progress = final_prog
            except Exception as exc:
                proj.progress.status = "failed"
                proj.progress.message = f"流水线异常终止: {exc}"
            finally:
                store.save(proj)

        background_tasks.add_task(_run_job)
        return {"status": "started", "project_id": project_id}

    @app.get("/api/projects/{project_id}/progress")
    async def get_progress(project_id: str) -> PipelineProgress:
        return store.get(project_id).progress

    @app.get("/api/projects/{project_id}/download")
    async def download_output(
        project_id: str,
        kind: str = Query(..., pattern="^(chapter|srt|m4b|zip)$"),
        index: int | None = Query(default=None),
    ) -> FileResponse:
        proj = store.get(project_id)
        if kind == "m4b":
            if not proj.progress.m4b_file or not Path(proj.progress.m4b_file).exists():
                raise HTTPException(status_code=404, detail="M4B 文件尚未生成。")
            p = Path(proj.progress.m4b_file)
            return FileResponse(p, media_type="audio/mp4", filename=p.name)

        if kind == "zip":
            if not proj.progress.zip_file or not Path(proj.progress.zip_file).exists():
                raise HTTPException(status_code=404, detail="ZIP 压缩包尚未生成。")
            p = Path(proj.progress.zip_file)
            return FileResponse(p, media_type="application/zip", filename=p.name)

        if index is None:
            raise HTTPException(status_code=400, detail="下载章节文件需要提供 index 参数。")
        match = next((c for c in proj.progress.chapters if c.chapter_index == index), None)
        if not match:
            raise HTTPException(status_code=404, detail=f"未找到第 {index} 章输出记录。")

        target_str = match.mp3_file if kind == "chapter" else match.srt_file
        if not target_str or not Path(target_str).exists():
            raise HTTPException(status_code=404, detail=f"第 {index} 章的 {kind} 文件不存在。")
        p = Path(target_str)
        media = "audio/mpeg" if kind == "chapter" else "text/plain; charset=utf-8"
        return FileResponse(p, media_type=media, filename=p.name)

    if static_dir.exists():
        app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")

    return app


app = create_app()
