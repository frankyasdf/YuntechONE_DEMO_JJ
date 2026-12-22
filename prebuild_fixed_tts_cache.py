#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
from pathlib import Path

from cached_dual_language_tts import DualLanguageTTS
from fixed_skill_reply import all_fixed_texts


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--zh-model-dir",
        type=Path,
        default=Path("TTS_Models/PrimeTTS"),
    )
    parser.add_argument(
        "--en-model-dir",
        type=Path,
        default=Path(
            "TTS_Models/vits-piper-en_US-lessac-medium"
        ),
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path("audio/fixed_tts_cache_primetts"),
    )
    parser.add_argument("--zh-gain-db", type=float, default=3.0)
    parser.add_argument("--en-gain-db", type=float, default=0.0)
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()

    tts = DualLanguageTTS(
        zh_model_dir=args.zh_model_dir,
        en_model_dir=args.en_model_dir,
        zh_gain_db=args.zh_gain_db,
        en_gain_db=args.en_gain_db,
        speed=args.speed,
        num_threads=args.threads,
        cache_dir=args.cache_dir,
        debug=False,
    )

    total = generated = existing = 0
    for language in ("zh", "en"):
        texts = all_fixed_texts(language)
        for index, text in enumerate(texts, start=1):
            path, hit, seconds = tts.cache_fixed(
                text,
                language=language,
            )
            total += 1
            if hit:
                existing += 1
                state = "已有"
            else:
                generated += 1
                state = f"生成 {seconds:.3f}s"
            print(
                f"[{language} {index}/{len(texts)}] "
                f"{state}：{text}"
            )
            print(f"  {path}")

    print()
    print(f"固定回覆總數：{total}")
    print(f"本次新生成：{generated}")
    print(f"原有快取：{existing}")
    print(f"快取位置：{args.cache_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
