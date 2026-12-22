"""Preserve complete source notices and keep spoken repair summaries brief."""

import re


_NOTICE = re.compile(r"^(警告|注意)(?:[：:]\s*|\s+|$)(.*)")
_STEP = re.compile(r"^(?:\d+[.、．)]\s*|步驟\d+[：:]\s*)(.+)")
_BOUNDARY = re.compile(r"^(?:\d+\s|\d+[.、．)]|步驟\d+|是或否|OK或NG|(?:是|否|OK|NG)\s*[Ø→▶])", re.I)
_REFERENCE_ONLY = re.compile(
    r'請參閱(?:第\s*\d+\s*[章頁]|\d+[-－][A-Za-z0-9]+)'
    r'(?:[，,]\s*[“"＂「『][^”"＂」』]+[”"＂」』])?[。.]?'
)


def source_check_groups(lines):
    """Discover actual manual check headings and their supporting detail rows."""
    heading = re.compile(r"^\d+\s+((?:檢查|量測|測量|確認|檢測|測試).+)$")
    starts = [(index, match.group(1)) for index, line in enumerate(lines)
              if (match := heading.match(str(line.get("text") or "")))]
    groups = []
    for position, (start, title) in enumerate(starts):
        end = starts[position + 1][0] if position + 1 < len(starts) else len(lines)
        details = [line for line in lines[start + 1:end]
                   if not re.match(r"^(?:警告|注意)", str(line.get("text") or ""))]
        checks = [line for line in details
                  if not re.match(r"^(?:是|否|OK|NG)\s*[Ø→▶]", str(line.get("text") or ""), re.I)
                  and re.search(r"檢查|量測|測量|確認|檢測|測試", str(line.get("text") or ""))]
        sources = checks or details or [lines[start]]
        groups.append({"title": title, "source_ids": list(dict.fromkeys(line["id"] for line in sources)),
                       "has_details": bool(checks)})
    return groups


def source_check_excerpt(lines):
    """Extract check sentences verbatim; never turn a decision branch into advice."""
    by_id = {line.get("id"): str(line.get("text") or "") for line in lines}
    points = []
    for group in source_check_groups(lines):
        details = []
        for source in group["source_ids"] if group["has_details"] else []:
            text = by_id[source].strip()
            text = re.sub(r"^\d+[.、．)]\s*", "", text)
            # Tables can follow the sentence on the same OCR row. Keep the
            # complete check sentence, without reconstructing table columns.
            sentence = re.match(r".+?[。！？]", text)
            if sentence:
                details.append(sentence.group())
        body = " ".join(dict.fromkeys(details))
        title = group["title"]
        point = title + ("：" + body if body else "")
        points.append(f"{len(points) + 1}. {point}")
    return "\n".join(points)


def source_warnings(lines):
    """Join wrapped notice bodies, remove empty labels and deduplicate notices."""
    result, seen = [], set()
    label, pieces = "", []

    def flush():
        nonlocal label, pieces
        body = " ".join(pieces).strip()
        body = re.sub(r"\bz\s+(?=[\u3400-\u9fff])", "", body, flags=re.I)
        body = re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])", "", body)
        if label and re.search(r"\w", body):
            notice = label + "：" + body
            key = re.sub(r"\s+", "", notice)
            if key not in seen:
                seen.add(key)
                result.append(notice)
        label, pieces = "", []

    for line in lines:
        text = str(line.get("text") or "").strip()
        match = _NOTICE.match(text)
        if match:
            flush()
            label = match.group(1)
            if match.group(2):
                pieces.append(match.group(2))
        elif label:
            if not text or _BOUNDARY.match(text):
                flush()
            else:
                pieces.append(text)
    flush()
    return result


def _spoken_notice(notice):
    # Document references remain on screen. Retain every actual instruction;
    # a reference sentence with an additional requirement must also stay.
    sentences = re.findall(r"[^。！？]+[。！？]?", notice)
    return "".join(sentence for sentence in sentences
                   if not _REFERENCE_ONLY.fullmatch(sentence.strip()))


def brief_spoken_reply(answer, max_chars=110):
    """Read safety notices and one whole check per component; details stay in UI."""
    value = str(answer or "").strip()
    if not value:
        return ""
    notices = source_warnings([{"text": line} for line in value.splitlines()])
    warnings = "".join(_spoken_notice(notice) for notice in notices)
    blocks = [block for block in re.split(r"\n\s*\n", value) if block.strip()]
    points = []
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        first = next((match.group(1) for line in lines if (match := _STEP.match(line))), "")
        if not first:
            continue
        if len(blocks) > 1 and not _STEP.match(lines[0]) and not _NOTICE.match(lines[0]):
            first = lines[0] + "：" + first
        points.append(first.rstrip("。！？") + "。")
    cue = "其他檢查項目請看畫面。"
    if notices or points:
        # Never cut a safety notice or a procedure in the middle. For multiple
        # possible components, read all selected checks or refer all to the UI.
        checks = "".join(points)
        return warnings + (checks if len(warnings + checks + cue) <= max_chars else "") + cue
    if len(value) <= max_chars:
        return value
    opening = next((s.strip() for s in re.findall(r"[^。！？\n]+[。！？]", value) if len(s) <= 80), "")
    return opening + "完整內容請看畫面。"
