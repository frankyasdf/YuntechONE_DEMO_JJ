"""Grammar-constrained generation on the existing Qwen instance; repair only."""
import json
import re
import time
from repair_text import source_check_groups


def _summary_groups(messages, numbers):
    """Expose available source directions without prescribing the answer count."""
    rows = re.findall(
        r"^\[([A-Z][A-Z0-9-]{4,40})\]\s*(.*)$",
        "\n".join(message["content"] for message in messages), re.M,
    )
    return [(group["title"], [numbers[source] for source in group["source_ids"]])
            for group in source_check_groups([{"id": source, "text": text} for source, text in rows])]


def generate_structured_repair(llm, messages, max_tokens=320, *, max_seconds=None):
    started = time.perf_counter()
    from llama_cpp import LlamaGrammar, StoppingCriteriaList

    concise = max_tokens <= 900
    if max_seconds is None:
        max_seconds = 12.0 if concise else 45.0
    if max_seconds <= 0:
        raise ValueError("維修生成時間上限必須大於零")

    ids = list(dict.fromkeys(re.findall(
        r"^\[([A-Z][A-Z0-9-]{4,40})\]", "\n".join(m["content"] for m in messages), re.M)))
    if not ids:
        raise ValueError("維修生成缺少可引用來源")
    # Keep verbose PDF line IDs outside the decoder. A numeric reference is
    # expanded back to its original ID before the existing citation checks.
    references = {index: source for index, source in enumerate(ids, 1)}
    numbers = {source: index for index, source in references.items()}
    compact_messages = [
        {**message, "content": re.sub(
            r"\[([A-Z][A-Z0-9-]{4,40})\]",
            lambda match: f"[{numbers[match.group(1)]}]" if match.group(1) in numbers else match.group(0),
            message["content"],
        )}
        for message in messages
    ]
    schema = {
        "type": "object", "properties": {"items": {
            "type": "array", "minItems": 1,
            "items": {"type": "object", "properties": {
                "text": {"type": "string", "minLength": 1, "maxLength": 60 if max_tokens <= 900 else 120},
                "sources": {"type": "array", "minItems": 1, "maxItems": 3,
                            "items": {"type": "integer", "enum": list(references)}},
            }, "required": ["text", "sources"], "additionalProperties": False},
        }}, "required": ["items"], "additionalProperties": False,
    }
    groups = _summary_groups(messages, numbers) if concise else []
    if groups:
        # A ceiling based on this chapter prevents repetition without forcing
        # a fixed answer count or omitting a source direction.
        schema["properties"]["items"]["maxItems"] = len(groups)
    coverage = ""
    if groups:
        coverage = "手冊有以下檢查方向，依問題涵蓋適用方向，項目數由內容決定，不湊固定數量：" + "；".join(
            f"{index}. {heading}，依據" + "、".join(f"[{source}]" for source in sources)
            for index, (heading, sources) in enumerate(groups, 1)
        ) + "。每項寫出檢查對象及手冊列出的具體異常或狀態，不可只複製檢查標題。"
    prompts = compact_messages + [{"role": "user", "content":
        '請輸出 JSON：{"items":[{"text":"檢查方向","sources":[1]}]}。'
        "資料前的[數字]是來源編號。不要在text內寫引用。"
        "sources只能選本次資料中真正支持該項敘述的數字編號。" + coverage}]
    prompt = llm._build_qwen_prompt(prompts, thinking=False)
    count = len(llm.model.tokenize(prompt.encode("utf-8")))
    # This is a hard token ceiling. Large chapters use the source excerpt
    # fallback rather than silently increasing voice latency.
    budget = min(max_tokens, llm.n_ctx - count - 16)
    if budget < 128:
        raise ValueError("維修資料超過模型上下文容量")
    grammar = LlamaGrammar.from_json_schema(json.dumps(schema), verbose=False)
    prepared = time.perf_counter()
    timed_out = False
    with llm._lock:
        inference_started = time.perf_counter()

        def stop_after_deadline(_input_ids, _logits):
            nonlocal timed_out
            timed_out = time.perf_counter() - inference_started >= max_seconds
            return timed_out

        response = llm.model.create_completion(
            prompt=prompt, grammar=grammar, max_tokens=budget,
            temperature=0.0, top_p=1.0, top_k=1, min_p=0.0,
            repeat_penalty=1.0, stop=["<|im_end|>", "<|endoftext|>"],
            echo=False, stream=False,
            stopping_criteria=StoppingCriteriaList([stop_after_deadline]),
        )
    completed = time.perf_counter()
    usage = response.get("usage") or {}
    completion_tokens = int(usage.get("completion_tokens") or 0)
    print(
        f"[REPAIR/LLM/TIMING] prepare={prepared - started:.3f}s, "
        f"lock_wait={inference_started - prepared:.3f}s, "
        f"inference={completed - inference_started:.3f}s, "
        f"prompt_tokens={usage.get('prompt_tokens', count)}, "
        f"completion_tokens={completion_tokens}, source_ids={len(ids)}, "
        f"budget={budget}, limit={max_seconds:.1f}s, timed_out={timed_out}",
        flush=True,
    )
    choice = response["choices"][0]
    if timed_out:
        return {"answer": "", "finish_reason": "timeout"}
    if choice.get("finish_reason") == "length":
        return {"answer": "", "finish_reason": "length"}
    parsed = json.loads(choice["text"])
    answer = "\n".join(f"{index}. {item['text']}" + "".join(f"[{references[s]}]" for s in item["sources"])
                       for index, item in enumerate(parsed["items"], 1))
    return {"answer": answer, "finish_reason": choice.get("finish_reason")}
