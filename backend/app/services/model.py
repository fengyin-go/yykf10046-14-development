"""模型版本领域服务：上线发布前核验补训待办，原训练输入保留供归因追查。

用过被否决标签的模型保留原训练输入，可被登记补训；待补训的版本拒绝
选作当前版本上线，补训完成后可再办理；未受影响的模型照常发布。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class ModelService(BaseModuleService):
    MODULE = "model"
    ENTITY = "模型版本"
    OPERATION_TERM = "确认模型"
    ACTION_HOLD = None
    LIST_FIELDS = ["版本号", "训练日期", "训练样本数", "准确率", "训练输入", "补训状态", "补训案例", "登记编号", "负责人", "附注"]
    REQUIRED_FIELDS = ["版本号", "训练日期", "训练样本数"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已上线", "已撤回"]
    ACTION_RULES = {
        "确认模型": "已确认",
        "提交确认": "待确认",
        "上线发布": "已上线",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "完成补训":
            if entry.get("补训状态") != "待补训":
                return None, "当前版本无待补训事项"
            entry["补训状态"] = "已补训"
            entry["pending"] = False
            return entry, "补训完成，可办理上线发布"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if action == "上线发布":
            if entry.get("status") != "已确认":
                return None, "仅已确认的模型版本可上线发布"
            if entry.get("补训状态") == "待补训":
                return None, "存在待补训案例，拒绝选作当前版本上线"
        entry["status"] = target
        entry["pending"] = target not in ("已确认", "已上线", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"
