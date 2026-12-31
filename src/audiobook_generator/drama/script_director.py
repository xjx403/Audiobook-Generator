"""Stage 3 AI Drama Director: converts raw chapter prose into multi-character emotional scripts.

Supports two engines:
1. LLM Director (any OpenAI-compatible API: DeepSeek, OpenAI, Qwen/DashScope, OpenRouter, Ollama)
2. Zero-API-key Local Heuristic Director (Chinese & English dialogue + speaker + emotion parser)
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from audiobook_generator.config import Emotion, LLMConfig
from audiobook_generator.drama.cast_manager import CastManager
from audiobook_generator.drama.models import NARRATOR_SPEAKER, ChapterScript, ScriptLine
from audiobook_generator.parsers.book_parser import Chapter
from audiobook_generator.parsers.text_chunker import smart_chunk_text

# Matches Chinese (“...”, 「...」, 『...』) and English ("...") dialogue quotes
_QUOTE_RE = re.compile(r'(“[^”\n]{1,600}”|「[^」\n]{1,600}」|『[^』\n]{1,600}』|"[^"\n]{1,600}")')

# Speech verbs indicating dialogue attribution
_ZH_SPEECH_VERBS = (
    r'说道|笑道|冷笑道|怒道|喝道|喊道|叫道|问道|答道|低声道|轻声道|叹道|惊呼道|哽咽道|大笑道|'
    r'冷哼道|沉声道|开口道|叮嘱道|补充道|提醒道|反问道|质问道|回应道|回答道|解释道|'
    r'说|问|答|喊|叫|笑|叹|道|低语|呢喃|吼|咆哮|嘶吼|叮嘱'
)

# Common action/posture/emotion markers that follow a Chinese subject name
_ZH_SUBJECT_STOP_RE = re.compile(
    r'(?:冷笑|微笑|大笑|苦笑|嗤笑|轻声|沉声|低声|大声|小声|高声|柔声|正色|肃然|焦急|急忙|连忙|'
    r'压低|突然|忽然|随即|微微|缓缓|轻轻|慢慢|默默|冷冷|静静|定定|紧跟|紧紧|握紧|抬起|低下|放下|'
    r'坐在|站在|走在|靠在|望向|看向|盯着|看着|望着|转身|回头|点头|摇头|皱眉|叹了|怒|笑|哭|喊|叫|'
    r'说|问|答|道|地|着|了|又|也|却|便|就|只|一|将|把|对|向|朝|从|在)'
)

_ZH_BEFORE_HAS_SPEECH_RE = re.compile(rf'(?:{_ZH_SPEECH_VERBS})[：:,，]?\s*$')
_ZH_AFTER_HAS_SPEECH_RE = re.compile(rf'^[\u4e00-\u9fa5，,、]{{0,28}}(?:{_ZH_SPEECH_VERBS})')

# English speaker attribution before/after quote
_EN_SPEAKER_BEFORE_RE = re.compile(
    r'([A-Z][a-zA-Z]{1,18}(?:\s+[A-Z][a-zA-Z]{1,15})?)\s+'
    r'(?:said|asked|replied|shouted|whispered|laughed|muttered|yelled|exclaimed|cried|sighed|snapped|growled|answered)\b[^a-zA-Z]*$'
)
_EN_SPEAKER_AFTER_RE = re.compile(
    r'^\s*(?:(?:said|asked|replied|shouted|whispered|laughed|muttered|yelled|exclaimed|cried|sighed|snapped|growled|answered)\s+([A-Z][a-zA-Z]{1,18})'
    r'|([A-Z][a-zA-Z]{1,18})\s+(?:said|asked|replied|shouted|whispered|laughed|muttered|yelled|exclaimed|cried|sighed|snapped|growled|answered))\b'
)

# Common pronouns / stop words that are not character names
_NON_SPEAKER_WORDS = {
    "他", "她", "它", "我", "你", "您", "大家", "众人", "人们", "有人", "那人", "这人", "二人", "两人",
    "里面", "外面", "突然", "忽然", "接着", "然后", "随即", "顿时", "此时", "这时", "角落", "窗外",
    "不由", "不禁", "轻轻", "微微", "缓缓", "冷冷", "默默", "连忙", "赶紧", "急忙", "正色", "冷笑",
    "只见", "听到", "看到", "声音", "耳边", "心中", "心里", "暗暗", "笑着", "说着", "语气", "眉眼",
    "He", "She", "They", "We", "You", "I", "It", "Someone", "The", "Then", "And", "But",
}

_FEMALE_CLUES = ("姐", "妹", "娘", "母", "婆", "奶", "姑", "嫂", "妻", "妃", "后", "女", "雪", "月", "瑶", "琳", "薇", "婷", "娜", "芳", "嫣", "璃", "灵", "晴", "柔", "小姐", "女士", "公主", "姑娘", "少女")
_MALE_CLUES = ("哥", "弟", "父", "爸", "爷", "叔", "伯", "公", "王", "帝", "帅", "少", "兄", "师父", "长老", "先生", "公子", "少年", "将军", "大侠", "渊", "轩", "宇", "浩", "峰", "龙", "虎", "雷", "战")
_ELDER_CLUES = ("老", "爷", "奶", "婆", "长老", "师父", "太上", "前辈", "掌门", "Elder", "Grandpa", "Grandma", "Master")


def _extract_zh_subject(clause: str, known_names: list[str]) -> str | None:
    """Extract a clean Chinese character name from a narration clause."""
    if not clause:
        return None
    # 1. Prefer any already-known character name appearing in the clause (last occurrence wins)
    best_known: tuple[int, str] | None = None
    for kn in known_names:
        pos = clause.rfind(kn)
        if pos != -1 and (best_known is None or pos > best_known[0]):
            best_known = (pos, kn)
    if best_known:
        return best_known[1]

    # 2. Inspect clauses from start (sentence subject in Chinese typically leads the sentence)
    sub_clauses = [c.strip() for c in re.split(r'[，,。！？；;：:]', clause) if c.strip()]
    for sc in sub_clauses:
        # Trim leading connective words
        trimmed = re.sub(r'^(?:只见|这时|此时|突然|忽然|于是|随即|紧接着|角落里|窗外|门口|一旁的|身旁的|那位|一位)', '', sc)
        m = _ZH_SUBJECT_STOP_RE.search(trimmed)
        cand = trimmed[: m.start()] if m else trimmed
        cand = _clean_speaker_candidate(cand)
        if cand and 2 <= len(cand) <= 5:
            return cand
    return None

_EMOTION_KEYWORDS: list[tuple[Emotion, tuple[str, ...]]] = [
    (Emotion.ANGRY, ("怒", "喝道", "咆哮", "嘶吼", "暴喝", "拍案", "咬牙", "斥责", "滚", "混账", "angry", "shouted", "yelled", "growled", "snapped", "furious")),
    (Emotion.WHISPER, ("低声", "轻声", "耳语", "呢喃", "喃喃", "小声", "悄声", "whisper", "muttered", "murmured", "softly")),
    (Emotion.SAD, ("哭", "泣", "哽咽", "泪", "悲", "哀", "叹了口气", "叹道", "痛苦", "绝望", "sobbed", "cried", "wept", "sighed", "sadly")),
    (Emotion.FEARFUL, ("颤抖", "惊恐", "害怕", "慌忙", "恐惧", "惨白", "发抖", "急促", "trembled", "fear", "panic", "terrified")),
    (Emotion.SURPRISED, ("惊呼", "震惊", "骇然", "大惊", "惊讶", "愣住", "不可置信", "gasped", "shocked", "exclaimed", "astonished")),
    (Emotion.SARCASTIC, ("冷笑", "嗤笑", "嘲讽", "讥讽", "不屑", "哼", "mocked", "sneered", "sarcastic")),
    (Emotion.HAPPY, ("笑道", "大笑", "微笑", "欢喜", "高兴", "欣喜", "开心", "laughed", "smiled", "cheerfully")),
    (Emotion.EXCITED, ("激动", "兴奋", "振奋", "欢呼", "高喊", "快走", "冲", "excited", "thrilled", "cheered")),
    (Emotion.TENDER, ("温柔", "柔声", "轻抚", "温和", "怜爱", "深情", "gently", "tenderly", "warmly")),
    (Emotion.SERIOUS, ("沉声", "肃然", "严肃", "郑重", "冷峻", "庄重", "gravely", "seriously", "sternly")),
]


def _infer_emotion(context: str, quote_text: str) -> Emotion:
    combined = f"{context} {quote_text}"
    for emotion, keywords in _EMOTION_KEYWORDS:
        if any(kw in combined for kw in keywords):
            return emotion
    if quote_text.count("!") + quote_text.count("！") >= 2:
        return Emotion.EXCITED
    return Emotion.NEUTRAL


def _infer_gender_age(name: str, context: str = "") -> tuple[str, str]:
    age = "elder" if any(c in name for c in _ELDER_CLUES) else "young"
    if any(c in name for c in _FEMALE_CLUES) or "她" in context:
        return ("female", age)
    if any(c in name for c in _MALE_CLUES) or "他" in context:
        return ("male", age)
    return ("neutral", age)


def _clean_speaker_candidate(raw: str | None) -> str | None:
    if not raw:
        return None
    cand = raw.strip(" ，。！？：:;；,.!?'\"“”「」")
    # Trim leading connective words from Chinese candidates
    for prefix in ("只见", "这时", "此时", "突然", "忽然", "于是", "随即", "而", "但", "可", "却", "只听"):
        if cand.startswith(prefix) and len(cand) > len(prefix) + 1:
            cand = cand[len(prefix):]
    if not cand or cand in _NON_SPEAKER_WORDS or len(cand) > 16:
        return None
    return cand


def build_narrator_script(chapter: Chapter, max_chunk_chars: int = 450) -> ChapterScript:
    """Build a clean single-narrator ChapterScript (Stage 1/2 mode)."""
    lines: list[ScriptLine] = []
    idx = 1
    if chapter.title.strip():
        lines.append(
            ScriptLine(
                id=f"ch{chapter.index:04d}_L{idx:04d}",
                speaker=NARRATOR_SPEAKER,
                text=chapter.title.strip(),
                is_dialogue=False,
                emotion=Emotion.SERIOUS,
                pause_after_ms=700,
            )
        )
        idx += 1

    for chunk in smart_chunk_text(chapter.content, max_chars=max_chunk_chars):
        lines.append(
            ScriptLine(
                id=f"ch{chapter.index:04d}_L{idx:04d}",
                speaker=NARRATOR_SPEAKER,
                text=chunk,
                is_dialogue=False,
                emotion=Emotion.NEUTRAL,
                pause_after_ms=320,
            )
        )
        idx += 1

    return ChapterScript(
        chapter_index=chapter.index,
        chapter_title=chapter.title,
        director_engine="narrator",
        lines=lines,
    )


def direct_chapter_heuristic(chapter: Chapter, cast_manager: CastManager) -> ChapterScript:
    """Zero-API-key multi-character audio drama script parser using bilingual dialogue heuristics."""
    lines: list[ScriptLine] = []
    line_idx = 1
    last_speakers: list[str] = []

    if chapter.title.strip():
        lines.append(
            ScriptLine(
                id=f"ch{chapter.index:04d}_L{line_idx:04d}",
                speaker=NARRATOR_SPEAKER,
                text=chapter.title.strip(),
                is_dialogue=False,
                emotion=Emotion.SERIOUS,
                pause_after_ms=700,
            )
        )
        cast_manager.register_character(NARRATOR_SPEAKER, increment_lines=1)
        line_idx += 1

    paragraphs = [p.strip() for p in re.split(r'\r?\n+', chapter.content) if p.strip()]
    known_names = lambda: [n for n in cast_manager.registry.characters if n != NARRATOR_SPEAKER]

    for para in paragraphs:
        matches = list(_QUOTE_RE.finditer(para))
        if not matches:
            for chunk in smart_chunk_text(para, max_chars=380):
                lines.append(
                    ScriptLine(
                        id=f"ch{chapter.index:04d}_L{line_idx:04d}",
                        speaker=NARRATOR_SPEAKER,
                        text=chunk,
                        is_dialogue=False,
                        emotion=_infer_emotion(chunk, ""),
                        pause_after_ms=320,
                    )
                )
                cast_manager.register_character(NARRATOR_SPEAKER, increment_lines=1)
                line_idx += 1
            continue

        cursor = 0
        for m in matches:
            before = para[cursor : m.start()].strip()
            quote_raw = m.group(0)
            quote_text = quote_raw[1:-1].strip()
            after_window = para[m.end() : m.end() + 60].strip()

            if before:
                lines.append(
                    ScriptLine(
                        id=f"ch{chapter.index:04d}_L{line_idx:04d}",
                        speaker=NARRATOR_SPEAKER,
                        text=before,
                        is_dialogue=False,
                        emotion=Emotion.NEUTRAL,
                        pause_after_ms=260,
                    )
                )
                cast_manager.register_character(NARRATOR_SPEAKER, increment_lines=1)
                line_idx += 1

            # Identify speaker from before-context, after-context, known cast names, or alternating dialogue
            speaker: str | None = None
            knames = known_names()
            if before and _ZH_BEFORE_HAS_SPEECH_RE.search(before):
                speaker = _extract_zh_subject(before, knames)
            if not speaker:
                m_before_en = _EN_SPEAKER_BEFORE_RE.search(before)
                if m_before_en:
                    speaker = _clean_speaker_candidate(m_before_en.group(1))
            if not speaker and after_window and re.search(rf'^[\u4e00-\u9fa5，,、]{{0,50}}(?:{_ZH_SPEECH_VERBS})', after_window):
                speaker = _extract_zh_subject(after_window, knames)
            if not speaker:
                m_after_en = _EN_SPEAKER_AFTER_RE.search(after_window)
                if m_after_en:
                    speaker = _clean_speaker_candidate(m_after_en.group(1) or m_after_en.group(2))
            if not speaker:
                # Check if any known character appears near the quote
                ctx = f"{before} {after_window}"
                for kn in knames:
                    if kn in ctx:
                        speaker = kn
                        break
            if not speaker:
                # Alternating dialogue heuristic when two speakers are conversing
                if len(last_speakers) >= 2 and last_speakers[-1] != last_speakers[-2]:
                    speaker = last_speakers[-2]
                elif last_speakers:
                    speaker = "角色B" if last_speakers[-1] != "角色B" else "角色A"
                else:
                    speaker = "角色A"

            gender, age = _infer_gender_age(speaker, f"{before} {after_window}")
            cast_manager.register_character(speaker, gender=gender, age_group=age, increment_lines=1)
            emotion = _infer_emotion(f"{before} {after_window}", quote_text)

            if quote_text:
                lines.append(
                    ScriptLine(
                        id=f"ch{chapter.index:04d}_L{line_idx:04d}",
                        speaker=speaker,
                        text=quote_text,
                        is_dialogue=True,
                        emotion=emotion,
                        pause_after_ms=420,
                    )
                )
                line_idx += 1
                last_speakers.append(speaker)

            cursor = m.end()

        tail = para[cursor:].strip()
        if tail:
            lines.append(
                ScriptLine(
                    id=f"ch{chapter.index:04d}_L{line_idx:04d}",
                    speaker=NARRATOR_SPEAKER,
                    text=tail,
                    is_dialogue=False,
                    emotion=Emotion.NEUTRAL,
                    pause_after_ms=320,
                )
            )
            cast_manager.register_character(NARRATOR_SPEAKER, increment_lines=1)
            line_idx += 1

    return ChapterScript(
        chapter_index=chapter.index,
        chapter_title=chapter.title,
        director_engine="heuristic",
        lines=lines,
    )


_LLM_SYSTEM_PROMPT = """你是一位专业的广播剧/多角色有声书AI导演。
你的任务是将输入的小说文本精确拆分为「旁白」和「角色对话」的表演剧本，严格保持原文内容不遗漏、不杜撰台词。

请严格输出合法的 JSON 对象（不要输出 Markdown 代码块之外的多余解释），格式如下：
{
  "characters": [
    {"name": "角色名", "gender": "male|female|neutral", "age_group": "child|young|adult|elder", "description": "简短人设与声音气质"}
  ],
  "lines": [
    {
      "speaker": "旁白 或 具体角色名",
      "text": "该句要朗读的原文文本（对话去掉外层引号）",
      "is_dialogue": true,
      "emotion": "neutral|happy|sad|angry|fearful|surprised|whisper|excited|tender|serious|sarcastic",
      "instruction": "可选的简短表演提示，例如：压低声音，带着一丝嘲讽"
    }
  ]
}

规则：
1. 旁白统一使用 speaker="旁白"，is_dialogue=false。
2. 对话必须根据上下文精准推断说话人姓名；如果已在「已知角色列表」中，务必复用完全一致的角色名。
3. 严禁删减或改写原文剧情，只剥离对话引号并切分说话人。
4. emotion 必须从上述 11 个枚举值中选择最贴合语境的一个。
"""


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r'^```(?:json)?\s*', '', cleaned)
        cleaned = re.sub(r'\s*```$', '', cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


async def direct_chapter_llm(
    chapter: Chapter,
    cast_manager: CastManager,
    llm_config: LLMConfig,
) -> ChapterScript:
    """Use an OpenAI-compatible LLM (DeepSeek / OpenAI / Qwen / Ollama) to produce a full multi-role drama script."""
    api_key = llm_config.resolved_api_key()
    base_url = llm_config.base_url.rstrip("/")
    is_local = "localhost" in base_url or "127.0.0.1" in base_url
    if not api_key and not is_local:
        # Gracefully fall back to zero-key heuristic director
        return direct_chapter_heuristic(chapter, cast_manager)

    lines: list[ScriptLine] = []
    line_idx = 1

    if chapter.title.strip():
        lines.append(
            ScriptLine(
                id=f"ch{chapter.index:04d}_L{line_idx:04d}",
                speaker=NARRATOR_SPEAKER,
                text=chapter.title.strip(),
                is_dialogue=False,
                emotion=Emotion.SERIOUS,
                pause_after_ms=700,
            )
        )
        cast_manager.register_character(NARRATOR_SPEAKER, increment_lines=1)
        line_idx += 1

    chunks = smart_chunk_text(chapter.content, max_chars=llm_config.max_chunk_chars)
    headers = {
        "Authorization": f"Bearer {api_key or 'ollama'}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=120.0) as client:
        for chunk in chunks:
            known = [
                f"{p.name}({p.gender},{p.age_group})"
                for n, p in cast_manager.registry.characters.items()
                if n != NARRATOR_SPEAKER
            ]
            user_prompt = (
                f"章节：{chapter.title}\n"
                f"已知角色列表：{', '.join(known) if known else '暂无'}\n\n"
                f"请拆解以下正文为有声剧 JSON：\n{chunk}"
            )
            payload: dict[str, Any] = {
                "model": llm_config.model,
                "temperature": llm_config.temperature,
                "messages": [
                    {"role": "system", "content": _LLM_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if "ollama" not in base_url:
                payload["response_format"] = {"type": "json_object"}

            try:
                resp = await client.post(f"{base_url}/chat/completions", json=payload, headers=headers)
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
                parsed = _extract_json_object(content)

                for ch_info in parsed.get("characters", []):
                    cname = str(ch_info.get("name", "")).strip()
                    if cname and cname != NARRATOR_SPEAKER:
                        cast_manager.register_character(
                            name=cname,
                            gender=str(ch_info.get("gender", "neutral")),
                            age_group=str(ch_info.get("age_group", "adult")),
                            description=str(ch_info.get("description", "")),
                            increment_lines=0,
                        )

                parsed_lines = parsed.get("lines", [])
                if not parsed_lines:
                    raise ValueError("LLM returned empty lines")

                for item in parsed_lines:
                    text = str(item.get("text", "")).strip()
                    if not text:
                        continue
                    speaker = str(item.get("speaker", NARRATOR_SPEAKER)).strip() or NARRATOR_SPEAKER
                    if speaker in ("Narrator", "narrator", "叙述者"):
                        speaker = NARRATOR_SPEAKER
                    is_dlg = bool(item.get("is_dialogue", speaker != NARRATOR_SPEAKER))
                    raw_emo = str(item.get("emotion", "neutral")).lower().strip()
                    try:
                        emotion = Emotion(raw_emo)
                    except ValueError:
                        emotion = Emotion.NEUTRAL

                    cast_manager.register_character(speaker, increment_lines=1)
                    lines.append(
                        ScriptLine(
                            id=f"ch{chapter.index:04d}_L{line_idx:04d}",
                            speaker=speaker,
                            text=text,
                            is_dialogue=is_dlg,
                            emotion=emotion,
                            pause_after_ms=420 if is_dlg else 300,
                            instruction=item.get("instruction") or None,
                        )
                    )
                    line_idx += 1
            except Exception:
                # Never lose content on single-chunk LLM failure: fall back to heuristic for this chunk
                fallback = direct_chapter_heuristic(
                    Chapter(index=chapter.index, title="", content=chunk), cast_manager
                )
                for fl in fallback.lines:
                    fl.id = f"ch{chapter.index:04d}_L{line_idx:04d}"
                    lines.append(fl)
                    line_idx += 1

    return ChapterScript(
        chapter_index=chapter.index,
        chapter_title=chapter.title,
        director_engine="llm",
        lines=lines,
    )


async def direct_chapter(
    chapter: Chapter,
    cast_manager: CastManager,
    llm_config: LLMConfig | None = None,
) -> ChapterScript:
    """Direct a chapter using LLM if enabled & configured, otherwise zero-key heuristic."""
    if llm_config and llm_config.enabled:
        return await direct_chapter_llm(chapter, cast_manager, llm_config)
    return direct_chapter_heuristic(chapter, cast_manager)
