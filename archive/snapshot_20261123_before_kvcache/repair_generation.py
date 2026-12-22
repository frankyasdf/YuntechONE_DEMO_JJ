"""Line-based repair generation on the existing Qwen instance; repair only.

Earlier versions forced a JSON schema through a llama.cpp grammar. Measured on
Orin (2026-11-23) the grammar made decoding ~4x slower (about 7 vs 30 tok/s),
so large chapters timed out. The model now writes plain lines
"檢查項目[來源編號]", which are parsed here and still go through the same
citation validation in repair_answer.py.
"""
import re
import time
from repair_text import source_check_groups

_SOURCE_ID = re.compile(r"\[([A-Z][A-Z0-9-]{4,40})\]")
_ITEM_LINE = re.compile(r"^\s*(?:[-*•]\s*)?(?:\d+[.、．)]\s*)?(.+?)\s*((?:\[\s*\d+\s*\]\s*[,，、]?\s*)+)[。.]?\s*$")
_PARTIAL_CITATION = re.compile(r"\[\s*\d*\s*\]?|\[\s*\d+\s*$")
_TRAILING_BASIS = re.compile(r"[，,]?\s*依據\s*$")


def _summary_groups(messages, numbers):
    """Expose the chapter's check directions (all of them must be listed)."""
    rows = re.findall(
        r"^\[([A-Z][A-Z0-9-]{4,40})\]\s*(.*)$",
        "\n".join(message["content"] for message in messages), re.M,
    )
    return [(group["title"], [numbers[source] for source in group["source_ids"]])
            for group in source_check_groups([{"id": source, "text": text} for source, text in rows])]


def parse_repair_lines(text, references):
    """Turn model lines "項目[3][4]" into "1. 項目[P0002-L0083]..." (unknown numbers dropped)."""
    items, seen = [], set()
    for line in str(text or "").splitlines():
        match = _ITEM_LINE.match(line)
        if not match:
            continue
        # The prompt lists directions as "標題，依據[n]"; the model sometimes copies "依據".
        body = _TRAILING_BASIS.sub("", match.group(1).strip()).rstrip("：:，,")
        cites = list(dict.fromkeys(references[int(n)] for n in re.findall(r"\d+", match.group(2))
                                   if int(n) in references))
        key = re.sub(r"\s+", "", body)
        if body and cites and key not in seen:
            seen.add(key)
            items.append(body + "".join(f"[{cite}]" for cite in cites))
    return "\n".join(f"{index}. {item}" for index, item in enumerate(items, 1))


def display_partial(text):
    """What the HMI shows while decoding: numbered lines without source numbers."""
    lines = []
    for line in str(text or "").splitlines():
        visible = _TRAILING_BASIS.sub("", _PARTIAL_CITATION.sub("", line))
        visible = re.sub(r"^\s*(?:[-*•]\s*)?(?:\d+[.、．)]\s*)?", "", visible).strip()
        if visible:
            lines.append(f"{len(lines) + 1}. {visible}")
    return "\n".join(lines)


def generate_structured_repair(llm, messages, max_tokens=320, *, max_seconds=None, on_text=None):
    """Generate every check direction of the chapter as cited lines.

    `on_text(partial)` receives the display text while decoding (逐字輸出);
    the returned answer keeps full source IDs for validation.
    """
    started = time.perf_counter()
    from llama_cpp import StoppingCriteriaList

    concise = max_tokens <= 900
    ids = list(dict.fromkeys(re.findall(
        r"^\[([A-Z][A-Z0-9-]{4,40})\]", "\n".join(m["content"] for m in messages), re.M)))
    if not ids:
        raise ValueError("維修生成缺少可引用來源")
    # Keep verbose PDF line IDs outside the decoder. A numeric reference is
    # expanded back to its original ID before the existing citation checks.
    references = {index: source for index, source in enumerate(ids, 1)}
    numbers = {source: index for index, source in references.items()}
    compact_messages = [
        {**message, "content": _SOURCE_ID.sub(
            lambda match: f"[{numbers[match.group(1)]}]" if match.group(1) in numbers else match.group(0),
            message["content"],
        )}
        for message in messages
    ]
    groups = _summary_groups(messages, numbers)
    coverage = ""
    if groups:
        coverage = (f"手冊這一章共有以下 {len(groups)} 個檢查方向，必須依序全部列出，不可省略、合併或自行新增："
                    + "；".join(
                        f"{index}. {heading}，依據" + "、".join(f"[{source}]" for source in sources)
                        for index, (heading, sources) in enumerate(groups, 1))
                    + "。每項寫出檢查對象及手冊列出的具體異常或狀態。")
    prompts = compact_messages + [{"role": "user", "content":
        "請直接輸出檢查項目，每行一項，格式：「檢查項目[來源編號]」，例如「檢查保險絲是否燒毀[3]」。"
        "每項60字以內，來源編號只能用資料前的[數字]，選真正支持該項的編號。不要輸出其他文字。" + coverage}]
    prompt = llm._build_qwen_prompt(prompts, thinking=False)
    count = len(llm.model.tokenize(prompt.encode("utf-8")))
    # Listing every direction needs room: about 40 tokens and 1.2 s per item on Orin.
    wanted = max(max_tokens, 40 * len(groups) + 32) if groups else max_tokens
    budget = min(wanted, llm.n_ctx - count - 16)
    if budget < 128:
        raise ValueError("維修資料超過模型上下文容量")
    if max_seconds is None:
        max_seconds = max(12.0, 6.0 + 1.2 * len(groups)) if concise else 45.0
    if max_seconds <= 0:
        raise ValueError("維修生成時間上限必須大於零")
    prepared = time.perf_counter()
    timed_out = False
    finish_reason = None
    text = ""
    with llm._lock:
        inference_started = time.perf_counter()

        def stop_after_deadline(_input_ids, _logits):
            nonlocal timed_out
            timed_out = time.perf_counter() - inference_started >= max_seconds
            return timed_out

        stream = llm.model.create_completion(
            prompt=prompt, max_tokens=budget,
            temperature=0.0, top_p=1.0, top_k=1, min_p=0.0,
            repeat_penalty=1.0, stop=["<|im_end|>", "<|endoftext|>"],
            echo=False, stream=True,
            stopping_criteria=StoppingCriteriaList([stop_after_deadline]),
        )
        for chunk in stream:
            choice = chunk["choices"][0]
            delta = str(choice.get("text") or "")
            if choice.get("finish_reason") is not None:
                finish_reason = choice.get("finish_reason")
            if delta:
                text += delta
                if on_text is not None:
                    on_text(display_partial(text))
    completed = time.perf_counter()
    print(
        f"[REPAIR/LLM/TIMING] prepare={prepared - started:.3f}s, "
        f"lock_wait={inference_started - prepared:.3f}s, "
        f"inference={completed - inference_started:.3f}s, "
        f"prompt_tokens={count}, chars={len(text)}, source_ids={len(ids)}, directions={len(groups)}, "
        f"budget={budget}, limit={max_seconds:.1f}s, timed_out={timed_out}",
        flush=True,
    )
    if timed_out:
        return {"answer": "", "finish_reason": "timeout"}
    if finish_reason == "length":
        return {"answer": "", "finish_reason": "length"}
    return {"answer": parse_repair_lines(text, references), "finish_reason": finish_reason}
