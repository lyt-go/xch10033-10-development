"""瓶签提交领域服务。

外业采样瓶签的提交与收样回包：
- 提交权限按点位移交回执的「地块+点位」授权范围校验，同名点位跨地块无效；
- 瓶签号是业务幂等键，同一瓶签补传/重投只保留一条提交与一条接收记录；
- 实际采样人和采样时间在首次提交时固化，受理回包只补受理时间，不改动采样归属。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.point_handover import PointHandoverService
from app.store import store


class BottleSubmissionService(BaseModuleService):
    MODULE = "bottle_submission"
    ENTITY = "瓶签提交"
    OPERATION_TERM = "提交瓶签"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "瓶签号", "关联地块", "采样点位", "提交测组", "实际采样人",
        "采样时间", "关联回执", "提交来源", "受理时间", "备注说明",
    ]
    REQUIRED_FIELDS = ["瓶签号", "关联地块", "采样点位", "提交测组", "实际采样人", "采样时间"]
    STATUS_ORDER = ["待受理", "已受理"]
    ACTION_RULES = {"受理回包": "已受理"}
    NEGATIVE_ACTIONS = []

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str] | str]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing

        bottle_no = str(values["瓶签号"]).strip()
        plot = str(values["关联地块"]).strip()
        point = str(values["采样点位"]).strip()
        team = str(values["提交测组"]).strip()
        rows = store.rows(self.MODULE)

        # 幂等：同一瓶签号只允许一条提交记录。
        existing = next(
            (row for row in rows if str(row.get("瓶签号", "")).strip() == bottle_no),
            None,
        )
        if existing is not None:
            if existing.get("status") == "已受理":
                return None, (
                    f"瓶签 {bottle_no} 已受理留档（受理时间 {existing.get('受理时间') or '—'}），"
                    "同一瓶签不能产生第二条接收记录"
                )
            # 待受理的重投：原样返回旧提交，不新建、不覆盖采样人和时间。
            return existing, (
                f"瓶签 {bottle_no} 已存在一条待受理提交，重投已按原请求合并，未产生第二条记录"
            )

        # 权限：按「地块+点位」双键匹配生效中的移交回执。
        handover = PointHandoverService()
        receipt = handover.active_receipt(plot, point)
        source = "常规录入"
        receipt_no = ""
        # 该测组是否正以借调身份持有任何生效授权：借调期间其权限被严格限定在
        # 批准的（地块，点位），换到相邻地块的同名点位也不能提交。
        borrower_receipts = [
            row for row in store.rows(handover.MODULE)
            if row.get("status") == "生效中"
            and str(row.get("借调测组", "")).strip() == team
        ]
        if receipt is not None:
            borrowed_team = str(receipt.get("借调测组", "")).strip()
            original_team = str(receipt.get("原测组", "")).strip()
            if team == borrowed_team:
                source = "借调期提交"
                receipt_no = str(receipt.get("回执编号", "")).strip()
            elif team == original_team:
                return None, (
                    f"点位 {point} 正由{borrowed_team}临时接管（回执 {receipt.get('回执编号')}），"
                    "原测组需在点位交还后再提交瓶签"
                )
            else:
                return None, (
                    f"测组 {team} 未获得地块 {plot} 点位 {point} 的临时授权，不能提交瓶签"
                )
        elif borrower_receipts:
            scopes = "、".join(
                f"{row.get('关联地块')}/{row.get('点位编号')}" for row in borrower_receipts
            )
            return None, (
                f"测组 {team} 的临时授权仅覆盖 {scopes}，"
                f"地块 {plot} 点位 {point} 不在批准范围内，不能以同名点位绕过授权提交瓶签"
            )
        else:
            # 无生效授权：若该点位存在已交还回执且提交方为原测组，标记为交还后录入，
            # 便于样品流转区分借调期已提交样品与交还后才发起的录入。
            returned = next(
                (row for row in store.rows(handover.MODULE)
                 if row.get("status") == "已交还"
                 and str(row.get("关联地块", "")).strip() == plot
                 and str(row.get("点位编号", "")).strip() == point
                 and str(row.get("原测组", "")).strip() == team),
                None,
            )
            if returned is not None:
                source = "交还后录入"
                receipt_no = str(returned.get("回执编号", "")).strip()

        entry: dict[str, Any] = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1
        }
        stored = {field: values.get(field) for field in self.LIST_FIELDS}
        stored["关联回执"] = receipt_no
        stored["提交来源"] = source
        stored["受理时间"] = ""
        entry.update(stored)
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    def _run_action(
        self, entry_id: int, action: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if action == "受理回包":
            if entry.get("status") != "待受理":
                return None, (
                    f"瓶签 {entry.get('瓶签号')} 已于 {entry.get('受理时间') or '此前'} 受理，"
                    "同一瓶签不能重复接收"
                )
            entry["status"] = target
            entry["pending"] = False
            # 只补受理时间；实际采样人和采样时间保持首次提交的值不变。
            entry["受理时间"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        return entry, f"{self.ENTITY}已{action}"

    # ---------- 查询辅助 ----------

    def find_by_bottle_no(self, bottle_no: str) -> dict[str, Any] | None:
        bottle_no = str(bottle_no or "").strip()
        return next(
            (row for row in store.rows(self.MODULE)
             if str(row.get("瓶签号", "")).strip() == bottle_no),
            None,
        )

    def eligibility(self, plot: str, point: str, team: str) -> dict[str, Any]:
        """当前提交资格：供旧号追溯和前端权限提示使用。"""
        handover = PointHandoverService()
        receipt = handover.active_receipt(plot, point)
        if receipt is None:
            borrower_receipts = self._borrower_scope(team)
            if borrower_receipts:
                scopes = "、".join(
                    f"{row.get('关联地块')}/{row.get('点位编号')}"
                    for row in borrower_receipts
                )
                return {
                    "can_submit": False,
                    "提交来源": "",
                    "关联回执": str(borrower_receipts[0].get("回执编号", "")),
                    "message": f"临时授权仅覆盖 {scopes}，该点位不在批准范围内",
                }
            returned = next(
                (row for row in store.rows(handover.MODULE)
                 if row.get("status") == "已交还"
                 and str(row.get("关联地块", "")).strip() == str(plot or "").strip()
                 and str(row.get("点位编号", "")).strip() == str(point or "").strip()
                 and str(row.get("原测组", "")).strip() == str(team or "").strip()),
                None,
            )
            if returned is not None:
                return {
                    "can_submit": True,
                    "提交来源": "交还后录入",
                    "关联回执": returned.get("回执编号", ""),
                    "message": "点位已交还，原测组可用原号继续补交",
                }
            return {
                "can_submit": True,
                "提交来源": "常规录入",
                "关联回执": "",
                "message": "点位无临时授权，按常规流程提交",
            }
        borrowed = str(receipt.get("借调测组", "")).strip()
        original = str(receipt.get("原测组", "")).strip()
        if str(team).strip() == borrowed:
            return {
                "can_submit": True,
                "提交来源": "借调期提交",
                "关联回执": receipt.get("回执编号", ""),
                "message": f"借调授权生效中（回执 {receipt.get('回执编号')}）",
            }
        if str(team).strip() == original:
            return {
                "can_submit": False,
                "提交来源": "",
                "关联回执": receipt.get("回执编号", ""),
                "message": f"点位正由{borrowed}接管，交还后原测组方可提交",
            }
        return {
            "can_submit": False,
            "提交来源": "",
            "关联回执": receipt.get("回执编号", ""),
            "message": f"测组 {team} 不在回执 {receipt.get('回执编号')} 的授权范围内",
        }

    def _borrower_scope(self, team: str) -> list[dict[str, Any]]:
        """该测组当前持有的全部生效借调授权。"""
        from app.services.point_handover import PointHandoverService
        return [
            row for row in store.rows(PointHandoverService().MODULE)
            if row.get("status") == "生效中"
            and str(row.get("借调测组", "")).strip() == str(team).strip()
        ]

    def trace(self, bottle_no: str, team: str | None = None) -> dict[str, Any]:
        """凭旧瓶签号找到尚未受理的一次提交，并返回当前提交资格。"""
        submission = self.find_by_bottle_no(bottle_no)
        result: dict[str, Any] = {
            "瓶签号": bottle_no,
            "found": submission is not None,
            "submission": submission,
        }
        if submission is not None:
            result["eligibility"] = self.eligibility(
                submission.get("关联地块", ""),
                submission.get("采样点位", ""),
                team or submission.get("提交测组", ""),
            )
        return result
