#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Router 驗證後，由 Python 產生固定中英文車控回覆。
一般聊天仍保留 Qwen 的自然語言回覆。
"""

from __future__ import annotations

import json
from typing import Any

from skill_router import RouteResult


def _sig(skill: str, arguments: dict[str, Any]) -> str:
    return skill + "|" + json.dumps(
        arguments,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


REPLIES: dict[str, dict[str, str]] = {}


def _add(
    skill: str,
    arguments: dict[str, Any],
    zh: str,
    en: str,
) -> None:
    REPLIES[_sig(skill, arguments)] = {
        "zh": zh,
        "en": en,
    }


_add("vehicle.engine.set", {"enabled": True},
     "好的，將啟動引擎。", "Okay, I'll start the engine.")
_add("vehicle.engine.set", {"enabled": False},
     "好的，將關閉引擎。", "Okay, I'll stop the engine.")
_add("vehicle.battery.read", {},
     "正在查詢剩餘電量。", "Checking the remaining battery level.")

for skill, zh_name, en_name in (
    ("vehicle.light.flash.set", "遠燈快閃五次", "high beams five times"),
    ("vehicle.light.high_beam.set", "遠光燈", "high beams"),
    ("vehicle.light.low_beam.set", "近光燈", "low beams"),
    ("vehicle.light.driving.set", "行車燈", "driving light"),
    ("vehicle.light.brake.set", "煞車燈", "brake light"),
):
    _add(skill, {"enabled": True},
         f"好的，將開啟{zh_name}。",
         f"Okay, I'll turn on the {en_name}.")
    _add(skill, {"enabled": False},
         f"好的，將關閉{zh_name}。",
         f"Okay, I'll turn off the {en_name}.")

for side, zh_name, en_name in (
    ("left", "左方向燈", "left turn signal"),
    ("right", "右方向燈", "right turn signal"),
):
    _add(
        "vehicle.turn_signal.set",
        {"side": side},
        f"好的，將開啟{zh_name}。",
        f"Okay, I'll turn on the {en_name}.",
    )

_add(
    "vehicle.turn_signal.set",
    {"side": "off"},
    "好的，將關閉方向燈。",
    "Okay, I'll turn off the turn signals.",
)

for skill, zh_name, en_name in (
    ("vehicle.sunroof.set", "天窗", "sunroof"),
    ("vehicle.window.left.set", "左側車窗", "left window"),
    ("vehicle.window.right.set", "右側車窗", "right window"),
    ("vehicle.window.all.set", "全部車窗", "windows"),
):
    for action, zh_verb, en_verb in (
        ("open", "開啟", "open"),
        ("close", "關閉", "close"),
        ("up", "升起", "raise"),
        ("down", "降下", "lower"),
    ):
        _add(
            skill,
            {"action": action},
            f"好的，將{zh_verb}{zh_name}。",
            f"Okay, I'll {en_verb} the {en_name}.",
        )

for action, zh, en in (
    ("mute", "好的，將靜音。", "Okay, I'll mute the audio."),
    ("unmute", "好的，將取消靜音。", "Okay, I'll unmute the audio."),
    ("increase", "好的，將提高音量。", "Okay, I'll raise the volume."),
    ("decrease", "好的，將降低音量。", "Okay, I'll lower the volume."),
):
    _add("audio.volume.set", {"action": action}, zh, en)

for action, zh, en in (
    ("on", "好的，將開啟空調。", "Okay, I'll turn on the air conditioning."),
    ("off", "好的，將關閉空調。", "Okay, I'll turn off the air conditioning."),
    ("increase", "好的，將提高車內溫度。", "Okay, I'll raise the cabin temperature."),
    ("decrease", "好的，將降低車內溫度。", "Okay, I'll lower the cabin temperature."),
    ("set", "好的，將調整車內溫度。", "Okay, I'll adjust the cabin temperature."),
):
    _add("climate.ac.set", {"action": action}, zh, en)

for action, zh, en in (
    ("increase", "好的，將提高風量。", "Okay, I'll increase the fan speed."),
    ("decrease", "好的，將降低風量。", "Okay, I'll decrease the fan speed."),
    ("minimum", "好的，將風量調到最小。", "Okay, I'll set the fan to minimum."),
    ("maximum", "好的，將風量調到最大。", "Okay, I'll set the fan to maximum."),
):
    _add("climate.fan.set", {"action": action}, zh, en)

destinations = {
    "gate": ("校門", "the main gate"),
    "engineering_hall": ("工程館", "the Engineering Hall"),
    "gym": ("體育館", "the gym"),
    "activity_center": ("活動中心", "the Activity Center"),
    "design": ("設計學院", "the College of Design"),
    "humanities": ("人文學院", "the College of Humanities"),
    "management": ("管理學院", "the College of Management"),
    "yuntai_hall": ("雲泰館", "Yuntai Hall"),
    "parking": ("停車場", "the parking lot"),
}
for destination, (zh_name, en_name) in destinations.items():
    _add(
        "navigation.start",
        {"destination": destination},
        f"請確認是否開始導航至{zh_name}。",
        f"Please confirm navigation to {en_name}.",
    )

_add("voiceprint.register", {},
     "請確認是否開始註冊聲紋。",
     "Please confirm voiceprint registration.")
_add("voiceprint.delete", {},
     "請確認是否刪除聲紋。",
     "Please confirm voiceprint deletion.")
_add("system.hidden_mode.activate", {},
     "好的，將啟動隱藏模式。",
     "Okay, I'll activate hidden mode.")


STATUS = {
    "zh": {
        "confirmation": "這項操作需要您的確認。",
        "voiceprint": "這項操作需要先完成聲紋驗證。",
        "low": "我不確定您的指令，這次不會執行。",
        "rejected": "這項操作目前無法執行。",
    },
    "en": {
        "confirmation": "This action requires your confirmation.",
        "voiceprint": "Voiceprint verification is required first.",
        "low": "I'm not confident about that command, so it won't run.",
        "rejected": "This action cannot be performed right now.",
    },
}


def reply_for_skill(
    skill: str,
    arguments: dict[str, Any],
    language: str,
) -> str:
    language = "en" if language == "en" else "zh"
    item = REPLIES.get(_sig(skill, arguments))
    if item:
        return item[language]
    return (
        "Okay, I'll prepare that action."
        if language == "en"
        else "好的，將準備執行這項操作。"
    )


ACKNOWLEDGEMENTS = {
    "zh": "好的。",
    "en": "Okay.",
}


def _remove_repeated_ack(
    text: str,
    language: str,
) -> str:
    """
    多 Skill 時移除每個動作前重複的「好的／Okay」。

    中文：
      好的，將開啟天窗。 -> 將開啟天窗。

    英文：
      Okay, I'll open the sunroof.
      -> I'll open the sunroof.
    """
    value = str(text or "").strip()

    if language == "en":
        for prefix in (
            "Okay, ",
            "Okay. ",
        ):
            if value.startswith(prefix):
                return value[len(prefix):].strip()
        return value

    for prefix in (
        "好的，",
        "好的。",
    ):
        if value.startswith(prefix):
            return value[len(prefix):].strip()
    return value


def _prepare_multi_skill_items(
    items: list[str],
    language: str,
) -> list[str]:
    """
    單一 Skill 維持完整回覆。

    多 Skill：
      只播放一次確認詞，
      後續每個動作使用無確認詞的固定 WAV。
    """
    cleaned = [
        str(item).strip()
        for item in items
        if str(item).strip()
    ]

    if len(cleaned) <= 1:
        return cleaned

    actions = [
        _remove_repeated_ack(item, language)
        for item in cleaned
    ]

    return [
        ACKNOWLEDGEMENTS[language],
        *actions,
    ]


def all_fixed_texts(language: str) -> list[str]:
    language = "en" if language == "en" else "zh"

    full_replies = {
        item[language]
        for item in REPLIES.values()
    }

    # 單一指令使用完整句；
    # 多指令使用一次確認詞 + 無確認詞動作句。
    action_only_replies = {
        _remove_repeated_ack(text, language)
        for text in full_replies
    }

    texts = set(full_replies)
    texts.update(action_only_replies)
    texts.add(ACKNOWLEDGEMENTS[language])
    texts.update(STATUS[language].values())

    return sorted(
        text
        for text in texts
        if str(text).strip()
    )


def _all_statuses(route_result: RouteResult) -> set[str]:
    statuses = {str(route_result.status or "")}
    for item in route_result.item_results:
        if isinstance(item, dict):
            statuses.add(str(item.get("status") or ""))
    return statuses


def apply_reply_policy(
    decision: dict[str, Any],
    route_result: RouteResult | None,
    language: str,
) -> dict[str, Any]:
    language = "en" if language == "en" else "zh"
    result = dict(decision)
    skills = result.get("skills")

    if not isinstance(skills, list) or not skills:
        result["reply_mode"] = "dynamic_conversation"
        result["fixed_reply_items"] = []
        return result

    if route_result is not None and route_result.approved:
        raw_items = [
            reply_for_skill(
                str(skill.get("skill") or ""),
                skill.get("arguments")
                if isinstance(skill.get("arguments"), dict)
                else {},
                language,
            )
            for skill in skills
            if isinstance(skill, dict)
        ]

        items = _prepare_multi_skill_items(
            raw_items,
            language,
        )
    else:
        statuses = (
            _all_statuses(route_result)
            if route_result is not None
            else set()
        )

        # 單一導航或聲紋指令需要確認時，使用具體固定句。
        if (
            "confirmation_required" in statuses
            and len(skills) == 1
            and isinstance(skills[0], dict)
        ):
            skill = skills[0]
            items = [
                reply_for_skill(
                    str(skill.get("skill") or ""),
                    skill.get("arguments")
                    if isinstance(skill.get("arguments"), dict)
                    else {},
                    language,
                )
            ]
        elif "voiceprint_required" in statuses:
            items = [STATUS[language]["voiceprint"]]
        elif "confirmation_required" in statuses:
            items = [STATUS[language]["confirmation"]]
        elif "low_confidence" in statuses:
            items = [STATUS[language]["low"]]
        else:
            items = [STATUS[language]["rejected"]]

    items = [str(item).strip() for item in items if str(item).strip()]
    result["assistant_response"] = (
        " ".join(items)
        if language == "en"
        else "".join(items)
    )
    result["fixed_reply_items"] = items
    result["reply_mode"] = "fixed_skill"
    return result
