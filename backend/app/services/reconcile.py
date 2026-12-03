"""训练可用样本对照领域服务：按案例批量核销冲突标注。

审核员登记选定类别后执行核销冲突，同案整组标注逐条标明留用或作废；
核销只影响该案例的候选标注，不改写已发布训练批次与模型版本的输入记录，
原标签与提交人保留在标注样本中可追查。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ReconcileService(BaseModuleService):
    MODULE = "reconcile"
    ENTITY = "训练可用样本对照"
    OPERATION_TERM = "核销冲突"
    ACTION_HOLD = None
    LIST_FIELDS = ["案例编号", "选定类别", "核销人", "冲突明细", "核销结论", "核销时间", "登记编号", "负责人", "附注"]
    REQUIRED_FIELDS = ["案例编号", "选定类别", "核销人"]
    STATUS_ORDER = ["待核销", "已核销"]
    ACTION_RULES = {"核销冲突": "已核销"}
    NEGATIVE_ACTIONS: list[str] = []

    @staticmethod
    def _conflict_group(case_no: str) -> list[dict[str, Any]]:
        """同案未撤回的整组冲突标注。"""
        return [
            row for row in store.rows("annotation")
            if str(row.get("案例编号", "")) == case_no and row.get("status") != "已撤回"
        ]

    def _conflict_detail(self, case_no: str) -> str:
        """原标签及提交人快照，核销后仍可追查。"""
        return "/".join(
            f"{row.get('标注类别', '')}（{row.get('标注人员', '')}）"
            for row in self._conflict_group(case_no)
        )

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is not None and not str(entry.get("冲突明细") or "").strip():
            entry["冲突明细"] = self._conflict_detail(str(entry.get("案例编号", "")))
        return entry, missing

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if entry.get("status") != "待核销":
            return None, "该对照已核销，整组结论不可重复执行"
        case_no = str(entry.get("案例编号", "")).strip()
        chosen = str(entry.get("选定类别") or "").strip()
        if not chosen:
            return None, "请先登记选定类别再核销冲突"
        group = self._conflict_group(case_no)
        if len(group) < 2:
            return None, f"案例 {case_no} 未找到冲突标注组，无法核销"
        categories = {str(row.get("标注类别", "")) for row in group}
        if chosen not in categories:
            return None, f"选定类别「{chosen}」不在案例 {case_no} 的冲突标注中"
        kept = voided = 0
        for row in group:
            if str(row.get("标注类别", "")) == chosen:
                row["核销状态"] = "留用"
                kept += 1
            else:
                row["核销状态"] = "作废"
                voided += 1
        entry["冲突明细"] = self._conflict_detail(case_no)
        entry["核销结论"] = f"留用{kept}条（{chosen}）；作废{voided}条"
        entry["核销时间"] = date.today().isoformat()
        entry["status"] = target
        entry["pending"] = False
        entry["abnormal"] = False
        return entry, f"案例 {case_no} 冲突已核销：留用{kept}条，作废{voided}条"
