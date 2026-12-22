#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
skill_router.py

多 Skill 安全路由器：
- 支援 execute_skills 陣列。
- 每個 Skill 都獨立做白名單、安全條件與 confidence 驗證。
- Batch 必須全部通過，整批才 approved=True。
- 第一階段固定 DRY RUN，不 import Canbus.py、不送 CAN。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from skill_registry import resolve_route


@dataclass(frozen=True)
class RouteResult:
    status: str
    approved: bool
    dry_run: bool
    message: str
    decision: dict[str, Any]
    route: dict[str, Any] | None = None
    routes: list[dict[str, Any]] = field(
        default_factory=list
    )
    item_results: list[dict[str, Any]] = field(
        default_factory=list
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SkillRouter:
    def __init__(
        self,
        *,
        min_confidence: float = 0.65,
        max_skills_per_request: int = 8,
    ) -> None:
        if not 0.0 <= min_confidence <= 1.0:
            raise ValueError(
                "min_confidence 必須介於 0 和 1"
            )
        if max_skills_per_request < 1:
            raise ValueError(
                "max_skills_per_request 必須至少為 1"
            )

        self.min_confidence = float(min_confidence)
        self.max_skills_per_request = int(
            max_skills_per_request
        )

    @staticmethod
    def _confidence(decision: dict[str, Any]) -> float:
        try:
            score = float(
                decision.get("confidence", 0.0)
            )
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, min(1.0, score))

    def _route_single(
        self,
        decision: dict[str, Any],
        *,
        confirmed: bool,
        voiceprint_verified: bool,
    ) -> RouteResult:
        confidence = self._confidence(decision)
        if confidence < self.min_confidence:
            return RouteResult(
                status="low_confidence",
                approved=False,
                dry_run=True,
                message=(
                    f"意圖信心分數 {confidence:.2f} "
                    f"低於門檻 {self.min_confidence:.2f}。"
                ),
                decision=decision,
            )

        skill = decision.get("skill")
        arguments = decision.get("arguments", {})

        if not isinstance(skill, str):
            return RouteResult(
                status="invalid_skill",
                approved=False,
                dry_run=True,
                message="skill 必須是字串。",
                decision=decision,
            )

        if not isinstance(arguments, dict):
            return RouteResult(
                status="invalid_arguments",
                approved=False,
                dry_run=True,
                message="arguments 必須是 JSON object。",
                decision=decision,
            )

        route = resolve_route(skill, arguments)
        if route is None:
            return RouteResult(
                status="skill_not_whitelisted",
                approved=False,
                dry_run=True,
                message=(
                    "Skill 或參數不在白名單中。"
                ),
                decision=decision,
            )

        route_dict = route.to_dict()

        if not route.legacy_enabled:
            return RouteResult(
                status="legacy_route_disabled",
                approved=False,
                dry_run=True,
                message=(
                    "舊 demov4.2.py 原本停用或"
                    "尚未實作此路徑。"
                ),
                decision=decision,
                route=route_dict,
                routes=[route_dict],
            )

        if (
            route.requires_voiceprint
            and not voiceprint_verified
        ):
            return RouteResult(
                status="voiceprint_required",
                approved=False,
                dry_run=True,
                message="此 Skill 需要聲紋驗證。",
                decision=decision,
                route=route_dict,
                routes=[route_dict],
            )

        if (
            route.requires_confirmation
            and not confirmed
        ):
            return RouteResult(
                status="confirmation_required",
                approved=False,
                dry_run=True,
                message="此 Skill 需要使用者確認。",
                decision=decision,
                route=route_dict,
                routes=[route_dict],
            )

        return RouteResult(
            status="dry_run_ready",
            approved=True,
            dry_run=True,
            message=(
                "Skill 驗證通過；第一階段固定 "
                "DRY RUN。"
            ),
            decision=decision,
            route=route_dict,
            routes=[route_dict],
        )

    def route(
        self,
        decision: dict[str, Any],
        *,
        confirmed: bool = False,
        voiceprint_verified: bool = False,
        dry_run: bool = True,
    ) -> RouteResult:
        if not isinstance(decision, dict):
            return RouteResult(
                status="invalid_decision",
                approved=False,
                dry_run=True,
                message="Qwen 結果不是 JSON object。",
                decision={"raw": repr(decision)},
            )

        action = str(
            decision.get("action") or ""
        ).strip()

        if action == "no_skill":
            return RouteResult(
                status="no_skill",
                approved=False,
                dry_run=True,
                message="沒有可執行的控制 Skill。",
                decision=decision,
            )

        # 舊格式相容：單一 Skill 轉成陣列。
        if action == "execute_skill":
            raw_skills = [
                {
                    "skill": decision.get("skill"),
                    "arguments": decision.get(
                        "arguments",
                        {},
                    ),
                    "confidence": decision.get(
                        "confidence",
                        0.0,
                    ),
                }
            ]
        elif action == "execute_skills":
            raw_skills = decision.get("skills")
        else:
            return RouteResult(
                status="invalid_action",
                approved=False,
                dry_run=True,
                message=f"不支援的 action：{action!r}",
                decision=decision,
            )

        if not isinstance(raw_skills, list):
            return RouteResult(
                status="invalid_skills",
                approved=False,
                dry_run=True,
                message="skills 必須是 JSON array。",
                decision=decision,
            )

        if not raw_skills:
            return RouteResult(
                status="no_skill",
                approved=False,
                dry_run=True,
                message="skills 是空陣列。",
                decision=decision,
            )

        if len(raw_skills) > self.max_skills_per_request:
            return RouteResult(
                status="too_many_skills",
                approved=False,
                dry_run=True,
                message=(
                    f"單次最多允許 "
                    f"{self.max_skills_per_request} 個 Skill。"
                ),
                decision=decision,
            )

        item_results: list[RouteResult] = []
        routes: list[dict[str, Any]] = []

        for index, item in enumerate(raw_skills):
            if not isinstance(item, dict):
                item_result = RouteResult(
                    status="invalid_skill_item",
                    approved=False,
                    dry_run=True,
                    message=(
                        f"第 {index + 1} 個 Skill "
                        "不是 JSON object。"
                    ),
                    decision={"raw": repr(item)},
                )
            else:
                item_result = self._route_single(
                    {
                        "action": "execute_skill",
                        "skill": item.get("skill"),
                        "arguments": item.get(
                            "arguments",
                            {},
                        ),
                        "confidence": item.get(
                            "confidence",
                            decision.get(
                                "confidence",
                                0.0,
                            ),
                        ),
                    },
                    confirmed=confirmed,
                    voiceprint_verified=(
                        voiceprint_verified
                    ),
                )

            item_results.append(item_result)
            if item_result.route is not None:
                routes.append(item_result.route)

        all_approved = all(
            item.approved
            for item in item_results
        )

        if all_approved:
            status = "dry_run_ready"
            message = (
                f"{len(item_results)} 個 Skill "
                "全部驗證通過。"
            )
        else:
            status = "batch_rejected"
            message = (
                "至少一個 Skill 未通過驗證；"
                "未來實際執行時整批都不會送出。"
            )

        return RouteResult(
            status=status,
            approved=all_approved,
            dry_run=True,
            message=message,
            decision=decision,
            route=(
                routes[0]
                if len(routes) == 1
                else None
            ),
            routes=routes,
            item_results=[
                item.to_dict()
                for item in item_results
            ],
        )
