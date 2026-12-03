from __future__ import annotations

import json
import sys
from pathlib import Path
import unittest

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.analysis.clustering import EventClusterer
from finagent_monitor_v3.models import NormalizedPost


class _FakeRepo:
    def fetch_recent_event_candidates(self, hours: int, limit: int) -> list[dict[str, object]]:
        return [
            {
                "event_key": "existing_event_key",
                "canonical_text": "NVIDIA launches new AI accelerator with strong demand",
                "links_json": json.dumps(["https://news.example.com/a"]),
            }
        ]


class ClusteringRegressionTest(unittest.TestCase):
    def test_cross_source_like_text_reuses_event_key(self) -> None:
        post = NormalizedPost(
            raw_event_id=10,
            source="news-json",
            source_post_id="n-1",
            created_at="2026-03-28T08:00:00+00:00",
            text="NVIDIA launches new AI accelerator with strong demand across data centers",
            canonical_text="NVIDIA launches new AI accelerator with strong demand across data centers",
            normalized_text_hash="ff" * 32,
            links=["https://news.example.com/a"],
        )

        clusterer = EventClusterer(repo=_FakeRepo(), similarity_threshold=0.80)
        event_key = clusterer.assign_event_key(post)

        self.assertEqual(event_key, "existing_event_key")


if __name__ == "__main__":
    unittest.main()


class ClusterNormalizeTest(unittest.TestCase):
    """2026-12-01 实测回归：转发装饰（表情/红包/分隔线）不得拆散同一纪要。"""

    def _post(self, text: str) -> NormalizedPost:
        return NormalizedPost(
            raw_event_id=11, source="bird", source_post_id="p-11",
            created_at="2026-12-01T01:48:57+00:00", text=text, canonical_text=text,
            normalized_text_hash="ab" * 32, links=[],
        )

    def test_decorated_forward_merges_via_headline(self) -> None:
        original = "❗【天风电新】机器人：中美管控相继落地，重视T链全球化与国产本体自主大脑价值-1130 ——————————— 中美机器人管控政策相继落地，但侧重点有所不同。"
        forward = "🌞【天风电新】机器人：中美管控相继落地，重视t链全球化与国产本体自主大脑价值-1130 —————中美机器人管控政策相继落地，正文其余部分被转发者删改了。"
        repo = _FakeRepo()
        repo.fetch_recent_event_candidates = lambda hours, limit: [{
            "event_key": "evt_tf_robot", "canonical_text": original, "links_json": "[]",
        }]
        key = EventClusterer(repo=repo).assign_event_key(self._post(forward))
        self.assertEqual(key, "evt_tf_robot")

    def test_different_headline_same_org_not_merged_by_headline(self) -> None:
        # 同机构不同报告：标题不同且正文无重叠，不得归并
        cand = "【天风电新】昨晚今晨两个重要事项解读：机器人中美管控对垒，商务部海关总署公告细则落地，出口管制清单调整。"
        new = "【天风电新】光伏供给侧出清深度：硅料价格拐点判断，颗粒硅成本曲线与石英砂供给瓶颈测算。"
        repo = _FakeRepo()
        repo.fetch_recent_event_candidates = lambda hours, limit: [{
            "event_key": "evt_other", "canonical_text": cand, "links_json": "[]",
        }]
        key = EventClusterer(repo=repo).assign_event_key(self._post(new))
        self.assertNotEqual(key, "evt_other")

    def test_short_text_no_headline_merge(self) -> None:
        from finagent_monitor_v3.analysis.clustering import cluster_headline
        self.assertEqual(cluster_headline("【某机构】短评"), "")

    def test_normalize_strips_decor_keeps_content(self) -> None:
        from finagent_monitor_v3.analysis.clustering import normalize_for_cluster
        a = normalize_for_cluster("❗[红包]【天风电新】机器人：中美管控🔥")
        b = normalize_for_cluster("【天风电新】机器人：中美管控")
        self.assertEqual(a, b)
