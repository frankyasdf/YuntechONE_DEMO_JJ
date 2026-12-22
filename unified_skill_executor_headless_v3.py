#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""無舊 GUI 相依的統一 Skill 執行器 v3。

分流：
- can / navigation / vehicle / vehicle_can → CANSkillExecutor
- dashboard → CommandBackend
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from can_skill_executor_all_v2 import (
    CANSkillExecutor,
    ResolvedCommand,
)
from command_backend import CommandBackend


CAN_EXECUTION_KINDS = {
    "can",
    "navigation",
    "vehicle",
    "vehicle_can",
}


@dataclass
class PreparedAction:
    kind: str
    route: dict[str, Any]
    can_command: ResolvedCommand | None = None


class UnifiedSkillExecutor:
    def __init__(
        self,
        *,
        channel: str = "can0",
        interface: str = "socketcan",
        route_delay_seconds: float = 0.10,
        debug: bool = False,
        start_dashboard_gui: bool = False,
        allow_supported_router_override: bool = True,
        state_callback=None,
    ) -> None:
        del start_dashboard_gui

        self.route_delay_seconds = max(
            0.0,
            float(route_delay_seconds),
        )
        self.allow_supported_router_override = bool(
            allow_supported_router_override
        )

        self.can_executor = CANSkillExecutor(
            channel=channel,
            interface=interface,
            route_delay_seconds=route_delay_seconds,
            debug=debug,
            allow_supported_router_override=(
                allow_supported_router_override
            ),
        )
        self.command_backend = CommandBackend(
            state_callback=state_callback,
            debug=debug,
        )

        self._prepared: dict[
            int,
            list[PreparedAction],
        ] = {}

        print(
            "[UnifiedSkillExecutor] "
            "CAN → SocketCAN；"
            "dashboard → CommandBackend；"
            "不載入舊 GUI。",
            flush=True,
        )

    @staticmethod
    def _get_routes(
        result: Any,
    ) -> tuple[Any, list[dict[str, Any]]]:
        route_result = getattr(
            result,
            "route_result",
            None,
        )
        routes = (
            list(
                getattr(
                    route_result,
                    "routes",
                    None,
                )
                or []
            )
            if route_result is not None
            else []
        )
        return route_result, routes

    def prepare_result(
        self,
        result: Any,
    ) -> bool | None:
        if getattr(result, "error", None):
            return False

        route_result, routes = self._get_routes(
            result
        )
        if route_result is None or not routes:
            return None

        can_routes: list[dict[str, Any]] = []

        for route in routes:
            kind = str(
                route.get("execution_kind") or ""
            ).strip().lower()
            code = str(
                route.get("command_code") or ""
            ).strip()

            if kind in CAN_EXECUTION_KINDS:
                can_routes.append(route)
                continue

            if kind == "dashboard":
                if not self.command_backend.supports(code):
                    print(
                        "[執行預檢] CommandBackend 不支援 "
                        f"command_code={code or '(空白)'}",
                        flush=True,
                    )
                    return False
                continue

            print(
                "[執行預檢] 尚未支援 "
                f"execution_kind={kind or '(空白)'}",
                flush=True,
            )
            return False

        resolved_can: list[ResolvedCommand] = []
        if can_routes:
            resolved = self.can_executor.resolve_routes(
                can_routes
            )
            if not resolved:
                print(
                    "[執行預檢] CAN route 無法解析。",
                    flush=True,
                )
                return False
            resolved_can = list(resolved)

        can_by_route = {
            id(route): command
            for route, command in zip(
                can_routes,
                resolved_can,
            )
        }

        prepared: list[PreparedAction] = []
        for route in routes:
            kind = str(
                route.get("execution_kind") or ""
            ).strip().lower()

            if kind in CAN_EXECUTION_KINDS:
                command = can_by_route.get(id(route))
                if command is None:
                    return False
                prepared.append(
                    PreparedAction(
                        kind="can",
                        route=route,
                        can_command=command,
                    )
                )
            elif kind == "dashboard":
                prepared.append(
                    PreparedAction(
                        kind="dashboard",
                        route=route,
                    )
                )
            else:
                return False

        approved = bool(
            getattr(
                route_result,
                "approved",
                False,
            )
        )
        if (
            not approved
            and not self.allow_supported_router_override
        ):
            print(
                "[執行預檢] Router 未核准整批命令。",
                flush=True,
            )
            return False

        if not approved:
            print(
                "[執行相容層] Router 未核准，"
                "但所有 route 均有明確執行入口。",
                flush=True,
            )

        self._prepared[id(result)] = prepared
        return True

    def _execute_dashboard(
        self,
        action: PreparedAction,
        *,
        index: int,
        total: int,
    ) -> bool:
        route = action.route
        code = str(
            route.get("command_code") or ""
        ).strip()

        print(
            f"\n[本機功能執行 {index}/{total}]",
            flush=True,
        )
        print(f"command_code：{code}", flush=True)
        print(
            f"舊類別："
            f"{route.get('legacy_name') or '(空白)'}",
            flush=True,
        )
        print(
            "執行入口：CommandBackend.execute()",
            flush=True,
        )

        return self.command_backend.execute(code)

    def execute_result(
        self,
        result: Any,
    ) -> bool | None:
        prepared = self._prepared.pop(
            id(result),
            None,
        )

        if prepared is None:
            preflight = self.prepare_result(result)
            if preflight is None:
                return None
            if preflight is False:
                return False
            prepared = self._prepared.pop(
                id(result),
                None,
            )

        if not prepared:
            return None

        total = len(prepared)

        for index, action in enumerate(
            prepared,
            start=1,
        ):
            if action.kind == "dashboard":
                ok = self._execute_dashboard(
                    action,
                    index=index,
                    total=total,
                )
            else:
                assert action.can_command is not None
                ok = self.can_executor._send(
                    action.can_command,
                    index=index,
                    total=total,
                )

            if not ok:
                print(
                    "[執行器] 本條失敗，停止後續命令。",
                    flush=True,
                )
                return False

            if self.route_delay_seconds > 0:
                time.sleep(
                    self.route_delay_seconds
                )

        return True

    def close(self) -> None:
        self.can_executor.close()

    def send_can_command_code(
        self,
        command_code: str,
        *,
        source: str = "direct",
    ) -> bool:
        """讓 HMI 與語音共用同一個 CANSkillExecutor/SocketCAN bus。"""
        return self.can_executor.send_command_code(
            command_code,
            source=source,
        )
