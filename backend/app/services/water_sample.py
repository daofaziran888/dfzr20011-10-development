"""水质采样领域服务：关联巡护路线，凭采样用机凭据接收手机送来的设备读数。

归属规则：
- 登记设备读数必须携带用机凭据；仅该设备当前「生效中」凭据所属班次可提交正式样本。
- 其他班次的读数保留为「待核」样本，待归属确认（其凭据生效）后才能转入正式记录。
- 正式样本在核准时快照借用人、班次与设备编号，事后换班不影响回查。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.device_credential import ACTIVE_STATUS, DeviceCredentialService, now_text
from app.store import store

PENDING_REVIEW_STATUS = "待核"
APPROVED_STATUS = "已确认"


class WaterSampleService(BaseModuleService):
    MODULE = "water_sample"
    ENTITY = "采样记录"
    OPERATION_TERM = "登记采样"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "采样点", "pH值", "溶解氧", "浊度值", "登记编号", "负责人", "生效版本", "备注说明",
        "设备编号", "借用人", "所属班次", "凭据编号",
    ]
    REQUIRED_FIELDS = ["采样点", "pH值", "溶解氧"]
    STATUS_ORDER = ["草稿", "待确认", "待核", "已确认", "已撤回"]
    ACTION_RULES = {
        "登记采样": "已确认",
        "提交确认": "待确认",
        "确认归属": "已确认",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def create_with_route(self, values: dict[str, Any], route_id: int | None = None) -> tuple[dict[str, Any] | None, list[str]]:
        """创建采样记录并可选关联巡护路线。"""
        with store.edit(self.MODULE):
            entry, missing = self._create_entry(values)
            if entry and route_id:
                store.link_sample_to_route(entry["id"], route_id)
        return entry, missing

    def get_sample_photos(self, sample_id: int) -> list[dict[str, Any]]:
        """获取绑定到此采样记录的现场影像。"""
        return store.get_sample_photos(sample_id)

    # ── 设备读数登记（手机端 → 水质采样） ──

    def register_device_reading(
        self, values: dict[str, Any], credential_id: int
    ) -> tuple[dict[str, Any] | None, str]:
        """凭采样用机凭据接收一条设备读数，按凭据效力决定正式/待核。"""
        with store.edit(self.MODULE):
            credential_svc = DeviceCredentialService()
            credential = store.find(credential_svc.MODULE, credential_id)
            if credential is None:
                return None, f"用机凭据 {credential_id} 不存在，无法接收设备读数"
            device_no = str(values.get("设备编号") or credential.get("设备编号") or "").strip()
            if device_no and credential.get("设备编号") != device_no:
                return None, "读数设备编号与用机凭据绑定设备不一致，已拒绝登记"

            active = credential_svc.active_credential(credential["设备编号"])
            is_active = active is not None and active["id"] == credential_id

            rows = store.rows(self.MODULE)
            new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
            entry: dict[str, Any] = {"id": new_id}
            entry.update({field: values.get(field) for field in self.LIST_FIELDS})
            entry["登记编号"] = values.get("登记编号") or f"WATE-{new_id:04d}"
            entry.setdefault("生效版本", "v1.0")
            entry.setdefault("备注说明", "")
            # 快照：正式记录持续指向当时的借用人、班次与设备编号，换班后仍可回查。
            entry["设备编号"] = credential["设备编号"]
            entry["借用人"] = credential["借用人"]
            entry["所属班次"] = credential["所属班次"]
            entry["凭据编号"] = credential["凭据编号"]
            entry.setdefault("采样点", values.get("采样点") or f"{credential['设备编号']}现场采样点")
            entry.setdefault("负责人", credential["借用人"])
            entry["abnormal"] = False

            if is_active:
                entry["status"] = APPROVED_STATUS
                entry["pending"] = False
                entry["备注说明"] = (
                    f"{entry['备注说明']}｜凭生效凭据{credential['凭据编号']}登记为正式样本"
                ).strip("｜")
                rows.append(entry)
                return entry, (
                    f"设备读数已接收：{credential['所属班次']}持生效凭据，"
                    f"样本 {entry['登记编号']} 为正式记录"
                )

            # 一台仪器同一时间仅一个班次能提交正式样本，其他班次保留待核。
            entry["status"] = PENDING_REVIEW_STATUS
            entry["pending"] = True
            holder = active["所属班次"] if active else "无"
            entry["备注说明"] = (
                f"{entry['备注说明']}｜凭据{credential['凭据编号']}当前未生效（持有效限班次：{holder}），样本待核"
            ).strip("｜")
            rows.append(entry)
            return entry, (
                f"设备读数已暂存：{credential['所属班次']}未持该设备生效凭据，"
                f"样本 {entry['登记编号']} 保留为待核，确认归属后方可正式记录"
            )

    # ── 待核样本确认归属 ──

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "确认归属":
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            if entry.get("status") != PENDING_REVIEW_STATUS:
                return None, f"仅待核样本可确认归属，当前状态为{entry.get('status')}"
            credential_svc = DeviceCredentialService()
            active = credential_svc.active_credential(entry.get("设备编号", ""))
            if active is None:
                return None, f"设备 {entry.get('设备编号', '')} 当前无生效用机凭据，归属仍待核"
            if active.get("所属班次") != entry.get("所属班次"):
                return None, (
                    f"生效凭据归属{active.get('所属班次')}，与样本班次{entry.get('所属班次')}不一致，"
                    "暂不能确认归属"
                )
            entry["status"] = APPROVED_STATUS
            entry["pending"] = False
            entry["确认时间"] = now_text()
            entry["凭据编号"] = active.get("凭据编号", entry.get("凭据编号", ""))
            # 以生效凭据回填快照，保证正式记录指向获准时的借用人与设备编号。
            entry["借用人"] = active.get("借用人", entry.get("借用人", ""))
            entry["备注说明"] = (
                f"{entry.get('备注说明', '')}｜归属已由{active.get('所属班次')}生效凭据确认，转为正式记录"
            ).strip("｜")
            return entry, f"{self.ENTITY}归属已确认，{entry['登记编号']} 转为正式记录"
        return super()._run_action(entry_id, action)
