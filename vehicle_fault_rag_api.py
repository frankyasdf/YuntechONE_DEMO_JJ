#!/usr/bin/env python3
"""Retrieval-only API for the vehicle repair manual."""

from __future__ import annotations

import os
import sys
import threading
import json
import re
import hashlib
import time
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

OCR_ROOT = Path(os.getenv("YUNTECH_OCR_ROOT", "/home/nvidia/Unlimited-OCR"))
SOURCE_FILE = os.getenv("YUNTECH_REPAIR_MANUAL", "故障查修.pdf")


def _default_vector_dir() -> Path:
    """Prefer the bundled section index only for the exact indexed PDF."""
    directory = Path(__file__).resolve().parent / "RAG/vector_toc_step"
    required = ("index_manifest.json", "chunk.index", "document.index",
                "chunk_metadata.jsonl", "document_metadata.jsonl")
    pdf = OCR_ROOT / "input" / SOURCE_FILE
    try:
        if all((directory / name).is_file() for name in required) and pdf.is_file():
            records = [json.loads(row) for row in (directory / "chunk_metadata.jsonl").read_text().splitlines()]
            records = [row for row in records if row.get("source_file") == SOURCE_FILE]
            fingerprint = hashlib.sha256(pdf.read_bytes()).hexdigest()
            if records and all(
                row.get("source_metadata", {}).get("pdf_sha256") == fingerprint
                and row.get("source_metadata", {}).get("section_path")
                for row in records
            ):
                return directory
    except (OSError, ValueError):
        pass
    return OCR_ROOT / "flash/vector"


VECTOR_DIR = Path(
    os.environ["YUNTECH_RAG_VECTOR_DIR"]
    if "YUNTECH_RAG_VECTOR_DIR" in os.environ else _default_vector_dir()
).expanduser()


if str(OCR_ROOT) not in sys.path:
    sys.path.insert(0, str(OCR_ROOT))

class RetrieveRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    original_question: str | None = Field(default=None, max_length=2000)
    grouped_sections: bool = False
    e5_only: bool = False
    prefer_indexed_section: bool = False


class RetrieveResponse(BaseModel):
    found: bool
    messages: list[dict[str, str]] = Field(default_factory=list)
    sources: list[dict[str, Any]] = Field(default_factory=list)
    mode: str | None = None
    reason: str | None = None
    section_title: str | None = None
    normalized_fault: str | None = None
    context_lines: list[dict[str, Any]] = Field(default_factory=list)
    required_citations: list[str] = Field(default_factory=list)
    fallback_answer: str | None = None
    direct_answer: str | None = None
    sections: list[dict[str, Any]] = Field(default_factory=list)
    # "headings_only"：手冊章節只有標題、沒有查修步驟（例如 28-10 的電流過大）。
    content_status: str = "ok"


# 有查修內容的章節至少會出現其中之一；只有標題的頁面（目錄式頁面）則沒有。
_PROCEDURE_TEXT = re.compile(
    r"檢查|量測|測量|確認|檢測|是否|拆|更換|導通|電壓|電阻|參考值|步驟|[。：:]"
    r"|(?:^|\s)\d+[.、．)]?\s*[㐀-鿿]"
)


def _is_headings_only(lines: list[dict[str, Any]]) -> bool:
    return bool(lines) and not any(_PROCEDURE_TEXT.search(str(line.get("text") or "")) for line in lines)


app = FastAPI(title="YunTech Vehicle Fault RAG API", version="2.0.0")
_engine: Any | None = None
_engine_lock = threading.Lock()
_warmup_lock = threading.Lock()
_warmup_result: dict[str, Any] | None = None


def _manual_document_path() -> Path:
    catalog_path = OCR_ROOT / "flash/rag/catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    requested_names = {SOURCE_FILE, Path(SOURCE_FILE).name}
    exact_matches = [
        item
        for item in catalog.get("documents", [])
        if str(item.get("source_file") or "") in requested_names
    ]
    if len(exact_matches) > 1:
        raise ValueError(f"維修手冊檔名不唯一：{SOURCE_FILE}")
    for item in exact_matches:
        # Markdown preserves numbered diagnostic substeps; document.txt
        # intentionally strips list markers and is unsuitable for repairs.
        return Path(item["cache_dir"]) / "document.md"
    raise FileNotFoundError(f"找不到維修手冊：{SOURCE_FILE}")


def _load_page_lines() -> list[dict[str, Any]]:
    """Read the current OCR Markdown as page-aware source lines."""
    raw = _manual_document_path().read_text(encoding="utf-8", errors="replace")
    matches = list(re.finditer(r"^## 第 (\d+) 頁$", raw, re.MULTILINE))
    pages: list[dict[str, Any]] = []
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(raw)
        page_number = int(match.group(1))
        source_lines: list[dict[str, Any]] = []
        for line_number, value in enumerate(raw[start:end].splitlines(), start=1):
            text = re.sub(r"\s+", " ", value).strip()
            if not text:
                continue
            source_lines.append(
                {
                    "id": f"P{page_number:04d}-L{line_number:04d}",
                    "page": page_number,
                    "line": line_number,
                    "text": text,
                }
            )
        if source_lines:
            pages.append({"page": page_number, "lines": source_lines})
    if not pages:
        raise ValueError("OCR Markdown 沒有可辨識的頁碼區段")
    return pages


def _normalized_heading(value: Any) -> str:
    return re.sub(
        r"[^0-9A-Za-z\u3400-\u9fff]+",
        "",
        str(value or ""),
        flags=re.UNICODE,
    ).casefold()


_NON_HEADING_TEXTS = {
    "故障查修", "重要故障查修", "故障查修步驟", "目錄",
    "警告", "注意", "是或否", "ok或ng", "端子", "導通性",
    "接頭", "狀態", "位置", "編號", "安倍", "電源狀態",
}


def _looks_like_heading(value: str) -> bool:
    text = str(value or "").strip().strip("#").strip()
    compact = _normalized_heading(text)
    if not 3 <= len(compact) <= 60:
        return False
    if compact in {_normalized_heading(item) for item in _NON_HEADING_TEXTS}:
        return False
    if re.match(r"^\d+(?:[.、．)]|\s)", text):
        return False
    if re.match(r"^(?:是|否|OK|NG)\s*[Ø→]", text, re.IGNORECASE):
        return False
    if re.match(r"^[A-Za-z]{1,10}[-/]?\d", text):
        return False
    if re.fullmatch(r"\d+(?:\.\d+)?\s*[A-Za-z%℃°]+", text):
        return False
    if re.match(r"^[zZ]\s+(?:若|如|請|進行)", text):
        return False
    if re.fullmatch(r"[\d\s+()/-]+", text):
        return False
    if text.endswith(("。", "；", ";")):
        return False
    return True


def _diagnostic_body_score(flat_lines: list[dict[str, Any]], index: int) -> int:
    score = 0
    for item in flat_lines[index + 1:index + 18]:
        text = str(item["text"])
        if (
            re.match(r"^\d+\s+.*[\u3400-\u9fff]", text)
            and not re.match(r"^\d+[.、．)]", text)
        ):
            score += 4
        elif re.match(r"^\d+[.、．)]\s*\S", text):
            score += 2
        elif re.match(r"^(?:警告|注意)[:：]?", text):
            score += 2
        elif re.match(r"^(?:是|否|OK|NG)\s*[Ø→]", text, re.IGNORECASE):
            score += 1
    return score


def _heading_match_score(question: str, heading: str) -> float:
    # CAN prompts wrap the fault name in a sentence with numeric readings and
    # response instructions. Match the fault itself, not those instructions.
    detected = re.search(r"車輛偵測到「([^」]+)」", question)
    if detected:
        question = detected.group(1)
    query = _normalized_heading(question)
    title = _normalized_heading(heading)
    # The HMI calls the manual's 電池組 "電池".
    query = query.replace("電池組", "電池")
    title = title.replace("電池組", "電池")
    if not query or not title:
        return 0.0
    if query == title:
        return 1.0
    if len(title) >= 4 and title in query:
        # Prefer the specific component heading over a generic parent such
        # as 溫度過高 when both occur in the same question.
        return 0.95 + 0.03 * len(title) / len(query)
    if len(query) >= 4 and query in title:
        return 0.94
    fault_states = re.compile(
        r"沒有辦法|沒辦法|沒有反應|沒反應|無反應|不起作用|無法|不能|不會|"
        r"失靈|失效|溫度過高|溫度異常|"
        r"過熱|太熱|異常|故障|無作用|沒作用|沒有作用|不作動|不運作|不轉|"
        r"該怎麼辦|怎麼辦|如何處理|怎麼處理|怎麼查|如何檢查|如何查修|查修|維修|"
        r"踩下|踩|按下|操作|"
        r"unable|cannot|can't|notworking|failure|failed|fault|error|abnormal|"
        r"malfunction|overheat|noresponse|notresponding|whatshouldido|troubleshoot",
        re.IGNORECASE,
    )
    query_has_fault_state = bool(fault_states.search(query))
    title_has_fault_state = bool(fault_states.search(title))
    query_core = fault_states.sub("", query)
    title_core = fault_states.sub("", title)
    query_core = re.sub(r"(?:系統|控制|裝置)$", "", query_core)
    title_core = re.sub(r"(?:系統|控制|裝置)$", "", title_core)
    if len(query_core) >= 3 and query_core == title_core:
        return 0.92
    if (
        query_has_fault_state
        and title_has_fault_state
        and min(len(query_core), len(title_core)) >= 2
        and (query_core in title_core or title_core in query_core)
    ):
        return 0.91
    return SequenceMatcher(None, query, title).ratio()


def _dynamic_heading_sections(
    pages: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], set[str]]:
    """Discover body headings from the current PDF instead of a fault list."""
    flat_lines = [line for page in pages for line in page["lines"]]
    toc_norms: set[str] = set()
    dotted = re.compile(r"^(.*?)(?:\.{3,}|…{2,}|．{3,})\s*\d+\s*$")
    for item in flat_lines:
        match = dotted.match(str(item["text"]))
        if match and _looks_like_heading(match.group(1)):
            toc_norms.add(_normalized_heading(match.group(1)))

    pages_by_norm: dict[str, set[int]] = defaultdict(set)
    display_by_norm: dict[str, str] = {}
    for item in flat_lines:
        text = str(item["text"]).strip().strip("#").strip()
        if not _looks_like_heading(text):
            continue
        norm = _normalized_heading(text)
        pages_by_norm[norm].add(int(item["page"]))
        display_by_norm.setdefault(norm, text)

    first_page = min(int(page["page"]) for page in pages)
    repeated_norms = {
        norm
        for norm, page_numbers in pages_by_norm.items()
        if len(page_numbers) >= 2
        and first_page in page_numbers
    }
    # A title repeated in an early table of contents and once in the body is a
    # useful generic heading signal.  Repeated warning/table text from later
    # pages must not become a section boundary.
    heading_norms = toc_norms | repeated_norms

    occurrences: list[dict[str, Any]] = []
    for index, item in enumerate(flat_lines):
        norm = _normalized_heading(item["text"])
        if norm not in heading_norms:
            continue
        body_score = _diagnostic_body_score(flat_lines, index)
        if body_score <= 0 and int(item["page"]) == first_page:
            continue
        occurrences.append(
            {
                "index": index,
                "title": display_by_norm.get(norm, str(item["text"])),
                "norm": norm,
                "body_score": body_score,
            }
        )
    return occurrences, heading_norms


def _required_citation_ids(lines: list[dict[str, Any]]) -> list[str]:
    required: list[str] = []
    for item in lines:
        text = str(item["text"])
        is_major_step = bool(
            re.match(r"^\d+\s+.*[\u3400-\u9fff]", text)
            and not re.match(r"^\d+[.、．)]", text)
        )
        is_branch = bool(
            re.match(r"^(?:是|否|OK|NG)\s*[Ø→]", text, re.IGNORECASE)
        )
        if is_major_step or is_branch:
            required.append(str(item["id"]))
    return required


def _join_wrapped_source_lines(lines: list[dict[str, Any]]) -> list[str]:
    blocks: list[str] = []
    current = ""

    def flush() -> None:
        nonlocal current
        if current:
            blocks.append(current.strip())
            current = ""

    structural = re.compile(
        r"^(?:\d+\s+.*[\u3400-\u9fff]|\d+[.、．)]\s*\S|警告[:：]?|注意[:：]?|"
        r"是或否|OK或NG|(?:是|否|OK|NG)\s*[Ø→])",
        re.IGNORECASE,
    )
    for item in lines:
        text = str(item["text"]).strip()
        if text in {"故障查修", "重要故障查修"}:
            continue
        if re.fullmatch(r"(?:\d+|\d+-\d+)", text):
            continue
        text = re.sub(r"^[zZ]\s+(?=若|如|進行)", "", text)
        text = text.replace("Ø", "→")
        if not text:
            continue
        if structural.match(text) or not current:
            flush()
            current = text
        else:
            separator = " " if current[-1:].isascii() and text[:1].isascii() else ""
            current += separator + text
    flush()
    return blocks


def _fallback_answer(title: str, lines: list[dict[str, Any]]) -> str:
    blocks = _join_wrapped_source_lines(lines)
    output: list[str] = []
    for index, block in enumerate(blocks):
        if index == 0 and _normalized_heading(block) == _normalized_heading(title):
            continue
        major = re.match(r"^(\d+)\s+(.+?[\u3400-\u9fff].*)$", block)
        if major and not re.match(r"^\d+[.、．)]", block):
            output.append(f"步驟{major.group(1)}：{major.group(2)}")
        elif block in {"是或否", "OK或NG"}:
            output.append("判定：")
        else:
            output.append(block)
    return "\n".join(output).strip()


def _dynamic_section_context(question: str) -> dict[str, Any] | None:
    pages = _load_page_lines()
    flat_lines = [line for page in pages for line in page["lines"]]
    occurrences, _ = _dynamic_heading_sections(pages)
    if not occurrences:
        return None

    scored = [
        (_heading_match_score(question, str(item["title"])), item)
        for item in occurrences
    ]
    score, selected = max(scored, key=lambda pair: (pair[0], pair[1]["body_score"]))
    if score < 0.78:
        return None

    matched_title = str(selected["title"])
    selected_position = occurrences.index(selected)

    def section_bounds(position: int) -> tuple[int, int]:
        occurrence = occurrences[position]
        section_start = int(occurrence["index"])
        section_end = len(flat_lines)
        for later in occurrences[position + 1:]:
            candidate_index = int(later["index"])
            if later["norm"] != occurrence["norm"]:
                section_end = candidate_index
                break
        return section_start, section_end

    start, end = section_bounds(selected_position)
    # Some manuals use a broad parent heading followed immediately by the
    # actual diagnostic heading.  If the parent contains no procedure or
    # branch at all, descend into that first child without knowing its name.
    if (
        not _required_citation_ids(flat_lines[start:end])
        and selected_position + 1 < len(occurrences)
        and int(occurrences[selected_position + 1]["index"]) - start <= 12
    ):
        selected_position += 1
        selected = occurrences[selected_position]
        start, end = section_bounds(selected_position)
    section_lines = flat_lines[start:end]
    while section_lines and (
        str(section_lines[-1]["text"]) in {"故障查修", "重要故障查修"}
        or re.fullmatch(r"(?:\d+|\d+-\d+)", str(section_lines[-1]["text"]))
    ):
        section_lines.pop()
    if not section_lines:
        return None
    pages_used = sorted({int(item["page"]) for item in section_lines})
    title = str(selected["title"])
    required = _required_citation_ids(section_lines)
    fallback = _fallback_answer(title, section_lines)
    # Keep the original winning score when a broad parent heading redirects to
    # its first concrete diagnostic child.
    query_is_title = score >= 0.90
    direct_answer = (
        fallback
        if query_is_title and required and len(fallback) <= 1200
        else None
    )
    return {
        "id": "dynamic:" + _normalized_heading(title),
        "title": title,
        "section": "\n".join(str(item["text"]) for item in section_lines),
        "pages": pages_used,
        "lines": section_lines,
        "required_citations": required,
        "fallback_answer": fallback,
        "direct_answer": direct_answer,
        "mode": "dynamic_section",
        "match_score": score,
        "normalized_fault": matched_title,
    }


def _indexed_pdf_section_context(question: str) -> dict[str, Any] | None:
    """Use index section paths to locate a complete procedure in the PDF text layer.

    OCR Markdown can lose a heading when its procedure crosses a page boundary.
    The vector index already records the section path and its page span, while
    the original PDF text layer preserves the wording on both pages.
    """
    metadata_path = VECTOR_DIR / "chunk_metadata.jsonl"
    if not metadata_path.is_file():
        return None
    groups: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    for raw in metadata_path.read_text(encoding="utf-8").splitlines():
        item = json.loads(raw)
        if item.get("source_file") != SOURCE_FILE:
            continue
        path = tuple(str(x) for x in item.get("source_metadata", {}).get("section_path", []))
        if path:
            groups[path].append(item)
    if not groups:
        return None

    def canonical(value: str) -> str:
        value = re.sub(r"^(?:請問|請說明|請列出)", "", value.strip())
        value = re.sub(
            r"(?:的)?(?:完整查修步驟|查修步驟|怎麼辦|怎麼處理|如何處理|怎麼檢查|怎麼查|怎麼修|怎麼做|如何做|要怎麼做)[？?。]*$",
            "", value,
        )
        return _normalized_heading(value).replace("電池組", "電池").replace("異常", "故障")

    target = canonical(question)
    matches = [(path, items, heading) for path, items in groups.items()
               for heading in path if canonical(heading) == target]
    if len(matches) != 1:
        return None
    path, items, heading = matches[0]
    first_page = min(int(x.get("page_start") or x.get("page") or 0) for x in items)
    last_page = max(int(x.get("page_end") or x.get("page") or 0) for x in items)
    pdf_path = OCR_ROOT / "input" / SOURCE_FILE
    if not pdf_path.is_file():
        return None

    import fitz

    all_headings = {_normalized_heading(h) for group in groups for h in group}
    own_headings = {_normalized_heading(h) for h in path}
    lines: list[dict[str, Any]] = []
    with fitz.open(pdf_path) as pdf:
        if first_page < 1 or last_page > len(pdf):
            return None
        for page_number in range(first_page, last_page + 1):
            page = pdf[page_number - 1]
            page_lines: list[tuple[int, float, float, str]] = []
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    value = "".join(span["text"] for span in line["spans"]).strip()
                    x, y, _, _ = line["bbox"]
                    if value and 70 <= y < 790 and x < page.rect.width - 35:
                        page_lines.append((int(x >= page.rect.width / 2), y, x, value))
            for line_number, (_, _, _, value) in enumerate(sorted(page_lines), start=1):
                lines.append({
                    "id": f"P{page_number:04d}-L{line_number:04d}",
                    "page": page_number,
                    "line": line_number,
                    "text": value,
                })
    start = next((i for i, line in enumerate(lines)
                  if _normalized_heading(line["text"]) == _normalized_heading(heading)), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines))
                if _normalized_heading(lines[i]["text"]) in all_headings - own_headings), len(lines))
    section_lines = lines[start:end]
    if not section_lines:
        return None
    pages = sorted({line["page"] for line in section_lines})
    fallback = _fallback_answer(heading, section_lines)
    return {
        "id": "indexed_pdf:" + _normalized_heading(heading),
        "title": heading,
        "section": "\n".join(line["text"] for line in section_lines),
        "pages": pages,
        "lines": section_lines,
        "required_citations": [],
        "fallback_answer": fallback,
        "direct_answer": fallback if len(fallback) <= 1200 else None,
        "mode": "indexed_pdf_section",
        "match_score": 1.0,
        "normalized_fault": heading,
    }


def _retrieved_chunks_context(
    question: str, *, expected_context: dict[str, Any] | None = None, expand_to_section: bool = False,
) -> dict[str, Any] | None:
    retrieval = get_engine().retrieve(question, mode="detail")
    if retrieval.get("status") != "ok":
        return None
    results = list(retrieval.get("results") or [])
    if expected_context is not None:
        expected_title = _normalized_heading(expected_context["normalized_fault"])
        matching = [result for result in results if expected_title in {
            _normalized_heading(value)
            for value in result.get("source_metadata", {}).get("section_path", [])
        }]
        if not matching:
            return None
        return {**_combine_sections([expected_context]), "direct_answer": None, "mode": "indexed_pdf_e5"}
    # Older/custom indexes may contain a table of contents as their top match.
    # Page references are navigation, not evidence for a repair instruction.
    results = [result for result in results if len(re.findall(
        r"[.．…·]{3,}\s*\d+", str(result.get("content") or "")
    )) < 2][:3]
    if expand_to_section:
        # Voice path: chunks only locate the chapter. When most of them belong to one
        # chapter, answer from the complete chapter so every check direction is listed
        # (and overlapping chunks cannot duplicate a direction).
        paths = [tuple(str(x) for x in r.get("source_metadata", {}).get("section_path", [])) for r in results]
        paths = [path for path in paths if path]
        if paths:
            top_path, votes = Counter(paths).most_common(1)[0]
            if votes * 2 > len(paths):
                for heading in top_path:
                    section = _indexed_pdf_section_context(heading) or _dynamic_section_context(heading)
                    if section is not None:
                        return {**_combine_sections([section]), "direct_answer": None, "mode": "e5_full_section"}
    context_lines: list[dict[str, Any]] = []
    for chunk_index, result in enumerate(results, start=1):
        page = int(result.get("page_start") or result.get("page") or 0)
        for line_index, value in enumerate(str(result.get("content") or "").splitlines(), start=1):
            text = re.sub(r"\s+", " ", value).strip()
            if not text:
                continue
            context_lines.append(
                {
                    "id": f"P{page:04d}-C{chunk_index:02d}-L{line_index:04d}",
                    "page": page,
                    "line": line_index,
                    "text": text,
                }
            )
    if not context_lines:
        return None
    pages_used = sorted({page for result in results
                         for page in range(int(result.get("page_start") or result.get("page") or 0),
                                           int(result.get("page_end") or result.get("page_start") or result.get("page") or 0) + 1)})
    context = {
        "id": "dynamic:retrieved_chunks",
        "title": question.strip(),
        "section": "\n".join(str(item["text"]) for item in context_lines),
        "pages": pages_used,
        "lines": context_lines,
        "required_citations": [],
        "fallback_answer": _fallback_answer(question, context_lines),
        "direct_answer": None,
        "mode": "dynamic_chunks",
        "normalized_fault": None,
        "match_score": 0.0,
    }
    return {**_combine_sections([context]), "mode": "dynamic_chunks"}


def _named_fault_original_context(
    question: str,
    original_question: str | None,
    candidates: list[dict[str, Any]],
) -> dict[str, Any] | None:
    queries = [question]
    original = str(original_question or "").strip()
    if original and original not in queries:
        queries.append(original)
    # Named faults use the original procedure. Preserve symptom questions even
    # when the first LLM shortened their normalized text to a fault heading.
    has_specific_symptom = bool(re.search(
        r"有電|沒電|無電|但|仍|量測|端子|接頭|電壓|導通|下一步|為什麼|為何", original or question))
    if not has_specific_symptom:
        def named_fault(value):
            value = re.sub(r"^(?:請問|請說明|請列出)", "", value.strip())
            value = re.sub(r"(?:的)?(?:完整查修步驟|查修步驟|怎麼辦|怎麼處理|如何處理|怎麼檢查|怎麼查|怎麼修|怎麼做|如何做|要怎麼做)[？?。]*$", "", value)
            return _normalized_heading(value).replace("電池組", "電池").replace("異常", "故障")
        named = [s for s in candidates
                 if any(named_fault(q) == named_fault(s["normalized_fault"]) for q in queries)]
        if named:
            selected = max(named, key=lambda s: s["match_score"])
            return {**_combine_sections([selected]),
                    "mode": "named_fault_original",
                    "direct_answer": selected["fallback_answer"],
                    "fallback_answer": selected["fallback_answer"]}
    return None


def _dynamic_document_context(
    question: str,
    original_question: str | None = None,
) -> dict[str, Any] | None:
    queries = [question]
    original = str(original_question or "").strip()
    if original and original not in queries:
        queries.append(original)
    candidates = [selected for query in queries
                  if (selected := _dynamic_section_context(query)) is not None]
    named = _named_fault_original_context(question, original_question, candidates)
    if named is not None:
        return named
    specific = [s for s in candidates if s["match_score"] >= 0.95
                and len(_normalized_heading(s["normalized_fault"])) > 4]
    if specific:
        return _combine_sections([max(specific, key=lambda s: s["match_score"])])
    # A symptom may name a component shared by several diagnostic sections.
    # Keep each complete section separate; never concatenate vector chunks.
    pages = _load_page_lines()
    occurrences, _ = _dynamic_heading_sections(pages)
    titles = list(dict.fromkeys(str(item["title"]) for item in occurrences))
    combined = " ".join(queries)
    component_matches = []
    for title in titles:
        component = re.split(r"無作用|不作動|溫度過高|故障|持續作動", title)[0]
        if not component:
            continue
        overlap = max((len(component[i:j]) for i in range(len(component))
                       for j in range(i + 3, len(component) + 1)
                       if component[i:j] in combined), default=0)
        if overlap >= 3:
            component_matches.append((overlap, title))
    if component_matches:
        best = max(score for score, _ in component_matches)
        selected_sections = [_dynamic_section_context(title)
                             for score, title in component_matches if score == best]
        selected_sections = [s for s in selected_sections if s]
        if selected_sections:
            return _combine_sections(selected_sections)
    candidates = [
        selected
        for query in queries
        if (selected := _dynamic_section_context(query)) is not None
    ]
    if candidates:
        return _combine_sections([max(candidates, key=lambda item: float(item.get("match_score") or 0.0))])
    # Heading/keyword heuristics found nothing. Before falling back to blind
    # vector-chunk ranking, ask a small LLM to map the symptom (which may be
    # an ASR homophone/typo of the real wording) onto one of the manual's
    # actual known headings.
    normalized_title = _llm_normalize_to_heading(question, original_question, titles)
    if normalized_title:
        llm_section = _dynamic_section_context(normalized_title)
        if llm_section is not None:
            return _combine_sections([llm_section])
    elif normalized_title == "":
        # The normalizer positively ruled out every known heading. Trust that
        # over the vector-chunk fallback below, which has no document-level
        # context and can otherwise force an unrelated section onto an
        # out-of-manual question (e.g. an AC complaint matching "冷卻風扇").
        return None
    combined_query = " ".join(queries)
    chunks = _retrieved_chunks_context(combined_query)
    if not chunks:
        return None
    # Use chunks only to locate source sections, never as answer text.
    chunk_text = _normalized_heading(chunks["section"])
    ranked = []
    seen = set()
    for title in titles:
        section = _dynamic_section_context(title)
        if not section or section["id"] in seen:
            continue
        seen.add(section["id"])
        score = sum(len(text) for line in section["lines"]
                    if len(text := _normalized_heading(line["text"])) >= 12
                    and text in chunk_text)
        if score:
            ranked.append((score, section))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return _combine_sections([s for _, s in ranked[:3]]) if ranked else None


def _combine_sections(sections: list[dict[str, Any]]) -> dict[str, Any]:
    sections = list({s["id"]: s for s in sections}.values())
    # OCR table cells each occupying a line otherwise spend most of the model
    # context on citation IDs. Group adjacent source lines into cited blocks.
    compact_sections = []
    structural = re.compile(r"^(?:\d+[.、．)]|\d+\s+.*[\u3400-\u9fff]|警告|注意|是或否|OK或NG|(?:是|否|OK|NG)\s*[Ø→])", re.I)
    for section in sections:
        blocks = []
        for line in section["lines"]:
            if (not blocks or structural.match(line["text"])
                    or blocks[-1]["page"] != line["page"]
                    or len(blocks[-1]["text"]) + len(line["text"]) > 320):
                blocks.append(dict(line))
            else:
                blocks[-1]["text"] += " " + line["text"]
        compact_sections.append({**section, "lines": blocks})
    sections = compact_sections
    lines = [line for s in sections for line in s["lines"]]
    return {
        "id": "grouped_sections", "title": " / ".join(s["title"] for s in sections),
        "normalized_fault": sections[0]["normalized_fault"] if len(sections) == 1 else None,
        "pages": sorted({p for s in sections for p in s["pages"]}),
        "lines": lines, "sections": sections, "required_citations": [],
        "fallback_answer": "目前無法根據手冊產生通過來源檢查的建議，請查閱下列來源。",
        "direct_answer": None, "mode": "grouped_sections",
        "match_score": max(s.get("match_score", 0.0) for s in sections),
    }


_NORMALIZER_LLM: Any | None = None
_NORMALIZER_LOCK = threading.Lock()
NORMALIZER_MODEL_PATH = os.getenv(
    "YUNTECH_RAG_NORMALIZE_MODEL",
    "/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf",
)


def _get_normalizer_llm() -> Any | None:
    """Lazily load a small Qwen instance dedicated to heading normalization.

    RAGChatEngine is retrieval-only (embedding + reranker, no generative
    model), so this is a separate, on-demand model load. It only happens the
    first time the heuristic heading match fails, so callers that never need
    it never pay the extra memory cost.
    """
    global _NORMALIZER_LLM
    with _NORMALIZER_LOCK:
        if _NORMALIZER_LLM is None:
            try:
                from local_llm import GenerationSettings, LocalQwenLLM, resolve_model_path

                _NORMALIZER_LLM = LocalQwenLLM(
                    resolve_model_path(NORMALIZER_MODEL_PATH),
                    n_ctx=2048,
                    n_batch=256,
                    n_ubatch=128,
                    n_gpu_layers=-1,
                    flash_attn=True,
                    use_mmap=True,
                    use_mlock=False,
                    default_mode="fast",
                    generation=GenerationSettings(
                        fast_max_tokens=24,
                        thinking_max_tokens=24,
                        fast_temperature=0.0,
                        fast_top_p=1.0,
                        fast_top_k=1,
                        fast_min_p=0.0,
                        fast_presence_penalty=0.0,
                        fast_repeat_penalty=1.0,
                    ),
                    verbose=False,
                )
            except Exception as exc:  # noqa: BLE001 - keep heuristic fallback alive
                print(
                    f"[RAG] 章節正規化用小型 LLM 載入失敗，僅使用既有比對規則：{exc}",
                    flush=True,
                )
                _NORMALIZER_LLM = False
    return _NORMALIZER_LLM or None


def _llm_normalize_to_heading(
    question: str,
    original_question: str | None,
    titles: list[str],
) -> str | None:
    """Ask a small LLM which known manual heading a symptom most likely maps to.

    Only called after the cheaper heading/keyword heuristics already failed,
    so it never adds latency or memory cost to the common case. This targets
    ASR homophone/typo drift (e.g. 反映/反應、一場/異常) that literal regex
    and string-similarity matching in `_heading_match_score` cannot bridge.

    Return value distinguishes two different "no title" outcomes so the
    caller can tell them apart:
    - `""` (empty string): the model explicitly decided none of the known
      headings apply. Treated as authoritative by the caller.
    - `None`: inconclusive (no titles to check, model unavailable, call
      failed, or the answer didn't map to any known title). The caller
      should keep trying its other fallbacks.
    """
    if not titles:
        return None
    llm = _get_normalizer_llm()
    if llm is None:
        return None

    combined_query = question.strip()
    original = str(original_question or "").strip()
    if original and original != combined_query:
        combined_query = f"{combined_query}（原始語音：{original}）"

    # A numbered list nudges this small model toward answering with the
    # index instead of the title text; bullets plus an explicit "must say
    # 無 for anything the list doesn't cover" instruction fixed both that and
    # false-positive guesses on unrelated requests (verified empirically).
    bullet_titles = "\n".join(f"- {title}" for title in titles)
    messages = [
        {
            "role": "system",
            "content": (
                "你是車輛故障查修手冊的章節比對器。你只能從下面清單中「逐字複製」一個標題作為答案，"
                "禁止輸出數字、編號或清單以外的任何文字。"
                "使用者敘述可能包含語音辨識錯字、口語化描述或同音字誤聽"
                "（例如「反映」其實是「反應」、「一場」其實是「異常」）。"
                "只有在使用者敘述明顯對應清單中某個標題的故障情境時才輸出該標題；"
                "如果是清單完全沒有涵蓋的功能或問題（例如冷氣、雨刷、音響、燈光操作），"
                "必須輸出「無」，不可以勉強選一個最接近的標題。"
            ),
        },
        {
            "role": "user",
            "content": (
                f"清單：\n{bullet_titles}\n\n使用者敘述：{combined_query}\n\n"
                "答案（複製清單中的標題原文，或輸出「無」）："
            ),
        },
    ]
    try:
        result = llm.generate_result(messages, mode="fast", max_tokens=24)
        answer = str(result.get("answer") or "").strip()
    except Exception as exc:  # noqa: BLE001 - defensive, retrieval must not crash
        print(f"[RAG] 章節正規化 LLM 呼叫失敗：{exc}", flush=True)
        return None

    answer_norm = _normalized_heading(answer)
    if not answer_norm or answer_norm == _normalized_heading("無"):
        return ""
    for title in titles:
        if _normalized_heading(title) == answer_norm:
            print(f"[RAG] LLM 正規化：「{combined_query}」→「{title}」", flush=True)
            return title
    # The small model sometimes echoes a close paraphrase instead of the exact
    # title; accept it only when exactly one known title is a clear match.
    substring_matches = [
        title for title in titles
        if answer_norm in _normalized_heading(title) or _normalized_heading(title) in answer_norm
    ]
    if len(substring_matches) == 1:
        print(
            f"[RAG] LLM 正規化（近似比對）：「{combined_query}」→「{substring_matches[0]}」",
            flush=True,
        )
        return substring_matches[0]
    return None


def get_engine() -> Any:
    global _engine
    with _engine_lock:
        if _engine is None:
            # Keep API startup and /health lightweight. Torch, E5 and FAISS are
            # imported only on the first actual fault retrieval.
            from rag_chat_engine import RAGChatEngine, RAGEngineSettings

            _engine = RAGChatEngine(
                settings=RAGEngineSettings(
                    vector_dir=VECTOR_DIR,
                    source_file=SOURCE_FILE,
                    top_k=int(os.getenv("YUNTECH_RAG_TOP_K", "6")),
                    dense_candidates=int(os.getenv("YUNTECH_RAG_DENSE_CANDIDATES", "20")),
                    min_rerank_score=float(os.getenv("YUNTECH_RAG_MIN_SCORE", "0.15")),
                    max_context_chars=int(os.getenv("YUNTECH_RAG_CONTEXT_CHARS", "7000")),
                    embedding_device=os.getenv("YUNTECH_RAG_EMBEDDING_DEVICE", "auto"),
                    reranker_device=os.getenv("YUNTECH_RAG_RERANKER_DEVICE", "auto"),
                )
            )
    return _engine


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "loaded": _engine is not None,
        "warmed": _warmup_result is not None,
        "source_file": SOURCE_FILE,
        "vector_dir": str(VECTOR_DIR),
    }


def _trim_warmup_heap() -> None:
    """Return unused host pages after loading weights, keeping both models hot."""
    import ctypes
    import gc

    try:
        trim = ctypes.CDLL(None).malloc_trim
    except (AttributeError, OSError):
        return  # Not a glibc host.
    gc.collect()
    trim(ctypes.c_size_t(0))


@app.post("/api/warmup")
def warmup(semantic: bool = False) -> dict[str, Any]:
    """Prepare document lookup; optionally also preload semantic models."""
    global _warmup_result
    with _warmup_lock:
        if _warmup_result is not None and (_warmup_result["semantic"] or not semantic):
            return {**_warmup_result, "cached": True}
        started = time.perf_counter()
        if _indexed_pdf_section_context("電池組溫度過高") is None:
            _load_page_lines()
        if semantic:
            get_engine().retrieve("電池組溫度過高", mode="detail")
            _trim_warmup_heap()
        _warmup_result = {"ok": True, "semantic": semantic, "seconds": round(time.perf_counter() - started, 3)}
        print(f"[RAG/WARMUP] ready, seconds={_warmup_result['seconds']}", flush=True)
        return {**_warmup_result, "cached": False}


@app.post("/api/retrieve", response_model=RetrieveResponse)
def retrieve(payload: RetrieveRequest) -> RetrieveResponse:
    selected = None
    try:
        if payload.prefer_indexed_section:
            # Qwen already identified an exact manual heading. Retrieve that
            # complete procedure directly, keeping symptom answers on the LLM
            # path rather than loading a second set of retrieval models.
            # The user's own words win when they already name a manual heading exactly
            # (e.g. 電動真空泵無作用): the normalized fault can be a wrong catalog pick.
            original_heading = (_indexed_pdf_section_context(payload.original_question)
                                if payload.original_question else None)
            expected = original_heading or _indexed_pdf_section_context(payload.question)
            if expected is not None:
                selected = _named_fault_original_context(
                    payload.question, payload.original_question, [expected]
                )
                if selected is None:
                    selected = {**_combine_sections([expected]),
                                "direct_answer": None, "mode": "indexed_pdf_fast"}
        if selected is not None:
            pass
        elif payload.e5_only:
            # Preserve direct manual procedures for a named fault. Other voice
            # questions use the indexed E5 + FAISS retrieval path.
            queries = list(dict.fromkeys(
                q.strip() for q in (payload.question, payload.original_question) if q and q.strip()
            ))
            candidates = [section for query in queries
                          if (section := (_indexed_pdf_section_context(query)
                                          or _dynamic_section_context(query))) is not None]
            selected = _named_fault_original_context(
                payload.question, payload.original_question, candidates
            )
            if selected is None:
                expected = _indexed_pdf_section_context(payload.question)
                selected = _retrieved_chunks_context(
                    " ".join(queries), expected_context=expected, expand_to_section=True,
                )
        elif payload.grouped_sections:
            selected = _dynamic_document_context(payload.question, payload.original_question)
        else:
            # Preserve the existing automatic CAN warning retrieval policy.
            queries = [q for q in (payload.question, payload.original_question) if q]
            candidates = [s for q in queries if (s := _dynamic_section_context(q))]
            selected = (max(candidates, key=lambda s: s["match_score"]) if candidates
                        else _retrieved_chunks_context(" ".join(queries)))
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if selected is None:
        return RetrieveResponse(
            found=False,
            mode="dynamic_document",
            reason="no_relevant_document_context",
        )

    content_status = "headings_only" if _is_headings_only(list(selected["lines"])) else "ok"
    if content_status == "headings_only":
        # 標題串不是答案：不可原文照念，交給 LLM 依標題說明手冊未載明步驟。
        selected = {**selected, "direct_answer": None, "required_citations": []}

    title = str(selected["title"])
    pages = list(selected["pages"])
    context_lines = list(selected["lines"])
    required_citations = list(selected["required_citations"])
    source_lines = "\n".join(f"- {SOURCE_FILE}，第 {page} 頁" for page in pages)
    sections = selected.get("sections") or [selected]
    numbered_context = "\n\n".join(
        f"【章節：{section['title']}】\n" + "\n".join(
            f"[{item['id']}] {item['text']}" for item in section["lines"]
        ) + "\n【本章結束】" for section in sections
    )
    required_text = (
        "、".join(f"[{item}]" for item in required_citations)
        if required_citations
        else "至少引用一個確實支持答案的來源行"
    )
    messages = [
        {
            "role": "system",
            "content": (
                "你是文件依據型的車輛維修手冊助理。只能使用本次提供且帶來源行號的內容回答，"
                "不得使用一般知識、其他章節或自行補完步驟。每個事實、操作與判定結果後，"
                "都必須保留對應來源行號，例如[P0008-L0041]。"
                "針對問題選擇相關檢查與下一步判定，不要整章照抄；使用者要求完整流程才列全。"
                "不同章節必須以提供的完整章節名稱分段回答，各段只能引用該章行號，不可混用接頭、端子、量測值或步驟。"
                "若提供多個可能元件，分情況回答，不必先追問。不得把使用者說有電當成所有電路已驗證。"
                "引用必須支持同段敘述；不得把否→到下一步直接合併成更換零件。"
                "表格中的『是或否』『OK或NG』是判斷欄標題，不是規格值。"
                "禁止說『文件截斷』『邏輯上應為』『推測』或任何文件未明載的結論。"
                "若章節沒有給出某項資訊，只回答『本章節未載明』。"
                "使用繁體中文純文字，不使用 Markdown、星號、井號、表格或程式碼。"
                "先提供原文明載的安全提醒，再列出完整查修步驟，不超過500字。"
            ),
        },
        {
            "role": "user",
            "content": (
                f"【動態取得的相關章節】{title}\n\n"
                f"【帶來源行號的內容】\n{numbered_context}\n\n"
                f"【回答必須涵蓋的來源行】\n{required_text}\n\n"
                f"【來源】\n{source_lines}\n\n"
                f"【問題】\n{payload.question.strip()}"
            ),
        },
    ]
    sources = [
        {
            "source_file": SOURCE_FILE,
            "page": page,
            "section_id": selected["id"],
        }
        for page in pages
    ]
    return RetrieveResponse(
        found=True,
        messages=messages,
        sources=sources,
        mode=str(selected["mode"]),
        section_title=title,
        normalized_fault=(
            str(selected["normalized_fault"])
            if selected.get("normalized_fault")
            else None
        ),
        context_lines=context_lines,
        sections=[{"title": s["title"], "pages": s["pages"],
                   "line_ids": [line["id"] for line in s["lines"]]} for s in sections],
        required_citations=required_citations,
        fallback_answer=str(selected["fallback_answer"]),
        direct_answer=(
            str(selected["direct_answer"])
            if selected.get("direct_answer")
            else None
        ),
        content_status=content_status,
    )
