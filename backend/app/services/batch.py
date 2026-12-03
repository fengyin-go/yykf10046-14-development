"""批量处理领域服务：训练批次发布后成员清单不再改写，可从批次给对应模型登记补训。

登记补训时逐条核对成员标签的核销状态：被作废的成员按训练可用样本对照改取
本案留用标签，把实际案例留在模型版本的补训待办里；成员均有效则回复无待办。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.retrain import parse_members
from app.store import store


class BatchService(BaseModuleService):
    MODULE = "batch"
    ENTITY = "批量处理"
    OPERATION_TERM = "确认批次"
    ACTION_HOLD = None
    LIST_FIELDS = ["任务名称", "案例数量", "开始时间", "成员清单", "对应模型", "完成状态", "登记编号", "负责人", "附注"]
    REQUIRED_FIELDS = ["任务名称", "案例数量", "开始时间"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已发布", "已撤回"]
    ACTION_RULES = {
        "确认批次": "已确认",
        "提交确认": "待确认",
        "发布批次": "已发布",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _register_supplement(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """按成员清单给对应模型登记补训，留下核销后的实际案例。"""
        if entry.get("status") != "已发布":
            return None, "仅已发布的训练批次可登记补训"
        model_no = str(entry.get("对应模型", "")).strip()
        model = next(
            (row for row in store.rows("model") if str(row.get("版本号", "")) == model_no),
            None,
        )
        if model is None:
            return None, f"未找到对应模型版本 {model_no}"
        annotations = store.rows("annotation")
        actual: list[str] = []
        for case_no, label in parse_members(str(entry.get("成员清单", ""))):
            same = [
                row for row in annotations
                if str(row.get("案例编号", "")) == case_no
                and str(row.get("标注类别", "")) == label
                and row.get("status") != "已撤回"
            ]
            if not same or any(row.get("核销状态") != "作废" for row in same):
                continue
            kept = [
                row for row in annotations
                if str(row.get("案例编号", "")) == case_no
                and row.get("核销状态") == "留用"
                and row.get("status") != "已撤回"
            ]
            actual.append(f"{case_no}：{kept[0].get('标注类别', '') if kept else '待补标'}")
        if not actual:
            return entry, "成员标签均有效，对应模型无待办补训"
        model["补训状态"] = "待补训"
        model["补训案例"] = "；".join(actual)
        model["pending"] = True
        entry["完成状态"] = "已登记补训"
        return entry, f"已为模型 {model_no} 登记补训，实际案例：{'；'.join(actual)}"

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "登记补训":
            return self._register_supplement(entry)
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if action == "发布批次" and entry.get("status") != "已确认":
            return None, "仅已确认的批次可发布"
        entry["status"] = target
        entry["pending"] = target not in ("已确认", "已发布", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"
