#!/usr/bin/env python3
"""Validate repair answers against source-line citations returned by RAG."""

from __future__ import annotations

import re
from typing import Any


SOURCE_CITATION = re.compile(r"\[([A-Z][A-Z0-9-]{4,40})\]")


def strip_source_citations(text: Any) -> str:
    value = SOURCE_CITATION.sub("", str(text or ""))
    value = re.sub(r"[ \t]+\n", "\n", value)
    value = re.sub(r" {2,}", " ", value)
    return re.sub(r"\n{3,}", "\n\n", value).strip()


def select_grounded_repair_answer(
    generated_answer: Any,
    grounding: dict[str, Any],
) -> tuple[str, bool, str]:
    """Return a safe answer, replacing ungrounded generation with OCR flow."""
    generated = str(generated_answer or "").strip()
    fallback = str(grounding.get("fallback_answer") or "").strip()
    allowed = {
        str(item.get("id"))
        for item in grounding.get("context_lines") or []
        if isinstance(item, dict) and item.get("id")
    }
    required = {
        str(item)
        for item in grounding.get("required_citations") or []
        if item
    }
    cited = set(SOURCE_CITATION.findall(generated))

    reason = "ok"
    if not generated:
        reason = "empty_generation"
    elif cited - allowed:
        reason = "unknown_citation"
    elif required and not required.issubset(cited):
        reason = "missing_required_citations"
    elif allowed and not cited:
        reason = "missing_citations"

    if reason != "ok":
        if not fallback:
            raise ValueError(f"維修回答未通過來源驗證且無原文備援：{reason}")
        return strip_source_citations(fallback), True, reason
    return strip_source_citations(generated), False, reason

