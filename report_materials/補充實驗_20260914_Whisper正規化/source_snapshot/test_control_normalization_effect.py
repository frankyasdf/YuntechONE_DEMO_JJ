from llm_intent_classifier import LLMIntentClassifier


classifier = LLMIntentClassifier(
    n_ctx=4096
)


# Whisper 常見錯誤 / 口語化測試案例
tests = [
    # 遠燈
    "開啟元燈",
    "關閉元光燈",
    "打開遠光",
    "關遠燈",

    # 近燈
    "開起車燈",
    "關掉近燈",

    # 天窗
    "打開天窗戶",
    "關掉天窗",
    "把天窗關起來",

    # 車窗
    "打開左邊車窗",
    "關掉右邊車窗",
    "打開全部窗戶",

    # 引擎
    "啟動發動機",
    "關掉引擎",

    # 冷氣
    "請把冷汽打開",
    "關掉空調",

    # 風量
    "車裡很悶",
    "增加風量",

    # 音量
    "提高聲音",
    "小聲一點",

    # 方向燈
    "開左轉燈",
    "關掉轉向燈",

    # 煞車燈
    "打開剎車燈",

    # 導航
    "帶我去工程館",
]


success = 0

for text in tests:

    result = classifier.classify(
        text,
        source_language="zh"
    )

    print("=" * 70)
    print("INPUT:", text)
    print("NORMALIZED:", result.get("normalized_text"))
    print("INTENT:", result.get("intent"))
    print("SKILLS:", result.get("skills"))

    if result.get("skills"):
        success += 1


print("=" * 70)
print(f"SUCCESS: {success}/{len(tests)}")
print(f"ACCURACY: {success / len(tests) * 100:.2f}%")
