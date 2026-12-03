"""重训触发领域服务：领取样本、暂停恢复，确认时按训练可用样本对照逐条核对实际成员。

每轮训练对同一案例只交付一个有效标签；并发的多套取样（含其他已确认重训）
对同一案例只向模型交付一次。已领到但被核销作废的标签，按对照改取本案留用标签。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def parse_members(text: str) -> list[tuple[str, str]]:
    """把「案例：标签；…」解析成 (案例编号, 标签) 列表。"""
    members = []
    for part in str(text or "").split("；"):
        part = part.strip()
        if "：" in part:
            case_no, label = part.split("：", 1)
            members.append((case_no.strip(), label.strip()))
    return members


class RetrainService(BaseModuleService):
    MODULE = "retrain"
    ENTITY = "重训触发"
    OPERATION_TERM = "确认重训"
    ACTION_HOLD = None
    LIST_FIELDS = ["触发原因", "触发时间", "新增样本数", "已领样本", "实际成员", "执行状态", "登记编号", "负责人", "附注"]
    REQUIRED_FIELDS = ["触发原因", "触发时间"]
    STATUS_ORDER = ["草稿", "待确认", "已暂停", "已确认", "已撤回"]
    ACTION_RULES = {
        "领取样本": "待确认",
        "暂停重训": "已暂停",
        "恢复重训": "待确认",
        "确认重训": "已确认",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    @staticmethod
    def _live_annotations(case_no: str) -> list[dict[str, Any]]:
        return [
            row for row in store.rows("annotation")
            if str(row.get("案例编号", "")) == case_no and row.get("status") != "已撤回"
        ]

    def _claim_samples(self, entry: dict[str, Any]) -> str:
        """领取当前训练可用样本：已确认且未作废，按案例+标签去重。"""
        claims: list[str] = []
        seen: set[tuple[str, str]] = set()
        for row in store.rows("annotation"):
            if row.get("status") != "已确认" or row.get("核销状态") == "作废":
                continue
            key = (str(row.get("案例编号", "")), str(row.get("标注类别", "")))
            if key in seen:
                continue
            seen.add(key)
            claims.append(f"{key[0]}：{key[1]}")
        entry["已领样本"] = "；".join(claims)
        entry["执行状态"] = "已领样本"
        return f"已领取{len(claims)}条候选样本"

    def _confirm_members(self, entry: dict[str, Any]) -> str:
        """按训练可用样本对照逐条确认实际成员，同一案例一轮只交付一个有效标签。"""
        annotations = store.rows("annotation")
        delivered: set[str] = set()
        for other in store.rows(self.MODULE):
            if other is entry or other.get("status") != "已确认":
                continue
            for case_no, _label in parse_members(str(other.get("实际成员", ""))):
                delivered.add(case_no)
        members: list[str] = []
        seen_cases = set(delivered)
        skipped = 0
        for case_no, label in parse_members(str(entry.get("已领样本", ""))):
            if case_no in seen_cases:
                skipped += 1
                continue
            valid = [
                row for row in self._live_annotations(case_no)
                if str(row.get("标注类别", "")) == label and row.get("核销状态") != "作废"
            ]
            if valid:
                members.append(f"{case_no}：{label}")
                seen_cases.add(case_no)
                continue
            kept = [
                row for row in annotations
                if str(row.get("案例编号", "")) == case_no
                and row.get("核销状态") == "留用"
                and row.get("status") != "已撤回"
            ]
            if kept:
                members.append(f"{case_no}：{kept[0].get('标注类别', '')}")
                seen_cases.add(case_no)
            else:
                skipped += 1
        entry["实际成员"] = "；".join(members)
        entry["新增样本数"] = str(len(members))
        entry["执行状态"] = "已交付"
        message = f"逐条核对完成，实际交付{len(members)}个案例，每案一个有效标签"
        if skipped:
            message += f"，{skipped}条重复或无效领取未交付"
        return message

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        status = entry.get("status")
        message = f"{self.ENTITY}已{action}"
        if action == "领取样本":
            if status != "草稿":
                return None, "仅草稿状态可领取样本"
            message = self._claim_samples(entry)
        elif action == "暂停重训":
            if status != "待确认":
                return None, "仅待确认的重训可暂停"
            entry["执行状态"] = "已暂停待核销"
        elif action == "恢复重训":
            if status != "已暂停":
                return None, "仅已暂停的重训可恢复"
            entry["执行状态"] = "已领样本"
        elif action == "确认重训":
            if status == "已暂停":
                return None, "重训已暂停，待核销完成后先恢复再确认"
            if status != "待确认":
                return None, "仅待确认的重训可确认交付"
            message = self._confirm_members(entry)
        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, message
