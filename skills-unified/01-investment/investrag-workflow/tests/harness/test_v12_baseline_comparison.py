"""同一批固定行情逐条对照 v1.2 与 v1：仅获批差异（gray_vr_chg_le=null）不同，其余一致。

v1.2 判定逻辑内联自基线 price_status_writer.classify_t0（已随 v1 抽离），
用于回归对照，不作为运行时路径。固定批次覆盖 framework_20261203 实证的关键案例。
"""

import importlib
import sys
import unittest
from pathlib import Path

ADAPTERS = Path(__file__).resolve().parents[2] / "scripts/harness/adapters"
sys.path.insert(0, str(ADAPTERS))
pg = importlib.import_module("push_gate")
md = importlib.import_module("market_data")


def v12_classify(chg, vr, v20, sealed, limit):
    """基线 v1.2 三态（gray_vr_chg_le 隐含为 5，即 20cm 存在 (5,7] 非单调空洞）。"""
    if chg > (12 if limit == 20 else 7) or sealed or (v20 > 2.0 and chg > 3):
        return "reacting"
    if (limit == 20 and 7 < chg <= 12) or (vr > 2.0 and chg <= 5) or (limit == 10 and 5 < chg <= 7):
        return "gray"
    return "unreacted"


def v1_classify(chg, vr, v20, sealed, limit):
    cfg = pg.default_config()["gates"]["market_reaction_gate"]
    snap = md.MarketSnapshot("000000", "SZ", "2026-12-02", False, 10 * (1 + chg / 100), 10,
                             chg, vr, "closed_v_pv", v20=v20, sealed=sealed,
                             sealed_method="exact_limit_up" if sealed else "approx_none",
                             data_source="tencent_kline")
    return pg.classify_snapshot(snap, limit, cfg)[0]


# (label, chg, vr, v20, sealed, board_limit) —— framework 实证关键案例 + 边界扫描。
FIXED_BATCH = [
    ("联动科技 8.35% 盲区", 8.35, 1.06, 1.22, False, 20),
    ("华正新材 4.18% 温和放量", 4.18, 2.14, 1.97, False, 10),
    ("高凯 3.78% 吸筹放量", 3.78, 1.27, 2.34, False, 20),
    ("胜蓝 20% 封板", 20.0, 1.8, 1.9, True, 20),
    ("2.73% 高 v20 未过涨幅", 2.73, 0.98, 2.14, False, 20),
    ("主板 6% 灰区", 6.0, 1.0, 1.0, False, 10),
    ("主板 -2.76% 缩量", -2.76, 0.7, 1.02, False, 10),
    ("20cm 12% 上沿", 12.0, 1.0, 1.0, False, 20),
    ("主板 7% 上沿", 7.0, 1.0, 1.0, False, 10),
]


class V12VsV1Tests(unittest.TestCase):
    def test_only_approved_diff_diverges(self):
        approved_diffs, identical = [], 0
        for label, chg, vr, v20, sealed, board in FIXED_BATCH:
            old, new = v12_classify(chg, vr, v20, sealed, board), v1_classify(chg, vr, v20, sealed, board)
            if old != new:
                approved_diffs.append((label, chg, vr, board, old, new))
            else:
                identical += 1
        # 固定批次中这些案例 v1.2 与 v1 完全一致（无 (5,7] 放量案例）。
        self.assertEqual(len(approved_diffs), 0, approved_diffs)
        self.assertEqual(identical, len(FIXED_BATCH))

    def test_approved_monotonic_fix_is_the_only_systematic_diff(self):
        # 扫描 20cm (5%,7%] 且量比>2：v1.2 判 unreacted（空洞），v1 判 gray（获批修复）。
        diffs = []
        for board in (10, 20):
            for tenth in range(-500, 2501):
                chg = tenth / 100
                for vr in (0.5, 2.14, 3.0):
                    for v20 in (1.0, 2.5):
                        old = v12_classify(chg, vr, v20, False, board)
                        new = v1_classify(chg, vr, v20, False, board)
                        if old != new:
                            diffs.append((board, chg, vr, v20, old, new))
        # 全部差异必须是 20cm、涨幅 (5,7]、量比>2、v20 未触发 reacting 的 unreacted→gray。
        for board, chg, vr, _v20, old, new in diffs:
            self.assertEqual(board, 20)
            self.assertTrue(5 < chg <= 7, (chg,))
            self.assertGreater(vr, 2.0)
            self.assertEqual((old, new), ("unreacted", "gray"))
        self.assertTrue(diffs, "获批修复应在 (5,7] 放量带产生差异")

    def test_v1_is_monotonic_in_chg(self):
        for board in (10, 20):
            prev = 0
            for tenth in range(-500, 2501):
                chg = tenth / 100
                status = v1_classify(chg, 2.14, 1.0, False, board)
                severity = pg.SEVERITY[pg.STATUS_VERDICT[status]]
                self.assertGreaterEqual(severity, prev, (board, chg))
                prev = severity


if __name__ == "__main__":
    unittest.main()
