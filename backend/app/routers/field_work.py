"""外业临时接管专用端点：瓶签幂等提交、旧号追溯与提交资格查询。

通用资源路由负责列表、详情和状态动作；本路由承载跨模块权限判定的写操作，
业务判断仍在领域服务内完成，路由层只做参数接收与回执封装。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services.bottle_submission import BottleSubmissionService

router = APIRouter(prefix="/api/field-work", tags=["外业临时接管"])


class BottleSubmitPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


@router.post("/bottle-submissions", response_model=ActionResult)
def submit_bottle(payload: BottleSubmitPayload) -> ActionResult:
    """提交瓶签：同一瓶签号重复提交不会产生第二条记录或第二条接收记录。"""
    service = BottleSubmissionService()
    entry, error = service.create_entry(payload.values)
    if error:
        if isinstance(error, list):
            return ActionResult(ok=False, message=f"缺少必填字段：{'、'.join(error)}")
        # 待受理重投属于幂等合并：返回旧提交与提示，不算失败。
        if entry is not None:
            return ActionResult(ok=True, message=error, entry=entry)
        return ActionResult(ok=False, message=error)
    return ActionResult(ok=True, message="瓶签已提交，等待收样回包", entry=entry)


@router.get("/bottles/{bottle_no}/trace")
def trace_bottle(
    bottle_no: str,
    team: str | None = Query(default=None, description="当前操作测组，用于判定提交资格"),
):
    """交还以后凭旧瓶签号找到尚未受理的一次提交及当前提交资格。"""
    service = BottleSubmissionService()
    return service.trace(bottle_no, team)


@router.get("/eligibility")
def submission_eligibility(
    plot: str = Query(..., description="地块编号"),
    point: str = Query(..., description="点位编号"),
    team: str = Query(..., description="提交测组名称"),
):
    """查询某测组在指定（地块，点位）的当前瓶签提交资格。"""
    service = BottleSubmissionService()
    return service.eligibility(plot, point, team)
