"""样品流转领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

新增点位移交回执联动：
- 登记流转档案时可携带「移交回执编号、原瓶签号」，服务端校验回执覆盖的
  （地块，点位）与采样点位一致，并核对瓶签提交记录；
- 借调期已提交的样品与交还后才发起的录入通过「录入来源」区分；
- 原测组可凭回执接续在途样品，已经接收留档的瓶签不允许重复登记接收。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.bottle_submission import BottleSubmissionService
from app.services.point_handover import PointHandoverService
from app.store import store


class SampleDispatchService(BaseModuleService):
    MODULE = "sample_dispatch"
    ENTITY = "流转档案"
    OPERATION_TERM = "采集登记"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "采样点位", "样品编号", "样品类型", "采样日期", "送样日期", "接收实验室",
        "流转状态", "移交回执编号", "原瓶签号", "录入来源", "备注说明",
    ]
    REQUIRED_FIELDS = ["采样点位", "样品编号", "样品类型"]
    STATUS_ORDER = ["已采集", "运输中", "已接收", "异常退回"]
    ACTION_RULES = {"采集登记": "运输中", "送检运输": "已接收", "接收确认": "异常退回", "退回处理": "已采集"}
    NEGATIVE_ACTIONS = []

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str] | str]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing

        rows = store.rows(self.MODULE)
        point = str(values["采样点位"]).strip()
        sample_no = str(values["样品编号"]).strip()
        receipt_no = str(values.get("移交回执编号") or "").strip()
        bottle_no = str(values.get("原瓶签号") or "").strip()

        if any(str(row.get("样品编号", "")).strip() == sample_no for row in rows):
            return None, f"样品编号 {sample_no} 已登记，不能重复建档"

        # 解析点位所属地块，供「地块+点位」双键校验。
        point_row = next(
            (row for row in store.rows("sample_point")
             if str(row.get("点位编号", "")).strip() == point),
            None,
        )
        plot = str(point_row.get("关联地块", "")).strip() if point_row else ""

        entry_source = "常规录入"
        actual_sampler = ""
        bottle_service = BottleSubmissionService()

        if bottle_no:
            bottle = bottle_service.find_by_bottle_no(bottle_no)
            if bottle is None:
                return None, f"原瓶签号 {bottle_no} 查不到瓶签提交记录，不能关联流转档案"
            if str(bottle.get("采样点位", "")).strip() != point:
                return None, (
                    f"瓶签 {bottle_no} 属于点位 {bottle.get('采样点位')}，"
                    f"与当前采样点位 {point} 不一致"
                )
            # 已经接收的另一瓶仍由原采样人留档，且不能再产生第二条接收记录。
            if bottle.get("status") == "已受理":
                already = next(
                    (row for row in rows
                     if str(row.get("原瓶签号", "")).strip() == bottle_no),
                    None,
                )
                if already is not None:
                    return None, (
                        f"瓶签 {bottle_no} 已由{already.get('录入来源')}接收留档（样品 {already.get('样品编号')}），"
                        "不能重复登记接收"
                    )
            actual_sampler = str(bottle.get("实际采样人", "")).strip()
            entry_source = str(bottle.get("提交来源", "常规录入")) or "常规录入"
            # 瓶签自带回执时，与表单回执做一致性核对。
            bottle_receipt = str(bottle.get("关联回执", "")).strip()
            if receipt_no and bottle_receipt and receipt_no != bottle_receipt:
                return None, (
                    f"瓶签 {bottle_no} 关联回执 {bottle_receipt}，"
                    f"与填写的回执 {receipt_no} 不一致"
                )
            if not receipt_no:
                receipt_no = bottle_receipt

        if receipt_no:
            handover = PointHandoverService()
            receipt = handover.get_by_receipt_no(receipt_no)
            if receipt is None:
                return None, f"移交回执 {receipt_no} 不存在"
            if str(receipt.get("点位编号", "")).strip() != point:
                return None, (
                    f"回执 {receipt_no} 授权点位为 {receipt.get('点位编号')}，"
                    f"不覆盖当前点位 {point}"
                )
            if plot and str(receipt.get("关联地块", "")).strip() != plot:
                return None, (
                    f"回执 {receipt_no} 仅覆盖地块 {receipt.get('关联地块')}，"
                    f"相邻地块同名点位不能借用该授权"
                )
            if receipt.get("status") not in ("生效中", "已交还"):
                return None, f"回执 {receipt_no} 当前状态为{receipt.get('status')}，不能用于流转登记"

        entry: dict[str, Any] = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field, "") for field in self.LIST_FIELDS})
        entry["移交回执编号"] = receipt_no
        entry["原瓶签号"] = bottle_no
        entry["录入来源"] = entry_source
        entry["实际采样人"] = actual_sampler
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []
