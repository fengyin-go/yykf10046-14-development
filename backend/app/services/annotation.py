"""标注样本领域服务：冲突标注由训练可用样本对照逐条核销，原标签与提交人保留可查。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class AnnotationService(BaseModuleService):
    MODULE = "annotation"
    ENTITY = "标注样本"
    OPERATION_TERM = "确认标注"
    ACTION_HOLD = None
    LIST_FIELDS = ["案例编号", "标注类别", "标注人员", "标注日期", "核销状态", "登记编号", "负责人", "附注"]
    REQUIRED_FIELDS = ["案例编号", "标注类别", "标注人员"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认标注": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is not None and not str(entry.get("核销状态") or "").strip():
            # 新标注默认是训练候选，等对照核销后再标明留用或作废
            entry["核销状态"] = "候选"
        return entry, missing
