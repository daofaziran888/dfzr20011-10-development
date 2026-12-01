"""采样用机凭据领域服务：核验监测仪借用申请的班次归属。

业务规则：
- 一部仪器同一时间仅允许一份「生效中」凭据；新班次交班签收时，旧凭据自动失效。
- 借用确认 / 交班签收按幂等键去重，同一签收重传多次只返回同一份生效凭据。
- 水质采样登记读数时凭生效凭据判定班次归属，未持有生效凭据的班次只能保留待核样本。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

ACTIVE_STATUS = "生效中"
PENDING_STATUS = "待确认"
REVOKED_STATUS = "已失效"


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class DeviceCredentialService(BaseModuleService):
    MODULE = "device_credential"
    ENTITY = "用机凭据"
    OPERATION_TERM = "确认借用"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "凭据编号", "设备编号", "借用人", "所属班次", "交接班次",
        "确认时间", "失效时间", "幂等键", "关联设备ID", "备注说明",
    ]
    REQUIRED_FIELDS = ["设备编号", "借用人", "所属班次"]
    STATUS_ORDER = ["待确认", "生效中", "已失效"]
    ACTION_RULES = {
        "确认借用": "生效中",
        "交班签收": "生效中",
        "归还失效": "已失效",
    }
    NEGATIVE_ACTIONS = ["归还失效"]

    # ── 登记与幂等 ──

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        rows = store.rows(self.MODULE)
        idem_key = str(values.get("幂等键") or "").strip()
        # 回执迟到 / 重传：同幂等键的申请只保留一份，直接回传已存在的凭据。
        if idem_key:
            existing = next((row for row in rows if str(row.get("幂等键") or "") == idem_key), None)
            if existing is not None:
                return existing, []
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        entry: dict[str, Any] = {"id": new_id}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        if not entry.get("凭据编号"):
            entry["凭据编号"] = f"CRED-{new_id:04d}"
        if not idem_key:
            entry["幂等键"] = f"cred-{new_id}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
        entry.setdefault("确认时间", "")
        entry.setdefault("失效时间", "")
        entry.setdefault("交接班次", "")
        entry.setdefault("关联设备ID", self._find_device_id(entry["设备编号"]))
        entry.setdefault("备注说明", "")
        entry["status"] = PENDING_STATUS
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == "归还失效":
            if entry["status"] == REVOKED_STATUS:
                return entry, f"{self.ENTITY}已失效，无需重复操作"
            entry["status"] = REVOKED_STATUS
            entry["pending"] = False
            entry["失效时间"] = now_text()
            return entry, f"{self.ENTITY}已失效"

        # 确认借用 / 交班签收：同一凭据重传只给一份生效凭据（动作幂等）。
        if entry["status"] == ACTIVE_STATUS:
            return entry, f"{self.ENTITY}已生效，重传不重复签发"
        if entry["status"] == REVOKED_STATUS:
            return None, f"{self.ENTITY}已失效，无法再次确认"

        device_no = entry["设备编号"]
        previous = self.active_credential(device_no)
        if previous is not None and previous["id"] != entry_id:
            # 一台仪器同一时间只有一个班次持有效限：旧班次凭据随交班自动失效。
            previous["status"] = REVOKED_STATUS
            previous["pending"] = False
            previous["失效时间"] = now_text()
            previous.setdefault("备注说明", "")
            previous["备注说明"] = (
                f"{previous.get('备注说明', '')}｜交接班给{entry.get('所属班次', '')}后自动失效"
            ).strip("｜")
        entry["status"] = ACTIVE_STATUS
        entry["pending"] = False
        entry["确认时间"] = now_text()
        if not entry.get("关联设备ID"):
            entry["关联设备ID"] = self._find_device_id(device_no)
        verb = "交班签收完成" if action == "交班签收" else "借用已确认"
        message = f"{self.ENTITY}{verb}，设备 {device_no} 当前生效班次为「{entry.get('所属班次', '')}」"
        if previous is not None and previous["id"] != entry_id:
            message += f"；原{previous.get('所属班次', '')}凭据已失效"
        return entry, message

    # ── 归属查询 ──

    def _find_device_id(self, device_no: str) -> int | str:
        device = next(
            (row for row in store.rows("device") if row.get("设备编号") == device_no),
            None,
        )
        return device["id"] if device else ""

    def active_credential(self, device_no: str) -> dict[str, Any] | None:
        """返回某台设备当前唯一生效凭据，无则 None。"""
        return next(
            (
                row for row in store.rows(self.MODULE)
                if row.get("设备编号") == device_no and row.get("status") == ACTIVE_STATUS
            ),
            None,
        )

    def active_credential_by_id(self, credential_id: int) -> dict[str, Any] | None:
        row = store.find(self.MODULE, credential_id)
        return row if row and row.get("status") == ACTIVE_STATUS else None

    def credential_history(self, device_no: str) -> list[dict[str, Any]]:
        """一台仪器的全部借用/交班凭据，按时间倒序回查。"""
        rows = [row for row in store.rows(self.MODULE) if row.get("设备编号") == device_no]
        return sorted(rows, key=lambda r: r.get("id", 0), reverse=True)

    def device_permissions(self) -> list[dict[str, Any]]:
        """设备页总览：每台仪器当前谁持有效限，以及待确认的借用申请。"""
        result: list[dict[str, Any]] = []
        for device in store.rows("device"):
            device_no = device.get("设备编号")
            active = self.active_credential(device_no)
            pending = [
                row for row in store.rows(self.MODULE)
                if row.get("设备编号") == device_no and row.get("status") == PENDING_STATUS
            ]
            result.append({
                "device_id": device["id"],
                "设备编号": device_no,
                "设备类型": device.get("设备类型", ""),
                "安装位置": device.get("安装位置", ""),
                "active": active,
                "pending_requests": pending,
                "history": self.credential_history(device_no),
            })
        return result
