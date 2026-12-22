"""Bounded repair generation with source validation and scoped manual excerpts."""
import re
import time
from repair_grounding import SOURCE_CITATION, strip_source_citations
from repair_text import source_warnings, brief_spoken_reply, source_check_groups, source_check_excerpt


def manual_source_reply(grounding, *, full=False):
    """Show scoped manual excerpts when generation fails after retrieval succeeded."""
    blocks = []
    seen_warnings = set()
    for section in grounding.get("sections", []):
        ids = set(section["line_ids"])
        lines = [line for line in grounding.get("context_lines", []) if line.get("id") in ids]
        if full:
            excerpt = "\n".join(str(line.get("text") or "") for line in lines).strip()
        else:
            excerpt = source_check_excerpt(lines)
        if not excerpt:
            continue
        if not full:
            warnings = [notice for notice in source_warnings(lines) if notice not in seen_warnings]
            seen_warnings.update(warnings)
            excerpt = "\n".join(warnings + [excerpt])
        pages = ",".join(map(str, section.get("pages", [])))
        label = section["title"] + (f"（PDF 第 {pages} 頁）" if pages else "")
        blocks.append(label + "\n" + excerpt)
    if blocks:
        note = ("以下為手冊原文，請依原文操作條件與判定查閱。" if full else
                "以下為手冊檢查項目摘錄，操作條件與判定請查閱原文。")
        return "已找到相關手冊內容。" + note + "\n" + "\n\n".join(blocks)
    sources = "；".join(f"{s['title']}（PDF 第 {','.join(map(str, s.get('pages', [])))} 頁）"
                       for s in grounding.get("sections", []))
    return "目前無法產生通過來源檢查的維修建議，請查閱手冊原文。" + ("\n來源：" + sources if sources else "")


def restore_section_headings(answer, grounding):
    """Recover missing headings from unambiguous citations, not model spelling."""
    sections = grounding.get("sections", [])
    if len(sections) < 2 or all(s["title"] in answer for s in sections):
        return answer
    owners = {line_id: index for index, section in enumerate(sections)
              for line_id in section["line_ids"]}
    grouped = [[] for _ in sections]
    pending = []
    for line in answer.splitlines():
        if not line.strip():
            continue
        cited = set(SOURCE_CITATION.findall(line))
        if not cited:
            # Preserve short headings with the following paragraph. Never
            # silently discard an uncited procedural sentence.
            heading = line.strip().strip("#* ")
            if len(heading) > 45 or re.search(r"[。！？]|檢查|拆開|量測|更換|修理", heading):
                return answer
            pending.append(line)
            continue
        if cited - owners.keys():
            return answer
        section_ids = {owners[citation] for citation in cited}
        if len(section_ids) != 1:
            return answer
        index = section_ids.pop()
        # An explicitly named source section must not contradict its citations.
        block = "\n".join(pending + [line])
        if any(s["title"] in block and i != index for i, s in enumerate(sections)):
            return answer
        grouped[index].extend(pending + [line])
        pending = []
    if pending or not all(grouped):
        return answer
    print("[REPAIR/LLM] 已依引用補上正式章節標題", flush=True)
    return "\n\n".join(s["title"] + "\n" + "\n".join(lines)
                         for s, lines in zip(sections, grouped))


def validate_answer(answer, grounding):
    allowed = {line["id"] for line in grounding.get("context_lines", [])}
    cited = set(SOURCE_CITATION.findall(answer))
    if not answer.strip():
        return "empty_generation"
    if cited - allowed:
        return "unknown_citation"
    if not cited:
        return "missing_citations"
    for section in grounding.get("sections", []):
        if not cited.intersection(section["line_ids"]):
            return "missing_section_citation"
    sections = grounding.get("sections", [])
    if len(sections) > 1:
        positions = [(answer.find(s["title"]), s) for s in sections]
        if any(position < 0 for position, _ in positions):
            return "missing_section_heading"
        positions.sort(key=lambda item: item[0])
        for index, (start, section) in enumerate(positions):
            end = positions[index + 1][0] if index + 1 < len(positions) else len(answer)
            section_cited = set(SOURCE_CITATION.findall(answer[start:end]))
            if not section_cited or section_cited - set(section["line_ids"]):
                return "cross_section_citation"
    # Require evidence on each substantive paragraph, not only at the end.
    for paragraph in answer.splitlines():
        plain = strip_source_citations(paragraph).strip()
        if len(plain) > 45 and not SOURCE_CITATION.search(paragraph):
            return "uncited_paragraph"
    return "ok"


_SAFETY_TOPIC = re.compile(
    r"高壓|電池|煞車|剎車|馬達|電流|絕緣|充電|驅動|動力|油門|逆變|變頻|壓縮機|PTC|MCU|OBC|VCU|DC|"
    r"high.?voltage|battery|brake|motor|current|insulation|charg|inverter|throttle",
    re.IGNORECASE,
)
_MODEL_DISCLAIMER = re.compile(r"技師|technician|professional|切勿自行|務必交由", re.IGNORECASE)
SAFETY_REMINDERS = {
    "zh": "此問題涉及高壓電或行車安全系統，請交由專業技師處理。",
    "en": " This involves high-voltage or safety-critical systems; have a qualified technician handle it.",
}


GENERAL_KNOWLEDGE_NOTES = {
    "zh": "維修手冊沒有相關內容，以下依一般常識回答，僅供參考。",
    "en": "The repair manual has no matching content; the following is general guidance for reference only.",
}


def general_knowledge_answer(generate_text, question, *, language="zh", manual_title=None, manual_items="",
                             on_text=None):
    """RAG has nothing usable: the LLM must still answer, from general vehicle knowledge.

    Returns "" only when the LLM itself is unavailable or returns nothing.
    """
    if generate_text is None:
        return ""
    english = language == "en"
    if manual_title:
        note = (f"The manual section \"{manual_title}\" only has headings and no procedure; "
                "the following is general guidance for reference only." if english else
                f"維修手冊的「{manual_title}」章節只有標題，沒有載明查修步驟，以下依一般常識回答，僅供參考。")
    else:
        note = GENERAL_KNOWLEDGE_NOTES["en" if english else "zh"]
    # 安全提醒由程式依主題決定是否附加；小模型會把條件式提醒套到每個問題（例如雨刷、音響）。
    system = (
        "You are an in-car repair assistant for an electric vehicle. The repair manual has no usable "
        "content for this question, so answer from general automotive and EV repair knowledge in plain "
        "English, at most two sentences: likely causes, then what the user can check safely. "
        "Do not add safety disclaimers. No Markdown or numbering."
        if english else
        "你是電動車的車載維修助理。維修手冊沒有這個問題可用的內容，請依一般汽車與電動車維修常識，"
        "用繁體中文純文字回答，兩句以內：先說可能原因，再說使用者可以安全自行確認的項目。"
        "不要寫安全提醒或交由技師的句子。不使用 Markdown 或編號。"
    )
    topic = f"{question} {manual_title or ''}"
    safety_related = bool(_SAFETY_TOPIC.search(topic))
    user = f"問題：{question}"
    if manual_title:
        user += f"\n手冊中相關的章節標題：{manual_title}"
        if manual_items:
            user += f"（手冊只列出：{manual_items}）"
    try:
        prompts = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        if on_text is not None:
            result = generate_text(prompts, on_text=lambda partial: on_text(
                note + "\n" + re.sub(r"[*#`]+", "", str(partial or "")).strip()))
        else:
            result = generate_text(prompts)
        answer = re.sub(r"\s+", " ", str(result.get("answer") or "")).strip()
        answer = re.sub(r"[*#`]+", "", answer)
        if result.get("finish_reason") == "length" and re.search(r"[。！？.!?]", answer):
            # Never end on half a sentence.
            answer = re.match(r"^(.*[。！？.!?])", answer).group(1)
    except Exception as exc:
        print(f"[REPAIR/LLM] general_knowledge generation_failed={exc}", flush=True)
        return ""
    # Drop disclaimer sentences the model adds anyway; the program decides below.
    sentences = re.findall(r"[^。！？.!?]+[。！？.!?]?", answer)
    kept = [s for s in sentences if not _MODEL_DISCLAIMER.search(s)]
    answer = "".join(kept).strip() or answer
    if answer and safety_related:
        answer += SAFETY_REMINDERS["en" if english else "zh"]
    print(f"[REPAIR/LLM] general_knowledge manual_title={manual_title!r}, chars={len(answer)}, "
          f"safety_reminder={safety_related}", flush=True)
    return note + "\n" + answer if answer else ""


def headings_only_answer(generate_text, grounding, question, *, language="zh", on_text=None):
    """Manual chapter has headings but no procedure: the LLM answers from general knowledge.

    The heading string is never read out verbatim. Only if the LLM is unavailable
    does a fixed sentence state that the manual has no steps.
    """
    title = str(grounding.get("section_title") or "").strip() or "此章節"
    lines = list(grounding.get("context_lines") or [])
    source_text = " ".join(str(line.get("text") or "") for line in lines)
    answer = general_knowledge_answer(
        generate_text, question, language=language, manual_title=title, manual_items=source_text,
        on_text=(lambda partial: on_text(title + "\n" + partial)) if on_text is not None else None)
    fixed = f"維修手冊的「{title}」章節只有標題，沒有載明查修步驟，請查閱完整維修手冊。"
    return title + "\n" + (answer or fixed)


def generate_section_answers(generate, grounding, question, generate_text=None, *, language="zh",
                             on_text=None):
    """Generate each candidate independently so one long section cannot crowd out another.

    `on_text(display)` receives the whole answer-so-far while the LLM decodes (逐字輸出).
    """
    if grounding.get("content_status") == "headings_only":
        return headings_only_answer(generate_text, grounding, question, language=language, on_text=on_text)
    answers = []
    seen_warnings = set()
    full = bool(re.search(r"完整|全部|所有步驟", question))
    for section in grounding.get("sections", []):
        ids = set(section["line_ids"])
        lines = [line for line in grounding["context_lines"] if line["id"] in ids]
        context = "\n".join(f"[{line['id']}] {line['text']}" for line in lines)
        scope = {**grounding, "sections": [section], "context_lines": lines}
        instructions = (
            "你是維修手冊助理，只根據本次章節回答，不推測。使用繁體中文。"
            "每項建議必須引用本次資料的來源編號。"
            "只說本章對應元件；標題由程式處理，不要自行寫標題。"
            "警告與注意由程式完整保留，回答不要重複警告。不得把使用者說有電當成已完成量測。"
            "不得把下一步判定改寫成直接更換零件。"
        )
        # 維修手冊的檢查方向必須全部列出，不可由模型挑選（2026-11-23 起）。
        instructions += ("使用者要求完整流程，請保留步驟及判定分支。" if full else
                         "依序列出本章手冊的全部檢查方向，每項一句、文字精簡，不可省略、合併或自行新增。"
                         "每項須寫出檢查對象與手冊列出的具體異常或狀態，不可只照抄檢查標題。"
                         "不給更換或修理零件的結論、不改寫OK/NG或是/否判定；只說要檢查的項目。"
                         "不要照抄保險絲表格或判定分支。")
        prompts = [{"role": "system", "content": instructions},
                   {"role": "user", "content":
                    f"章節：{section['title']}\n資料：\n{context}\n\n問題：{question}"}]
        print(f"[REPAIR/LLM] section={section['title']}", flush=True)
        section_stream = None
        if on_text is not None:
            done = "\n\n".join(answers)
            section_stream = (lambda partial, done=done, title=section["title"]:
                              on_text((done + "\n\n" if done else "") + title + "\n" + partial))
        answer = generate_repair_answer(generate, prompts, scope, concise=not full, max_attempts=1,
                                        on_text=section_stream)
        # A short model answer must not suppress an explicit source warning.
        notices = source_warnings(lines)
        warnings = [notice for notice in notices if notice not in seen_warnings and notice not in answer]
        seen_warnings.update(notices)
        if warnings:
            answer = "\n".join(warnings) + "\n" + answer
        answers.append(answer if answer.startswith("已找到相關手冊內容。") else section["title"] + "\n" + answer)
    return "\n\n".join(answers)


def _complete_directions(answer, lines):
    """Keep every manual check direction: LLM items in manual order, missing ones from the manual text."""
    ranges = _direction_ranges(lines)
    if not ranges:
        return answer
    # PDF line wraps leave spaces inside Chinese words ("短路 到搭鐵"); join them back.
    excerpt = [re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])", "", re.sub(r"^\d+\.\s*", "", row))
               for row in source_check_excerpt(lines).splitlines()]
    items = [re.sub(r"^\d+[.、．)]\s*", "", row).strip() for row in answer.splitlines() if row.strip()]
    owner = {}
    for item in items:
        cited = set(SOURCE_CITATION.findall(item))
        owner[item] = next((index for index, ids in enumerate(ranges) if cited & ids), None)
    ordered, missing = [], 0

    def key(value):
        return re.sub(r"[\W_]", "", strip_source_citations(value).split("：")[0])
    for index in range(len(ranges)):
        mine = [item for item in items if owner[item] == index]
        if mine:
            ordered.extend(mine)
        elif index < len(excerpt) and key(excerpt[index]) not in {key(item) for item in ordered}:
            ordered.append(excerpt[index])
            missing += 1
    ordered.extend(item for item in items if owner[item] is None)
    if missing:
        print(f"[REPAIR/LLM] 補齊手冊檢查方向 {missing} 項（手冊原文）", flush=True)
    return "\n".join(f"{number}. {item}" for number, item in enumerate(ordered, 1))


def _direction_ranges(lines):
    """Line IDs belonging to each numbered manual check direction (same headings as source_check_groups)."""
    heading = re.compile(r"^\d+\s+((?:檢查|量測|測量|確認|檢測|測試).+)$")
    starts = [index for index, line in enumerate(lines) if heading.match(str(line.get("text") or ""))]
    return [{line["id"] for line in lines[start:(starts[pos + 1] if pos + 1 < len(starts) else len(lines))]}
            for pos, start in enumerate(starts)]


def generate_repair_answer(generate, messages, grounding, *, concise=False, max_attempts=2, on_text=None):
    work = list(messages)
    groups = source_check_groups(grounding.get("context_lines", []))
    summary_limit = max(260, len(groups) * 70 + 60)
    def compact(value):
        value = re.sub(r"^(?:請|建議|首先|先|可以)+", "", value.strip())
        return re.sub(r"[\W_]|的", "", value)
    concrete = r"是否|有無|短路|斷路|洩漏|損壞|彎曲|腐蝕|退出|不作動|持續作動|導通|參考值"
    heading_only = {compact(group["title"]) for group in groups
                    if group["has_details"] and not re.search(concrete, compact(group["title"]))}
    for attempt in range(max_attempts):
        started = time.perf_counter()
        try:
            result = generate(work, on_text=on_text) if on_text is not None else generate(work)
        except Exception as exc:
            print(f"[REPAIR/LLM] attempt={attempt + 1} generation_failed={exc}", flush=True)
            continue
        generated = time.perf_counter()
        raw_answer = str(result.get("answer") or "").strip()
        answer = restore_section_headings(raw_answer, grounding)
        reason = validate_answer(answer, grounding)
        if concise and len(strip_source_citations(answer)) > summary_limit:
            reason = "answer_too_long"
        # Listing every direction means a few items legitimately read like their heading;
        # only reject when most of the answer is bare headings.
        summary_lines = [line for line in strip_source_citations(answer).splitlines() if line.strip()]
        bare = sum(compact(re.sub(r"^\d+[.、．)]\s*", "", line)) in heading_only for line in summary_lines)
        if concise and reason == "ok" and summary_lines and bare * 2 > len(summary_lines):
            reason = "heading_only_summary"
        if concise and re.search(r"更換|修理|(?:OK|NG)\s*(?:則|就|時|→)|若為\s*(?:OK|NG)", strip_source_citations(answer), re.I):
            reason = "repair_conclusion_in_summary"
        if result.get("finish_reason") == "length":
            reason = "generation_truncated"
        elif result.get("finish_reason") == "timeout":
            reason = "generation_timeout"
        print(
            f"[REPAIR/LLM] attempt={attempt + 1} validation={reason}, "
            f"generation={generated - started:.3f}s, validation_time={time.perf_counter() - generated:.3f}s",
            flush=True,
        )
        if reason == "ok":
            if concise:
                answer = _complete_directions(answer, grounding.get("context_lines", []))
            return strip_source_citations(answer)
        print(f"[REPAIR/LLM] rejected_answer={raw_answer!r}", flush=True)
        if reason == "generation_timeout":
            break
        if reason == "heading_only_summary":
            work = list(messages) + [{"role": "user", "content":
                "上一輪只重複了檢查標題。請依來源具體說明要檢查的異常或狀態，"
                "依序列出全部檢查方向。每項附有效來源編號。"}]
            continue
        if reason in {"generation_truncated", "answer_too_long"}:
            # Do not feed the long unfinished answer back as a continuation.
            work = list(messages) + [{"role": "user", "content":
                    f"上一輪輸出過長而失敗。請從頭重新寫一份短答，正文{max(180, len(groups) * 60)}字以內，項目數依內容決定。"
                    "僅列本問題相關的檢查方向和必要安全提醒，每句附有效來源行號。不要展開整套步驟。"}]
            continue
        work += [{"role": "assistant", "content": answer},
                 {"role": "user", "content":
                  f"來源檢查失敗：{reason}。請重新回答，只使用資料中存在的完整行號，"
                  "若失敗原因是repair_conclusion_in_summary，刪除換件、修理及OK/NG結論，只寫檢查方向。"
                  "每段檢查建議附支持該段的引用，多個章節分開回答且各自引用。簡潔回答，不照抄整章。"}]
    print("[REPAIR/LLM] 使用已檢索章節的手冊摘錄", flush=True)
    return manual_source_reply(grounding, full=not concise)


def spoken_repair_reply(answer):
    """Read notices plus brief checks; retain the complete answer on screen."""
    return brief_spoken_reply(answer)
