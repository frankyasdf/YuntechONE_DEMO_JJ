    )

    if x.ndim != 2:
        raise RuntimeError(
            f"Expected projected speech [S,D], got {x.shape}"
        )

    if x.shape[1] != QWEN_DIM:
        raise RuntimeError(
            f"Projected dim={x.shape[1]}, expected QWEN_DIM={QWEN_DIM}"
        )

    x = x[:MAX_SPEECH_TOKENS]
    n_speech = int(x.shape[0])

    if n_speech <= 0:
        raise RuntimeError("No projected speech tokens to decode")

    if n_speech + max_new_tokens + 8 > QWEN_N_CTX:
        raise RuntimeError(
            f"Context too small: speech={n_speech}, "
            f"max_new_tokens={max_new_tokens}, n_ctx={QWEN_N_CTX}"
        )

    ctx = llm._ctx.ctx

    # Start a clean debug sequence.
    llama_cpp.llama_memory_clear(
        llama_cpp.llama_get_memory(ctx),
        True,
    )

    # Feed Projector output directly as Qwen input embeddings.
    speech_batch = llama_cpp.llama_batch_init(
        n_speech,
        QWEN_DIM,
        1,
    )

    token_batch = None
    sampler = None
    generated = []

    try:
        if not speech_batch.embd:
            raise RuntimeError(
                "llama_batch_init did not allocate embedding input buffer"
            )

        embd_array = np.ctypeslib.as_array(
            speech_batch.embd,
            shape=(n_speech * QWEN_DIM,),
        )
        embd_array[:] = x.reshape(-1)

        for i in range(n_speech):
            speech_batch.pos[i] = i
            speech_batch.n_seq_id[i] = 1
            speech_batch.seq_id[i][0] = 0
            # Only the final speech position needs logits to start generation.
            speech_batch.logits[i] = 1 if i == n_speech - 1 else 0

        speech_batch.n_tokens = n_speech

        if torch.cuda.is_available():
            torch.cuda.synchronize()

        t0 = time.perf_counter()

        rc = llama_cpp.llama_decode(
            ctx,
            speech_batch,
        )

        if rc != 0:
            raise RuntimeError(
                f"llama_decode(debug speech) failed: rc={rc}"
            )

        llama_cpp.llama_synchronize(ctx)
        prefill_sec = time.perf_counter() - t0

        vocab = llama_cpp.llama_model_get_vocab(llm.model)
        params = llama_cpp.llama_sampler_chain_default_params()
        sampler = llama_cpp.llama_sampler_chain_init(params)
        llama_cpp.llama_sampler_chain_add(
            sampler,
            llama_cpp.llama_sampler_init_greedy(),
        )

        token_id = int(
            llama_cpp.llama_sampler_sample(
                sampler,
                ctx,
                -1,
            )
        )

        token_batch = llama_cpp.llama_batch_init(
            1,
            0,
            1,
        )

        t0 = time.perf_counter()

        for step in range(max_new_tokens):
            if llama_cpp.llama_vocab_is_eog(
                vocab,
                token_id,
            ):
                break

            generated.append(token_id)

            token_batch.n_tokens = 1
            token_batch.token[0] = int(token_id)
            token_batch.pos[0] = int(n_speech + len(generated) - 1)
            token_batch.n_seq_id[0] = 1
            token_batch.seq_id[0][0] = 0
            token_batch.logits[0] = 1

            rc = llama_cpp.llama_decode(
                ctx,
                token_batch,
            )

            if rc != 0:
                raise RuntimeError(
                    f"llama_decode(debug token) failed at step={step}: rc={rc}"
                )

            token_id = int(
                llama_cpp.llama_sampler_sample(
                    sampler,
                    ctx,
                    -1,
                )
            )

        llama_cpp.llama_synchronize(ctx)
        decode_sec = time.perf_counter() - t0

    finally:
        llama_cpp.llama_batch_free(speech_batch)
        if token_batch is not None:
            llama_cpp.llama_batch_free(token_batch)
        if sampler is not None:
            llama_cpp.llama_sampler_free(sampler)

    transcript = (
        llm.detokenize(
            generated,
            special=False,
        )
        .decode(
            "utf-8",
            errors="replace",
        )
        .strip()
    )

    print()
    print("=" * 78)
    print("DEBUG: QWEN UNDERSTOOD SPEECH AS TEXT")
    print("=" * 78)
    print(transcript if transcript else "[EMPTY OUTPUT]")
    print("=" * 78)
    print(
        f"Debug speech prefill : {prefill_sec * 1000:.1f} ms"
    )
    print(
        f"Debug text decode    : {decode_sec * 1000:.1f} ms"
    )
    print(
        f"Generated tokens     : {len(generated)}"
    )
    print(
        "NOTE: this debug transcript is NOT used by RAG. "
        "The normal no-transcript retrieval path is rebuilt afterwards."
    )

    return {
        "transcript": transcript,
        "prefill_sec": prefill_sec,
        "decode_sec": decode_sec,
        "generated_ids": generated,
    }


# ============================================================
# Final GGUF answer: reuse speech KV cache, no transcript


