"""点位移交回执领域服务。

外业班次临时接管的权限入口：借调测组凭批准的地块和点位获得当班采样权限，
授权范围按「关联地块 + 点位编号」双键锁定，相邻地块的同名点位不在授权内。
状态流转：待生效 → 生效中 → 已交还（可作废）。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class PointHandoverService(BaseModuleService):
    MODULE = "point_handover"
    ENTITY = "点位移交回执"
    OPERATION_TERM = "授权接管"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "回执编号", "关联地块", "点位编号", "原测组", "借调测组",
        "授权班次", "授权开始", "授权结束", "巡查表编号", "备注说明",
    ]
    REQUIRED_FIELDS = [
        "回执编号", "关联地块", "点位编号", "原测组", "借调测组", "授权班次",
    ]
    STATUS_ORDER = ["待生效", "生效中", "已交还", "已作废"]
    ACTION_RULES = {
        "授权接管": "生效中",
        "交还点位": "已交还",
        "作废回执": "已作废",
    }
    NEGATIVE_ACTIONS = ["作废回执"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str] | str]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        plot = str(values["关联地块"]).strip()
        point = str(values["点位编号"]).strip()
        rows = store.rows(self.MODULE)

        # 回执编号唯一，作为样品流转页关联校验的凭据。
        receipt_no = str(values["回执编号"]).strip()
        if any(str(row.get("回执编号", "")).strip() == receipt_no for row in rows):
            return None, f"回执编号 {receipt_no} 已存在，不能重复登记"

        # 点位必须真实存在于采样布点，且以「地块+点位」双键核对，
        # 防止借相邻地块的同名点位绕过授权。
        point_row = next(
            (
                row for row in store.rows("sample_point")
                if str(row.get("点位编号", "")).strip() == point
                and str(row.get("关联地块", "")).strip() == plot
            ),
            None,
        )
        if point_row is None:
            return None, f"地块 {plot} 下不存在点位 {point}，不能签发移交回执"

        # 同一（地块，点位）同时只允许一份未结束的授权，避免两个测组权限重叠。
        if any(
            str(row.get("关联地块", "")).strip() == plot
            and str(row.get("点位编号", "")).strip() == point
            and row.get("status") in ("待生效", "生效中")
            for row in rows
        ):
            return None, f"点位 {point} 已有进行中的移交回执，不能重复授权"

        entry: dict[str, Any] = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1
        }
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    def _run_action(
        self, entry_id: int, action: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        values = values or {}
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        current = entry.get("status")
        if action == "授权接管":
            if current != "待生效":
                return None, f"回执当前为{current}，只有待生效回执可以授权接管"
        elif action == "交还点位":
            if current != "生效中":
                return None, f"回执当前为{current}，只有生效中的回执可以交还点位"
            # 原组在交还窗口领回巡查表，支持动作载荷当场登记巡查表编号。
            if not str(entry.get("巡查表编号") or "").strip():
                patrol = str(values.get("巡查表编号") or "").strip()
                if patrol:
                    entry["巡查表编号"] = patrol
            if not str(entry.get("巡查表编号") or "").strip():
                return None, "缺少巡查表编号，原测组未在交还窗口领取巡查表，不能交还"
        elif action == "作废回执":
            if current in ("已交还", "已作废"):
                return None, f"回执当前为{current}，不能作废"

        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"

    # ---------- 跨模块权限查询 ----------

    def active_receipt(self, plot: str, point: str, team: str | None = None) -> dict[str, Any] | None:
        """返回（地块，点位）当前生效中的回执；可进一步限定借调测组。"""
        plot = str(plot or "").strip()
        point = str(point or "").strip()
        for row in store.rows(self.MODULE):
            if row.get("status") != "生效中":
                continue
            if str(row.get("关联地块", "")).strip() != plot:
                continue
            if str(row.get("点位编号", "")).strip() != point:
                continue
            if team is not None and str(row.get("借调测组", "")).strip() != str(team).strip():
                continue
            return row
        return None

    def get_by_receipt_no(self, receipt_no: str) -> dict[str, Any] | None:
        receipt_no = str(receipt_no or "").strip()
        return next(
            (row for row in store.rows(self.MODULE)
             if str(row.get("回执编号", "")).strip() == receipt_no),
            None,
        )
