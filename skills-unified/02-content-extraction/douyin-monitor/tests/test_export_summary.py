from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/export_summary.py"
spec = importlib.util.spec_from_file_location("douyin_radar", SCRIPT)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def sample_data() -> dict:
    item = {
        "blogger_alias": "测试博主",
        "create_time_str": "2026-09-12 10:00",
        "title": "AI 算力基础设施升级",
        "verdict": "光模块需求继续增长",
        "signal": "偏多",
        "points": ["400G 需求提升"],
    }
    return {
        "skill": "douyin-monitor",
        "hours": 24,
        "filters": {"blogger_id": None, "tag": None},
        "investment": {
            "content": {"total_videos": 1, "analysis_count": 1, "items": [item]},
            "digest": {
                "digest": {
                    "market": "AI 算力是当前主要方向。",
                    "directions": [{"topic": "AI算力", "strength": "高", "view": "需求增长"}],
                    "strategy": ["关注订单兑现"],
                    "divergence": "估值和兑现节奏存在分歧。",
                }
            },
        },
        "ai": {
            "ai_total": 1,
            "analyzed_count": 1,
            "digest": {
                "progress": "模型效率和算力基础设施同步演进。",
                "investment_link": "映射光模块和服务器配套。",
                "directions": [{"domain": "算力与硬件", "strength": "高", "maturity": "商用", "view": "基础设施扩张", "watch": ["出货量"]}],
            },
            "groups": [{"domain": {"label": "算力与硬件"}, "count": 1, "items": [item]}],
        },
    }


def test_renderers_include_core_sections() -> None:
    data = sample_data()
    markdown = module.render_markdown(data)
    html = module.render_html(data)
    payload = json.dumps(data, ensure_ascii=False)

    assert "投资综述" in markdown
    assert "AI 技术综述" in markdown
    assert "AI 算力基础设施升级" in markdown
    assert "不构成具体买卖" in markdown
    assert "<h2>投资综述</h2>" in html
    assert "AI 技术综述" in html
    assert "测试博主" in html
    assert "AI 算力基础设施升级" in html
    assert "<article>" in html
    assert "不构成具体买卖" in html
    assert "测试博主" in payload


def test_collect_calls_existing_service_methods() -> None:
    calls: list[tuple[str, int, str | None, str | None]] = []

    class FakeService:
        def build(self, hours, *, blogger_id=None, tag=None):
            calls.append(("build", hours, blogger_id, tag))
            return {"total_videos": 0, "analysis_count": 0, "items": []}

        def build_digest(self, hours, *, blogger_id=None, tag=None):
            calls.append(("digest", hours, blogger_id, tag))
            return {"digest": None}

        def build_ai(self, hours, *, blogger_id=None, tag=None):
            calls.append(("ai", hours, blogger_id, tag))
            return {"ai_total": 0, "analyzed_count": 0, "groups": [], "digest": None}

    result = module.collect(FakeService(), "both", 72, "blogger", "AI")

    assert set(result) == {"skill", "hours", "filters", "investment", "ai"}
    assert calls == [
        ("build", 72, "blogger", "AI"),
        ("digest", 72, "blogger", "AI"),
        ("ai", 72, "blogger", "AI"),
    ]
