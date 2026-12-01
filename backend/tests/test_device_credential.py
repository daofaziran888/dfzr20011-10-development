"""采样用机凭据测试：覆盖甲乙双机同台仪器的借用确认、换班、重传幂等与水样归属。

场景主线（对应业务验收）：
1. 手机设备页确认借用请求 → 水质采样登记设备读数；
2. 两部手机同时为同台设备提交读数 → 仅生效班次出正式样本，另一班次待核；
3. 回设备端查看持有效限人员；
4. 交班签收重传两遍只给一份生效凭据，下一班仍可另行交接；
5. 已核准样本快照借用人/设备编号，事后换班仍可回查；
6. 待核样本确认归属后才转入正式记录。
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def use_fresh_store() -> None:
    db_path = tempfile.mktemp(suffix="_credential.sqlite3")
    Path(db_path).unlink(missing_ok=True)
    os.environ["WORKBENCH_DB"] = db_path
    import app.store as sm
    sm.store.path = Path(db_path)
    sm.store.__init__()


from app.store import store
from app.services.device_credential import DeviceCredentialService
from app.services.water_sample import WaterSampleService


class TestDeviceCredentialFlow(unittest.TestCase):
    """监测仪借用申请核验班次归属的端到端规则。"""

    @classmethod
    def setUpClass(cls):
        use_fresh_store()
        cls.cred = DeviceCredentialService()
        cls.water = WaterSampleService()

    def _create_credential(self, device_no: str, borrower: str, shift: str, idem: str,
                           handover_shift: str = "") -> dict:
        values = {
            "设备编号": device_no,
            "借用人": borrower,
            "所属班次": shift,
            "交接班次": handover_shift,
            "幂等键": idem,
            "备注说明": "测试借用申请",
        }
        entry, missing = self.cred.create_entry(values)
        self.assertEqual(missing, [])
        self.assertIsNotNone(entry)
        return entry

    def _reading(self, credential_id: int, point: str) -> tuple[dict | None, str]:
        return self.water.register_device_reading(
            {
                "采样点": point,
                "pH值": "7.1",
                "溶解氧": "6.2mg/L",
                "浊度值": "9.8NTU",
            },
            credential_id,
        )

    def test_01_seed_has_single_active_credential_for_d4(self):
        """种子数据：仪器 D4 仅有一份生效凭据，晚班申请仍待确认。"""
        active = self.cred.active_credential("DEVI-D4")
        self.assertIsNotNone(active)
        self.assertEqual(active["所属班次"], "早班")
        self.assertEqual(active["借用人"], "李监测")
        pending = [r for r in store.rows("device_credential")
                   if r["设备编号"] == "DEVI-D4" and r["status"] == "待确认"]
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["所属班次"], "晚班")

    def test_02_confirm_borrow_from_device_page_issues_active_credential(self):
        """甲在手机设备页确认 D4 借用申请后，得到生效凭据并可登记正式水样。"""
        jia = self._create_credential(
            "DEVI-AQ-001", "甲监测员", "白班", "jia-aq001-borrow")
        self.assertEqual(jia["status"], "待确认")
        entry, msg = self.cred.run_action(jia["id"], "确认借用")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["status"], "生效中")
        self.assertIn("白班", msg)
        self.assertEqual(self.cred.active_credential("DEVI-AQ-001")["id"], jia["id"])

        sample, message = self._reading(jia["id"], "淠河上游水库出口")
        self.assertEqual(sample["status"], "已确认")
        self.assertFalse(sample["pending"])
        self.assertEqual(sample["设备编号"], "DEVI-AQ-001")
        self.assertEqual(sample["借用人"], "甲监测员")
        self.assertEqual(sample["所属班次"], "白班")
        self.assertIn("正式", message)

    def test_03_duplicate_borrow_request_returns_same_credential(self):
        """回执迟到后重传同一借用申请（同幂等键），不产生第二条记录。"""
        before = len(store.rows("device_credential"))
        first = self._create_credential(
            "DEVI-CAM-003", "重传测试员", "夜班", "dup-key-001")
        second = self._create_credential(
            "DEVI-CAM-003", "重传测试员", "夜班", "dup-key-001")
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(store.rows("device_credential")), before + 1)

    def test_04_handover_revokes_previous_and_duplicate_signoff_is_idempotent(self):
        """乙交班签收 D4：早班凭据失效、晚班生效；签收重传两遍只给一份生效凭据。"""
        evening = next(
            r for r in store.rows("device_credential")
            if r["设备编号"] == "DEVI-D4" and r["所属班次"] == "晚班"
        )
        morning_id = self.cred.active_credential("DEVI-D4")["id"]

        entry, msg = self.cred.run_action(evening["id"], "交班签收")
        self.assertEqual(entry["status"], "生效中")
        self.assertIn("已失效", msg)
        self.assertEqual(store.find("device_credential", morning_id)["status"], "已失效")
        self.assertEqual(self.cred.active_credential("DEVI-D4")["id"], evening["id"])

        # 同一签收再传一遍：返回同一份生效凭据，不重复签发。
        again, msg2 = self.cred.run_action(evening["id"], "交班签收")
        self.assertEqual(again["id"], evening["id"])
        self.assertEqual(again["status"], "生效中")
        self.assertIn("不重复签发", msg2)
        active_rows = [r for r in store.rows("device_credential")
                       if r["设备编号"] == "DEVI-D4" and r["status"] == "生效中"]
        self.assertEqual(len(active_rows), 1)

    def test_05_next_shift_can_still_handover_after_retransmit(self):
        """重传不影响下一班另行交接：新班次签收后成为唯一持有效限方。"""
        night = self._create_credential(
            "DEVI-D4", "丙监测员", "夜班", "d4-night-handover",
            handover_shift="夜班")
        entry, _ = self.cred.run_action(night["id"], "交班签收")
        self.assertEqual(entry["status"], "生效中")
        self.assertEqual(self.cred.active_credential("DEVI-D4")["id"], night["id"])
        d4_rows = [r for r in store.rows("device_credential") if r["设备编号"] == "DEVI-D4"]
        self.assertEqual(sum(1 for r in d4_rows if r["status"] == "生效中"), 1)
        self.assertEqual(sum(1 for r in d4_rows if r["status"] == "已失效"), 2)

    def test_06_two_phones_same_device_only_one_formal_sample(self):
        """两部手机同时提交同台设备读数：仅生效班次正式，另一班次待核。"""
        device_no = "DEVI-WL-002"
        shift_a = self._create_credential(device_no, "甲监测员", "A班", "wl-a")
        shift_b = self._create_credential(device_no, "乙监测员", "B班", "wl-b")
        self.cred.run_action(shift_a["id"], "确认借用")

        sample_a, msg_a = self._reading(shift_a["id"], "淮河入河口A点")
        sample_b, msg_b = self._reading(shift_b["id"], "淮河入河口B点")

        self.assertEqual(sample_a["status"], "已确认")
        self.assertFalse(sample_a["pending"])
        self.assertEqual(sample_b["status"], "待核")
        self.assertTrue(sample_b["pending"])
        self.assertIn("待核", msg_b)
        # 待核样本同样保留设备与班次快照。
        self.assertEqual(sample_b["设备编号"], device_no)
        self.assertEqual(sample_b["所属班次"], "B班")

        # 设备端查看持有效限：只有 A 班。
        permissions = self.cred.device_permissions()
        wl = next(item for item in permissions if item["设备编号"] == device_no)
        self.assertEqual(wl["active"]["所属班次"], "A班")
        self.assertEqual(wl["active"]["借用人"], "甲监测员")

        # B 班在 A 班仍持有效限时无法确认归属。
        rejected, reject_msg = self.water.run_action(sample_b["id"], "确认归属")
        self.assertIsNone(rejected)
        self.assertIn("不一致", reject_msg)
        self.assertEqual(store.find("water_sample", sample_b["id"])["status"], "待核")

    def test_07_pending_sample_becomes_formal_after_ownership_confirmed(self):
        """待核样本在对应班次凭据生效并确认归属后，才转入正式记录。"""
        device_no = "DEVI-WL-002"
        b_cred = next(
            r for r in store.rows("device_credential")
            if r["设备编号"] == device_no and r["所属班次"] == "B班"
        )
        pending_sample = next(
            r for r in store.rows("water_sample")
            if r.get("设备编号") == device_no and r["status"] == "待核"
        )
        # B 班完成交班签收，A 班凭据自动失效。
        self.cred.run_action(b_cred["id"], "交班签收")
        self.assertEqual(self.cred.active_credential(device_no)["所属班次"], "B班")

        entry, msg = self.water.run_action(pending_sample["id"], "确认归属")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["status"], "已确认")
        self.assertFalse(entry["pending"])
        self.assertIn("正式记录", msg)
        self.assertEqual(entry["借用人"], "乙监测员")

    def test_08_approved_sample_keeps_snapshot_after_later_handover(self):
        """已核准样本继续指向当时借用人与设备编号，事后换班仍可回查。"""
        approved = next(
            r for r in store.rows("water_sample")
            if r["采样点"] == "淮河入河口A点"
        )
        snapshot_borrower = approved["借用人"]
        snapshot_shift = approved["所属班次"]
        snapshot_device = approved["设备编号"]

        # 之后再次换班给 C 班。
        c_cred = self._create_credential(snapshot_device, "丙监测员", "C班", "wl-c")
        self.cred.run_action(c_cred["id"], "交班签收")
        self.assertEqual(self.cred.active_credential(snapshot_device)["所属班次"], "C班")

        approved = store.find("water_sample", approved["id"])
        self.assertEqual(approved["status"], "已确认")
        self.assertEqual(approved["借用人"], snapshot_borrower)
        self.assertEqual(approved["所属班次"], snapshot_shift)
        self.assertEqual(approved["设备编号"], snapshot_device)

        # 凭据历史可按设备回查整条交接链。
        history = self.cred.credential_history(snapshot_device)
        shifts = {r["所属班次"] for r in history}
        self.assertEqual(shifts, {"A班", "B班", "C班"})

    def test_09_reading_rejects_unknown_or_mismatched_credential(self):
        """无效凭据或设备编号不一致的读数被拒绝，不进入正式/待核记录。"""
        entry, msg = self.water.register_device_reading(
            {"采样点": "无凭据点", "pH值": "7.0", "溶解氧": "6.0mg/L"}, 99999)
        self.assertIsNone(entry)
        self.assertIn("不存在", msg)

        active = self.cred.active_credential("DEVI-D4")
        entry, msg = self.water.register_device_reading(
            {"采样点": "串号点", "pH值": "7.0", "溶解氧": "6.0mg/L",
             "设备编号": "DEVI-AQ-001"},
            active["id"],
        )
        self.assertIsNone(entry)
        self.assertIn("不一致", msg)

    def test_10_concurrent_readings_keep_single_formal_sample(self):
        """并发压测：两线程同时为同台设备登记读数，始终只有一份正式样本。"""
        device_no = "DEVI-CAM-003"
        cred_x = self._create_credential(device_no, "并发X", "X班", "cam-x")
        cred_y = self._create_credential(device_no, "并发Y", "Y班", "cam-y")
        self.cred.run_action(cred_x["id"], "确认借用")
        before = len(store.rows("water_sample"))
        outcomes: list[tuple[str, str]] = []
        lock = threading.Lock()

        def submit(credential_id: int, point: str) -> None:
            sample, _ = self._reading(credential_id, point)
            with lock:
                outcomes.append((point, sample["status"]))

        t1 = threading.Thread(target=submit, args=(cred_x["id"], "并发点X"))
        t2 = threading.Thread(target=submit, args=(cred_y["id"], "并发点Y"))
        t1.start(); t2.start()
        t1.join(); t2.join()

        self.assertEqual(len(outcomes), 2)
        self.assertEqual({status for _, status in outcomes}, {"待核", "已确认"})
        new_rows = store.rows("water_sample")[before:]
        self.assertEqual(sum(1 for r in new_rows if r["status"] == "已确认"), 1)
        self.assertEqual(sum(1 for r in new_rows if r["status"] == "待核"), 1)


if __name__ == "__main__":
    unittest.main()
