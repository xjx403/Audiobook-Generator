# Audiobook-Generator v2.0 — 多引擎 AI 有声书 & 多角色有声剧制作台

> 从单脚本 Edge-TTS 工具全面升级至 **阶段 3**：支持 **10 大主流语音合成 API + 本地开源 TTS**、**AI 多角色有声剧导演（跨章节角色配音表 + 11 种情绪演绎）**、**Web 制作台界面**、**并发断点续传** 与 **MP3 / 带章节书签 M4B / 同步 SRT 字幕**全格式导出。

---

## 核心特性

### 阶段 1：工业级有声书底座
- **多格式自动解析**：支持 `.txt`（自动检测 UTF-8 / GB18030 / GBK / UTF-16 编码）、`.epub`（自动提取元数据、章节与封面图）、`.md`（自动清洗 Markdown 语法）。
- **中英文标点智能断句**：彻底修复旧版按空格切分中文的 Bug，按 `。！？!?` 句界与子句自然分块，不截断句子。
- **跨平台 FFmpeg 引擎**：自动探测系统 `ffmpeg`/`ffprobe`（告别硬编码路径），支持所有不同采样率/格式的 TTS 音频无缝拼接与可选 **EBU R128 响度均衡**。
- **高可靠并发与断点续传**：异步信号量并发控制、指数退避重试、跳过已生成章节、零填充安全文件名（`0001_第一章_听雨楼.mp3`）。
- **全格式专业交付**：ID3 标签单章 `.mp3` + 带完整章节书签与封面的标准有声书 `.m4b` + 毫秒级同步字幕 `.srt` + 一键打包 `.zip`。

### 阶段 2：多引擎 TTS 适配层 + 现代化 Web Studio
- **10 大主流 TTS 引擎开箱即用**：免费 `Edge-TTS`、**MiniMax Speech 2.8 HD**、**Fish Audio (S3 Pro / Drama 3)**、**字节火山引擎·豆包语音**、**阿里通义 Qwen3-TTS**、**ElevenLabs (v4/v3)**、**Cartesia Sonic 3.6**、**Azure AI Speech (SSML)**、**Google Cloud TTS (Chirp 3 HD)**，以及万能 **OpenAI 兼容接口**（对接硅基流动、Kokoro-FastAPI、CosyVoice 3、IndexTTS-2、Chatterbox 等本地开源服务）。
- **Web 制作台**：拖拽导入书稿、在线编辑章节、实时试听任意音色/单句台词、进度可视化、内置播放器、单章重生成与内置《2026 TTS API 选型图谱》。

### 阶段 3：AI 多角色有声剧导演
- **双模式剧本导演**：
  - **零 Key 本地智能导演**：无需 LLM API Key 即可拆分中英文对话与旁白、识别说话人、推断 11 种情绪与性别/年龄。
  - **LLM AI 导演**：兼容任意 OpenAI 格式大模型（DeepSeek / OpenAI / Qwen / OpenRouter / 本地 Ollama），精准理解复杂多轮对话与隐含说话人。
- **全书一致的角色配音表（Cast Registry）**：自动为每个角色匹配专属声线，支持**同一本书里为不同角色混搭不同的 TTS 引擎**（例如 MiniMax 旁白 + Fish Audio 角色克隆 + 豆包情感配音），支持在 Web 界面逐句修改说话人、情绪与停顿。

---

## 快速开始

### 1. 环境准备
需要 Python `3.10+` 和 `ffmpeg`（已加入系统 `PATH`）：

```bash
# Ubuntu / Debian
sudo apt-get install ffmpeg

# macOS
brew install ffmpeg
```

克隆并安装项目：

```bash
git clone https://github.com/xjx403/Audiobook-Generator.git
cd Audiobook-Generator
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

如需使用商用 TTS 或 LLM 导演，复制配置模板并填写对应密钥（使用默认的免费 `Edge-TTS` + 本地规则导演可**零配置直接运行**）：

```bash
cp .env.example .env
```

### 2. 启动 Web Studio 制作台（推荐）

```bash
audiobook serve --port 8000
# 或直接运行：python generator.py serve --port 8000
```

打开浏览器访问 `http://127.0.0.1:8000`，点击右上角 **「载入多角色示范剧本」** 即可 10 秒体验完整的多角色有声剧制作流程。

### 3. 命令行（CLI）用法

```bash
# 查看全部 10 大内置 TTS API 与 7 大开源模型选型表
audiobook providers

# 查看某引擎可用音色
audiobook voices --provider minimax
audiobook voices --provider edge --live

# 阶段 1/2：单人旁白模式（默认免费 Edge-TTS，输出 MP3 + M4B + SRT + ZIP）
audiobook generate data/test.txt -o output/demo

# 阶段 3：多角色有声剧模式（零 Key 本地导演 + Edge-TTS）
audiobook generate novel.epub -o output/drama --drama

# 阶段 3 旗舰组合：DeepSeek LLM 导演 + MiniMax Speech 2.8 HD 情感配音
audiobook generate novel.txt -o output/pro_drama \
  --drama --llm --llm-model deepseek-chat \
  --provider minimax --model speech-2.8-hd --voice audiobook_male_1

# 接入本地开源模型（如 Kokoro-FastAPI / vLLM-Omni Qwen3-TTS / 硅基流动）
audiobook generate novel.txt -o output/local \
  --provider openai_compat \
  --base-url http://127.0.0.1:8880/v1 \
  --model kokoro --voice zm_yunjian

# 仅导出阶段 3 多角色剧本 JSON 供人工审校
audiobook script novel.txt -o output/scripts --llm
```

旧版入口依然兼容：直接运行 `python generator.py` 会默认转换 `data/test.txt` 到 `data/audiobook`。

---

## 支持的语音引擎详情

完整价格对比、中英文表现评估、开源自建方案与避坑指南请参阅：
👉 [2026 主流语音合成 API 与开源 TTS 选型指南](docs/TTS_PROVIDERS_GUIDE.md)

---

## 项目结构

```text
Audiobook-Generator/
├── pyproject.toml
├── .env.example
├── generator.py                          # 向下兼容入口
├── docs/TTS_PROVIDERS_GUIDE.md           # 2026 主流 TTS API & 开源模型对比指南
├── src/audiobook_generator/
│   ├── config.py                         # 统一配置与情绪枚举
│   ├── cli.py                            # 命令行工具 `audiobook`
│   ├── parsers/                          # TXT(UTF-8/GBK)/EPUB/MD 解析与智能断句
│   ├── drama/                            # 阶段 3 AI 多角色导演与跨章节角色配音表
│   ├── tts/                              # 10 大 TTS 引擎适配器 + 选型注册中心
│   ├── audio/                            # FFmpeg 引擎、异步重试断点续传流水线、M4B/SRT/ZIP 导出
│   └── web/                              # FastAPI 后端 + Web Studio 前端制作台
└── tests/                                # 单元与全链路端到端测试
```

## 运行测试

```bash
pytest -v
```

## License

MIT License. 本工具仅供学习研究与合法授权文本的语音制作使用，请遵守各语音服务商的使用条款与版权法规。
