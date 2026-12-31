# 2026 市面最强语音合成（TTS）API 与开源模型全景选型指南

本文档整理了截至 **2026 年底** 最适合用于**有声书生产、AI 多角色广播剧、网文配音与播客制作**的主流商用 API 与开源自托管模型。下列所有接口均已在 `Audiobook-Generator v2.0` 中内置即插即用的适配器。

---

## 一、10 大语音合成 API 横向对比（全部已内置接入）

| 排名/梯队 | 引擎 (`--provider`) | 推荐模型 | 中文表现 | 英文表现 | 情绪/克隆 | 参考价格（每百万字符） | 最适合场景 |
|---|---|---|---|---|---|---|---|
| **S+ 中文首选** | **MiniMax 海螺语音** (`minimax`) | `speech-2.8-hd` / `speech-2.8-turbo` | 5.0/5 呼吸感与叙事韵律全球榜首 | 4.9/5 (40+ 语种) | 9 种原生情绪 + 10 秒克隆 | 约 \$50~\$100（国内站约 ¥2~3.5/万字） | 精品中文/双语有声书、自然叹气/停顿、长篇异步合成（最高 10 万字/次） |
| **S+ 性价比之王** | **Fish Audio** (`fish_audio`) | `s3-pro` / `drama-3` / `s3-pro-free` | 5.0/5 准确率 95.8% | 4.9/5 (68+ 语种) | 原生情绪标签 + 200 万社区音色 + 克隆 | \$15/1M UTF-8 字节（**提供免费体验模型**） | 多角色有声剧（`drama-3`）、海量社区角色音色、低成本高音质批量生成 |
| **S+ 网文神器** | **字节火山引擎·豆包语音** (`volcengine`) | `volcano_tts` / `volcano_icl` | 5.0/5 番茄小说同源说书演技 | 4.5/5 | 多情感演绎 + 声音复刻 | 约 ¥1.5~¥4.5/万字 | 中文网文长篇有声书、霸总/悬疑/古风多情绪广播剧 |
| **S+ 极低价中文** | **阿里通义 Qwen3-TTS** (`qwen_tts`) | `qwen3-tts-flash` / `qwen3-tts-vc` | 5.0/5 + 四川/粤语/京味/沪语方言 | 4.7/5 | 3 秒克隆 + 自然语言造音色 | 约 ¥8/百万字（约 \$1.1/1M） | 方言特色角色、极低商用成本、同时有 Apache 2.0 开源权重可私有化 |
| **S+ 英文天花板** | **ElevenLabs** (`elevenlabs`) | `eleven_v4` / `eleven_v3` / `eleven_multilingual_v2` | 4.6/5 | 5.0/5 英文戏剧表现力全球第一 | 极强表现力 + 高保真克隆 | \$99~\$220（Flash v2.5 半价，月免 1 万字） | 英文/出海 Audible/YouTube 高端商业有声书与纪录片旁白 |
| **S 极速低延迟** | **Cartesia Sonic** (`cartesia`) | `sonic-3.6` / `sonic-3` | 4.4/5 (49 语种) | 4.9/5 | 情绪+笑声控制 + 克隆 | \$38~\$50 | 首字延迟 40~90ms，适合极速批量生成与实时语音交互 |
| **S 企业稳健** | **Microsoft Azure AI Speech** (`azure`) | `azure-neural-ssml` / `azure-dragon-hd` | 4.7/5 完整 SSML 情绪演技 | 4.8/5 DragonHD | `<mstts:express-as>` 15+ 风格 | \$16/1M（**每月免费 50 万字符**） | Edge-TTS 官方正版升级，稳定不限流，适合免费白嫖 50 万字/月 |
| **A 超低价海量** | **Google Cloud TTS** (`google_cloud`) | `chirp3-hd` / `neural2` / `standard` | 4.5/5 | 4.8/5 | Chirp 3 HD 高自然度 | Standard 仅 **\$4/1M**，Chirp 3 HD \$30/1M | 大规模多语种低成本批量生产、出海多语种矩阵 |
| **S 开源万能桥** | **OpenAI 兼容接口** (`openai_compat`) | 硅基流动 CosyVoice2 / 本地 Kokoro·Qwen3 | 取决于后端（最高 5.0） | 取决于后端（最高 4.9） | 取决于后端 | 本地部署 **\$0** / 硅基流动 ¥5~15/1M | **强烈推荐**：对接硅基流动或本地 GPU 开源模型实现零边际成本生产 |
| **Free 零门槛** | **Microsoft Edge-TTS** (`edge`) | `edge-neural` | 4.0/5 清晰稳定 | 4.2/5 | 无原生情绪（本工具提供语速/音调微调） | **完全免费（免 API Key）** | 零成本上手测试、个人日常听书 |

> **重要避坑提示（2026 年底最新动态）**：OpenAI 官方旧版 `tts-1`、`tts-1-hd`、`gpt-4o-mini-tts` 已公告于 **2027 年 1 月 6 日停服** 并向 Realtime 音频系列迁移。新项目若使用 `openai_compat` 适配器，建议直接把 `base_url` 指向 **硅基流动（`https://api.siliconflow.cn/v1`）** 或本地部署的 **Kokoro-FastAPI / vLLM-Omni (Qwen3-TTS) / CosyVoice 3**。

---

## 二、2026 最值得私有化自建的 7 大开源 TTS 模型（零边际成本）

如果你有闲置显卡（甚至纯 CPU）且需要大规模生成几百万字网文或做商业化自媒体矩阵，推荐本地部署以下开源模型并通过本项目的 `--provider openai_compat --base-url http://localhost:端口/v1` 直接调用：

1. **Qwen3-TTS (0.6B / 1.7B)** — `Apache 2.0` 可商用
   - 亮点：支持 **3 秒零样本克隆** + **Voice Design（用自然语言描述凭空捏造角色音色）**，中英日韩及中文方言均达到商用第一梯队，支持 `vLLM-Omni` 提供 OpenAI 兼容接口。
2. **CosyVoice 3 (FunAudioLLM)** — `Apache 2.0` 可商用
   - 亮点：阿里通义实验室开源，中文方言、细粒度情感指令、跨语种声音克隆极强；无显卡也可在硅基流动云端直接按量调用。
3. **IndexTTS-2 (B 站开源)** — `Apache 2.0` 可商用
   - 亮点：专为有声书与视频配音打造，支持**音色与情绪解耦控制**（用 A 的声音演 B 的情绪）与精确时长控制。
4. **Fish Audio S2-Pro / Drama 3** — Open Weights
   - 亮点：中英混读与戏剧化多角色对话表现极强。
5. **Kokoro-82M (`Kokoro-FastAPI`)** — `Apache 2.0` 可商用
   - 亮点：仅 82M 超轻参数，**纯 CPU 即可实时生成**，官方 Docker 镜像原生暴露 `/v1/audio/speech` 接口，零显卡个人电脑首选。
6. **Chatterbox (Resemble AI)** — `MIT` 可商用
   - 亮点：MIT 宽松协议，23 语种零样本克隆，支持情感夸张度参数调节。
7. **Orpheus TTS / Dia2** — `Apache 2.0` 可商用
   - 亮点：原生支持英语双人对话、笑声/停顿/叹气等副语言演出，做英文播客/YouTube 有声书体验极佳。

---

## 三、不同预算的实战组合推荐

- **0 元白嫖起步**：`Edge-TTS`（全免费） + `Azure AI Speech`（每月 50 万字符免费正版 SSML 情绪） + `Fish Audio`（`s3-pro-free` 体验模型） + 本地规则导演（零 LLM 成本）。
- **极致性价比中文多角色有声剧**（几块钱做完一本 30 万字小说）：`DeepSeek` 做阶段 3 LLM 导演（成本极低） + `阿里 Qwen3-TTS` / `Fish Audio S3 Pro` / `硅基流动 CosyVoice2` 配音。
- **精品商业级中文广播剧 / 变现级出品**：`DeepSeek / Claude` 做剧本导演 + `MiniMax Speech 2.8 HD` 做旁白 + `豆包 Seed-TTS` / `Fish Audio Drama 3` 混搭不同角色音色（本工具支持同一本书里**每个角色独立指定不同 TTS 引擎**！）。
- **出海英文有声书 / YouTube 变现**：`ElevenLabs v4`（或性价比版 `Cartesia Sonic 3.6` / `Fish Audio S3 Pro`） + 导出标准带章节书签 `.m4b` 与同步 `.srt` 字幕。
