"""Recognize complete source commands before accepting model-generated actions."""

from __future__ import annotations

import re


_CHINESE_COMPOUND_TARGETS = {
    "車窗": ("vehicle.window.all.set", "全部車窗", "action"),
    "全部車窗": ("vehicle.window.all.set", "全部車窗", "action"),
    "所有車窗": ("vehicle.window.all.set", "全部車窗", "action"),
    "左車窗": ("vehicle.window.left.set", "左車窗", "action"),
    "左側車窗": ("vehicle.window.left.set", "左車窗", "action"),
    "左邊車窗": ("vehicle.window.left.set", "左車窗", "action"),
    "右車窗": ("vehicle.window.right.set", "右車窗", "action"),
    "右側車窗": ("vehicle.window.right.set", "右車窗", "action"),
    "右邊車窗": ("vehicle.window.right.set", "右車窗", "action"),
    "天窗": ("vehicle.sunroof.set", "天窗", "action"),
    "車燈": ("vehicle.light.low_beam.set", "近燈", "enabled"),
    "近燈": ("vehicle.light.low_beam.set", "近燈", "enabled"),
    "近光燈": ("vehicle.light.low_beam.set", "近燈", "enabled"),
    "遠燈": ("vehicle.light.high_beam.set", "遠燈", "enabled"),
    "遠光燈": ("vehicle.light.high_beam.set", "遠燈", "enabled"),
}


def explicit_chinese_compound_commands(
    user_text: str,
) -> tuple[list[tuple[str, dict[str, bool | str]]], str] | None:
    """Resolve a complete request with several targets sharing one on/off verb.

    Only the closed target vocabulary and two imperative word orders below are
    accepted. Negation, quotations, faults and mixed actions must not become
    commands merely because they contain a matching noun or verb.
    The caller retains the untouched source as evidence for every parsed tool.
    """
    text = re.sub(r"\s+", "", str(user_text)).translate(str.maketrans(
        "车灯关开来边侧远请帮将与还", "車燈關開來邊側遠請幫將與還",
    )).rstrip("。.!！")
    text = re.sub(r"^(?:(?:請|麻煩你|麻煩|幫我|幫忙))+", "", text)
    target = "(?:" + "|".join(sorted(_CHINESE_COMPOUND_TARGETS, key=len, reverse=True)) + ")"
    separator = r"(?:以及|還有|跟|和|與|及|、|，|,)"
    targets = rf"(?P<targets>{target}(?:{separator}{target})+)"
    action = r"(?P<action>開啟|打開|開起來|關閉|關掉|關上|關起來)"
    together = r"(?:(?:都|全部|一起))?"
    suffix = r"(?:一下)?(?:吧)?"
    match = re.fullmatch(rf"{together}{action}{targets}{suffix}", text)
    if match is None:
        match = re.fullmatch(rf"(?:把|將)?{targets}{together}{action}{suffix}", text)
    if match is None:
        return None

    enabled = match.group("action") in {"開啟", "打開", "開起來"}
    commands: list[tuple[str, dict[str, bool | str]]] = []
    names: list[str] = []
    seen: set[str] = set()
    for noun in re.split(separator, match.group("targets")):
        skill, name, parameter = _CHINESE_COMPOUND_TARGETS[noun]
        if skill in seen:
            continue
        seen.add(skill)
        value = enabled if parameter == "enabled" else ("open" if enabled else "close")
        commands.append((skill, {parameter: value}))
        names.append(name)
    return commands, ("開啟" if enabled else "關閉") + "和".join(names)


def _english_request_body(user_text: str) -> str:
    text = re.sub(r"\s+", " ", str(user_text).strip()).casefold().replace("’", "'")
    please = re.match(r"please(?:,\s*|\s+)", text)
    if please is not None:
        text = text[please.end():]
    courtesy = re.match(r"(?:can|could|would|will)\s+you\s+", text)
    if courtesy is not None:
        text = text[courtesy.end():]
    # A question mark is accepted for explicit polite requests, rather than
    # treating every sentence ending in '?' as a request to execute a tool.
    text = text.rstrip(".!?。！？" if courtesy is not None or please is not None else ".!。！").strip()
    text = re.sub(r"^please(?:,\s*|\s+)", "", text)
    return re.sub(r"(?:,\s*please|\s+please|\s+for me)+$", "", text).strip()


def explicit_english_low_beam_command(
    user_text: str,
) -> tuple[str, dict[str, bool], str] | None:
    """Resolve single imperative/polite headlight requests and their polarity.

    Full matching excludes negation, quoted/reported speech, capability-only
    questions, faults and compound requests. Unqualified headlights follow the catalog's rule
    of referring to low beams; high beams and other tools are not matched.
    """
    text = _english_request_body(user_text)
    prefix = r"(?:please(?:,\s*|\s+))?"
    suffix = r"(?:,\s*please|\s+please)?"
    article = r"(?:(?:the|my|all(?:\s+the)?)\s+)?"
    noun = r"(?:head\s*lights?|low[-\s]+beams?(?:\s+(?:head\s*)?lights?)?)"
    action = r"open|close|enable|disable|activate|deactivate|turn on|turn off|switch on|switch off|shut off"
    match = re.fullmatch(
        rf"{prefix}(?P<action>{action})\s+{article}{noun}{suffix}", text,
    )
    if match is not None:
        enabled = match.group("action") in {"open", "enable", "activate", "turn on", "switch on"}
    else:
        match = re.fullmatch(
            rf"{prefix}(?:turn|switch)\s+{article}{noun}\s+(?P<state>on|off){suffix}",
            text,
        )
        if match is None:
            return None
        enabled = match.group("state") == "on"

    return (
        "vehicle.light.low_beam.set",
        {"enabled": enabled},
        "Turn on the low beams" if enabled else "Turn off the low beams",
    )


def explicit_english_window_command(
    user_text: str,
) -> tuple[str, dict[str, str], str] | None:
    """Resolve complete window requests; unspecified sides retain all-window policy."""
    text = _english_request_body(user_text)
    side = r"left|right|driver(?:'s)?(?:\s+side)?|passenger(?:'s)?(?:\s+side)?"
    target = rf"(?:all(?:\s+of)?\s+)?(?:(?:the|my)\s+)?(?:(?P<side>{side})\s+)?windows?"
    match = re.fullmatch(rf"(?P<action>open|close|lower|raise|roll down|roll up)\s+{target}", text)
    if match is not None:
        action = "open" if match.group("action") in {"open", "lower", "roll down"} else "close"
    else:
        match = re.fullmatch(rf"roll\s+{target}\s+(?P<direction>down|up)", text)
        if match is None:
            return None
        action = "open" if match.group("direction") == "down" else "close"

    requested_side = match.group("side") or ""
    if requested_side.startswith(("left", "driver")):
        resolved_side, name = "left", "the left window"
    elif requested_side.startswith(("right", "passenger")):
        resolved_side, name = "right", "the right window"
    else:
        resolved_side, name = "all", "all windows"
    return f"vehicle.window.{resolved_side}.set", {"action": action}, f"{action.capitalize()} {name}"
