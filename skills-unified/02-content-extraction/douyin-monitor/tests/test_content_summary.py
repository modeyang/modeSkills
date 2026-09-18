from __future__ import annotations

import json
from pathlib import Path

import pytest
import requests

from scripts.content_extractor import ContentExtractor
from scripts.content_summary import (
    DEFAULT_CATEGORY_DATA,
    CategoryConfig,
    ContentSummaryService,
    DashScopeSummaryClient,
    LLMUnavailable,
    SummaryConfigError,
    _digest_age_hours,
    _infer_form,
    classify_ai,
    classify_video,
    extract_snippet,
    load_summary_config,
    local_analysis,
    parse_ai_digest,
    parse_analysis,
    parse_digest,
)
from scripts.dashboard_db import DashboardDatabase
from scripts.models import VideoRecord
from scripts.sqlite_store import SQLiteStore


@pytest.fixture
def category_config():
    return CategoryConfig.from_dict(
        {
            "version": 1,
            "forms": [
                {"id": "deep", "label": "深度研报", "priority": 100, "keywords": ["产业链", "拆解"]},
                {"id": "flash", "label": "快讯资讯", "priority": 80, "keywords": ["盘前", "快讯"]},
                {"id": "other", "label": "其他", "priority": 0, "keywords": []},
            ],
            "topics": [
                {"id": "ai", "label": "AI算力", "priority": 100, "keywords": ["AI", "算力"]},
                {"id": "optical", "label": "光通信/CPO", "priority": 90, "keywords": ["光模块", "CPO"]},
                {"id": "other", "label": "其他", "priority": 0, "keywords": []},
            ],
        }
    )


def test_load_summary_config_uses_default_when_missing(tmp_path):
    config = load_summary_config(tmp_path)
    assert config.version == 1
    assert (tmp_path / "config" / "content_categories.json").exists()
    assert any(rule.id == "deep_report" for rule in config.forms)


def test_load_summary_config_rejects_invalid_json(tmp_path):
    path = tmp_path / "config" / "content_categories.json"
    path.parent.mkdir()
    path.write_text("{broken", encoding="utf-8")
    with pytest.raises(SummaryConfigError):
        load_summary_config(tmp_path)


def test_classify_video_uses_title_tags_and_transcript(category_config):
    result = classify_video(
        "OCS 光模块产业链拆解",
        "AI 算力集群需要更高带宽。",
        ["光通信"],
        category_config,
    )
    assert result["form"]["id"] == "deep"
    assert [topic["id"] for topic in result["topics"]] == ["optical", "ai"]
    assert result["is_extracted"] is True


def test_classify_video_falls_back_to_inferred_form(category_config):
    # No keyword matches, so the form comes from the content shape instead of
    # landing in 其他; only a completely empty item stays unclassified.
    result = classify_video("一条普通记录", "", [], category_config)
    assert result["form"]["id"] != "other"
    assert result["topics"][0]["id"] == "other"
    assert result["is_extracted"] is False

    empty = classify_video("", "", [], category_config)
    assert empty["form"]["id"] == "other"


def test_extract_snippet_cleans_asr_tags_hashtags_and_truncates():
    text = "<|NEUTRAL|>第一句讲算力。第二句讲光模块。#AI #投资 " + "后续内容" * 100
    snippet = extract_snippet(text, max_chars=30)
    assert "<|" not in snippet
    assert "#AI" not in snippet
    assert len(snippet) <= 31
    assert "第一句讲算力" in snippet


ANALYSIS_JSON = (
    '{"verdict": "政策给出算力数量级目标，光通信最直接受益", '
    '"points": ["2030 年智能算力较 2025 年增 5 倍", "要求部署 400G+ 高速传输"], '
    '"entities": ["光模块", "光纤", "光模块"], '
    '"signal": "偏多"}'
)


def test_parse_analysis_accepts_fenced_and_wrapped_output():
    parsed = parse_analysis(f"```json\n{ANALYSIS_JSON}\n```")
    assert parsed == {
        "verdict": "政策给出算力数量级目标，光通信最直接受益",
        "points": ["2030 年智能算力较 2025 年增 5 倍", "要求部署 400G+ 高速传输"],
        "entities": ["光模块", "光纤"],
        "signal": "偏多",
    }

    wrapped = parse_analysis(f"好的，结果如下：\n{ANALYSIS_JSON}\n希望有帮助。")
    assert wrapped is not None
    assert wrapped["signal"] == "偏多"


def test_parse_analysis_caps_points_and_normalizes_signal():
    parsed = parse_analysis(
        json.dumps(
            {
                "verdict": "结论",
                "points": ["一", "二", "三", "四"],
                "entities": ["A", "B"],
                "signal": "unknown-value",
            },
            ensure_ascii=False,
        )
    )
    assert parsed is not None
    assert parsed["points"] == ["一", "二"]
    assert parsed["signal"] == "中性"


def test_parse_analysis_rejects_unusable_payloads():
    assert parse_analysis("这不是 JSON") is None
    assert parse_analysis("{broken json") is None
    assert parse_analysis('{"points": []}') is None
    assert parse_analysis(None) is None


def test_local_analysis_falls_back_to_snippet():
    result = local_analysis("第一句讲光模块。第二句讲算力。")
    assert result["verdict"].startswith("第一句讲光模块")
    assert result["points"] == []
    assert result["entities"] == []
    assert result["signal"] == "中性"
    assert local_analysis(None)["verdict"] == "尚未提取口播文本"


def test_openai_compatible_endpoint_normalization():
    assert DashScopeSummaryClient._normalize_endpoint("http://127.0.0.1:8317") == "http://127.0.0.1:8317/v1/chat/completions"
    assert DashScopeSummaryClient._normalize_endpoint("http://127.0.0.1:8317/v1") == "http://127.0.0.1:8317/v1/chat/completions"
    assert DashScopeSummaryClient._normalize_endpoint("http://127.0.0.1:8317/v1/chat/completions") == "http://127.0.0.1:8317/v1/chat/completions"


def test_summary_client_ignores_env_proxy_for_a_loopback_gateway(monkeypatch):
    # Hosted shells export HTTP_PROXY for their own broker; a local gateway must
    # never be reached through it, or every analysis degrades.
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")

    local = DashScopeSummaryClient("test-key", base_url="http://127.0.0.1:8317")
    assert isinstance(local.session, requests.Session)
    assert local.session.trust_env is False

    assert DashScopeSummaryClient("test-key", base_url="http://localhost:8317/v1").session.trust_env is False
    # Remote endpoints keep the ambient proxy configuration.
    assert DashScopeSummaryClient("test-key", base_url="https://api.example.com/v1").session is requests

    injected = object()
    assert DashScopeSummaryClient("test-key", base_url="http://127.0.0.1:8317", session=injected).session is injected


def test_dashscope_client_returns_structured_analysis_and_maps_failures():
    class Response:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": ANALYSIS_JSON}}]}

    class Session:
        def __init__(self, response):
            self.response = response
            self.calls = []

        def post(self, *args, **kwargs):
            self.calls.append((args, kwargs))
            return self.response

    session = Session(Response())
    client = DashScopeSummaryClient("test-key", session=session)
    analysis = client.analyze("一段足够长的研究文本")
    assert analysis["signal"] == "偏多"
    assert analysis["points"][0].startswith("2030 年")
    assert session.calls[0][1]["json"]["model"] == "qwen-plus"

    class ErrorResponse:
        status_code = 401

        def json(self):
            return {}

    with pytest.raises(LLMUnavailable):
        DashScopeSummaryClient("test-key", session=Session(ErrorResponse())).analyze("文本")

    class GarbageResponse:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "没有结构化内容"}}]}

    with pytest.raises(LLMUnavailable):
        DashScopeSummaryClient("test-key", session=Session(GarbageResponse())).analyze("文本")


def test_content_summary_service_writes_and_reads_cache(tmp_path, category_config):
    db_path = tmp_path / "monitor.db"
    store = SQLiteStore(db_path)
    store.blogger_add(
        blogger_id="blogger-1",
        alias="研究员",
        source_ref="https://www.douyin.com/user/blogger-1",
        tags=["光通信"],
    )
    store.video_upsert(
        "blogger-1",
        VideoRecord(
            video_id="video-1",
            title="盘前 CPO 光模块观点",
            create_time=1788910000,
            share_url="https://example.com/video-1",
        ),
    )
    extracted = tmp_path / "user-data" / "extracted" / "video-1"
    extracted.mkdir(parents=True)
    (extracted / "transcript.txt").write_text("盘前关注光模块和CPO产业链。", encoding="utf-8")

    class FakeLLM:
        model = "fake-model"
        calls = 0

        def analyze(self, text):
            self.calls += 1
            return {
                "verdict": "光通信订单能见度提升，短期有展会催化",
                "points": ["OCS 加速部署", "800G 需求上修"],
                "entities": ["中际旭创"],
                "signal": "偏多",
            }

    llm = FakeLLM()
    service = ContentSummaryService(
        DashboardDatabase(db_path),
        ContentExtractor(output_dir=tmp_path / "user-data" / "extracted"),
        category_config,
        llm_client=llm,
    )
    result = service.build(hours=24, now_timestamp=1788913600)
    assert result["total_videos"] == 1
    assert result["analysis_count"] == 1
    assert result["analysis_availability"] == "llm"
    item = result["items"][0]
    assert item["analysis_source"] == "llm"
    assert item["verdict"].startswith("光通信订单能见度")
    assert item["points"] == ["OCS 加速部署", "800G 需求上修"]
    assert item["entities"] == ["中际旭创"]
    assert item["signal"] == "偏多"
    assert llm.calls == 1
    cache_path = extracted / "summary.json"
    assert cache_path.exists()
    cached = json.loads(cache_path.read_text(encoding="utf-8"))
    assert cached["video_id"] == "video-1"
    assert cached["version"] == 3
    assert cached["signal"] == "偏多"
    second = service.build(hours=24, now_timestamp=1788913600)
    assert second["items"][0]["analysis_source"] == "llm"
    assert llm.calls == 1

    changed_config = CategoryConfig.from_dict({
        "version": 1,
        "forms": [
            {"id": "deep", "label": "深度研报", "priority": 100, "keywords": ["产业链", "拆解", "新词"]},
            {"id": "flash", "label": "快讯资讯", "priority": 80, "keywords": ["盘前", "快讯"]},
            {"id": "other", "label": "其他", "priority": 0, "keywords": []},
        ],
        "topics": [
            {"id": "ai", "label": "AI算力", "priority": 100, "keywords": ["AI", "算力"]},
            {"id": "optical", "label": "光通信/CPO", "priority": 90, "keywords": ["光模块", "CPO"]},
            {"id": "other", "label": "其他", "priority": 0, "keywords": []},
        ],
    })
    changed = ContentSummaryService(
        DashboardDatabase(db_path),
        ContentExtractor(output_dir=tmp_path / "user-data" / "extracted"),
        changed_config,
        llm_client=llm,
    )
    changed.build(hours=24, now_timestamp=1788913600)
    # Taxonomy tuning must reuse the same per-item analysis cache.
    assert llm.calls == 1


DIGEST_JSON = json.dumps(
    {
        "market": "加息预期主导风险偏好，资金在硬科技与红利之间再平衡。",
        "directions": [
            {
                "topic": "光通信/CPO",
                "strength": "高",
                "view": "订单与业绩能见度最高，短期看展会催化。",
                "catalysts": ["光博会", "400G 升级"],
                "risks": ["估值透支"],
            },
            {"topic": "AI算力", "strength": "未知等级", "view": "资本开支上修。"},
        ],
        "strategy": ["事件驱动参与", "结构优先于指数"],
        "divergence": "算力行情是牛回头还是美股映射，博主结论相反。",
        "confidence": "中",
    },
    ensure_ascii=False,
)


def test_parse_digest_normalizes_levels_and_lists():
    parsed = parse_digest(f"```json\n{DIGEST_JSON}\n```")
    assert parsed is not None
    assert parsed["market"].startswith("加息预期主导")
    assert parsed["directions"][0]["strength"] == "高"
    assert parsed["directions"][0]["catalysts"] == ["光博会", "400G 升级"]
    assert parsed["directions"][1]["strength"] == "中"
    assert parsed["strategy"] == ["事件驱动参与", "结构优先于指数"]
    assert parsed["confidence"] == "中"


def test_parse_digest_rejects_unusable_payloads():
    assert parse_digest("不是 JSON") is None
    assert parse_digest('{"directions": []}') is None
    assert parse_digest(None) is None


def _seed_analyzed_videos(db_path, tmp_path, count, category_config):
    store = SQLiteStore(db_path)
    store.blogger_add(
        blogger_id="blogger-1",
        alias="研究员",
        source_ref="https://www.douyin.com/user/blogger-1",
        tags=["光通信"],
    )
    extracted = tmp_path / "user-data" / "extracted"
    for index in range(count):
        video_id = f"video-{index}"
        store.video_upsert(
            "blogger-1",
            VideoRecord(
                video_id=video_id,
                title=f"光模块 CPO 订单上修 {index}",
                create_time=1788910000 + index,
                share_url=f"https://example.com/{video_id}",
            ),
        )
        video_dir = extracted / video_id
        video_dir.mkdir(parents=True, exist_ok=True)
        (video_dir / "transcript.txt").write_text("光模块与CPO产业链订单上修。", encoding="utf-8")
    return extracted


class _DigestLLM:
    model = "fake-model"

    def __init__(self):
        self.digest_calls = 0
        self.analyze_calls = 0

    def analyze(self, text):
        self.analyze_calls += 1
        return {
            "verdict": "光模块订单上修，产业链景气延续",
            "points": ["400G 放量"],
            "entities": ["中际旭创"],
            "signal": "偏多",
        }

    def digest(self, text):
        self.digest_calls += 1
        return parse_digest(DIGEST_JSON)


def test_build_digest_uses_item_cache_and_persists(tmp_path, category_config):
    db_path = tmp_path / "monitor.db"
    extracted = _seed_analyzed_videos(db_path, tmp_path, 4, category_config)
    llm = _DigestLLM()
    service = ContentSummaryService(
        DashboardDatabase(db_path),
        ContentExtractor(output_dir=extracted),
        category_config,
        llm_client=llm,
    )
    # Warm the per-item cache the way the panel does on first load.
    service.build(hours=24, now_timestamp=1788913600)
    analyze_calls_after_build = llm.analyze_calls

    digest = service.build_digest(hours=24, now_timestamp=1788913600)

    assert digest["digest_status"] == "fresh"
    assert digest["analyzed_count"] == 4
    assert digest["digest"]["market"].startswith("加息预期主导")
    assert llm.digest_calls == 1
    assert llm.analyze_calls == analyze_calls_after_build
    cache_files = list((tmp_path / "user-data" / "summary_digest").glob("*.json"))
    assert len(cache_files) == 1

    again = service.build_digest(hours=24, now_timestamp=1788913600)
    assert again["digest_status"] == "cached"
    assert llm.digest_calls == 1


def test_build_digest_regenerates_once_cache_expires(tmp_path, category_config):
    db_path = tmp_path / "monitor.db"
    extracted = _seed_analyzed_videos(db_path, tmp_path, 4, category_config)
    llm = _DigestLLM()
    service = ContentSummaryService(
        DashboardDatabase(db_path),
        ContentExtractor(output_dir=extracted),
        category_config,
        llm_client=llm,
    )
    service.build(hours=24, now_timestamp=1788913600)
    first = service.build_digest(hours=24, now_timestamp=1788913600)
    assert first["digest_status"] == "fresh"

    # Age the cached digest the way a days-old summary looks on the panel.
    cache_file = next((tmp_path / "user-data" / "summary_digest").glob("*.json"))
    stale = json.loads(cache_file.read_text(encoding="utf-8"))
    stale["generated_at"] = "2026-09-14T16:26:09+08:00"
    cache_file.write_text(json.dumps(stale, ensure_ascii=False), encoding="utf-8")

    again = service.build_digest(hours=24, now_timestamp=1788913600)

    assert again["digest_status"] == "fresh"
    assert again["digest"]["generated_at"] != "2026-09-14T16:26:09+08:00"
    assert llm.digest_calls == 2


def test_digest_age_hours_rejects_unusable_timestamps():
    assert _digest_age_hours(None) is None
    assert _digest_age_hours("") is None
    assert _digest_age_hours("不是时间") is None
    assert _digest_age_hours("2026-09-18T00:00:00") is not None


def test_build_digest_reports_insufficient_samples(tmp_path, category_config):
    db_path = tmp_path / "monitor.db"
    SQLiteStore(db_path)
    service = ContentSummaryService(
        DashboardDatabase(db_path),
        ContentExtractor(output_dir=tmp_path / "user-data" / "extracted"),
        category_config,
        llm_client=_DigestLLM(),
    )

    result = service.build_digest(hours=24, now_timestamp=1788913600)

    assert result["total_videos"] == 0
    assert result["digest"] is None
    assert result["digest_status"] == "insufficient"
    assert "不足" in result["digest_message"]


def test_build_digest_degrades_when_llm_fails(tmp_path, category_config):
    db_path = tmp_path / "monitor.db"
    extracted = _seed_analyzed_videos(db_path, tmp_path, 3, category_config)

    class FailingDigestLLM(_DigestLLM):
        def digest(self, text):
            raise LLMUnavailable("服务不可用")

    llm = FailingDigestLLM()
    service = ContentSummaryService(
        DashboardDatabase(db_path),
        ContentExtractor(output_dir=extracted),
        category_config,
        llm_client=llm,
    )
    service.build(hours=24, now_timestamp=1788913600)
    result = service.build_digest(hours=24, now_timestamp=1788913600)

    assert result["digest"] is None
    assert result["digest_status"] == "degraded"
    assert result["topics"]


AI_DIGEST_JSON = json.dumps(
    {
        "progress": "本期技术主线是降本与扩容并行，国产算力适配与高速互联是焦点。",
        "directions": [
            {
                "domain": "算力与硬件",
                "strength": "高",
                "maturity": "商用",
                "view": "互联带宽成为扩容瓶颈，400G 升级打开增量。",
                "watch": ["订单落地", "电力配套"],
            },
            {"domain": "模型与算法", "strength": "中", "maturity": "不存在的阶段", "view": "开源模型迭代。"},
        ],
        "investment_link": "技术重心从模型能力转向基础设施与成本。",
        "confidence": "中",
    },
    ensure_ascii=False,
)


def test_parse_ai_digest_normalizes_maturity():
    parsed = parse_ai_digest(f"```json\n{AI_DIGEST_JSON}\n```")
    assert parsed is not None
    assert parsed["progress"].startswith("本期技术主线")
    assert parsed["directions"][0]["maturity"] == "商用"
    assert parsed["directions"][0]["watch"] == ["订单落地", "电力配套"]
    assert parsed["directions"][1]["maturity"] == "导入期"
    assert parsed["investment_link"].startswith("技术重心")
    assert parse_ai_digest('{"directions": []}') is None


def test_classify_ai_matches_domains_and_excludes_non_ai(category_config):
    config = load_summary_config(Path(__file__).resolve().parents[1])
    assert [d["label"] for d in classify_ai("大模型蒸馏争议", "", [], [], config)] == ["模型与算法"]
    assert [d["label"] for d in classify_ai("微软数据中心算力扩容", "", [], [], config)] == ["算力与硬件"]
    assert [d["label"] for d in classify_ai("用AI辅助看书", "", [], [], config)] == ["AI 应用与工具"]
    assert [d["label"] for d in classify_ai("美联储加息预期", "", [], [], config)] == []
    # A non-AI item whose topic is AI compute still lands in the fallback bucket.
    fallback = classify_ai("闲聊内容", "", [], [{"id": "ai_compute"}], config)
    assert [d["label"] for d in fallback] == ["其他 AI 资讯"]


def test_build_ai_groups_domains_and_generates_digest(tmp_path, category_config):
    db_path = tmp_path / "monitor.db"
    store = SQLiteStore(db_path)
    store.blogger_add(
        blogger_id="blogger-1",
        alias="研究员",
        source_ref="https://www.douyin.com/user/blogger-1",
        tags=["财经"],
    )
    extracted = tmp_path / "user-data" / "extracted"
    titles = ["大模型开源进展", "数据中心算力扩容", "AI辅助读书工具"]
    for index, title in enumerate(titles):
        video_id = f"ai-{index}"
        store.video_upsert(
            "blogger-1",
            VideoRecord(
                video_id=video_id,
                title=title,
                create_time=1788910000 + index,
                share_url=f"https://example.com/{video_id}",
            ),
        )
        video_dir = extracted / video_id
        video_dir.mkdir(parents=True, exist_ok=True)
        (video_dir / "transcript.txt").write_text(title + "的详细说明。", encoding="utf-8")

    class FakeAiLLM(_DigestLLM):
        def ai_digest(self, text):
            return parse_ai_digest(AI_DIGEST_JSON)

    llm = FakeAiLLM()
    service = ContentSummaryService(
        DashboardDatabase(db_path),
        ContentExtractor(output_dir=extracted),
        category_config,
        llm_client=llm,
    )
    service.build(hours=24, now_timestamp=1788913600)
    result = service.build_ai(hours=24, now_timestamp=1788913600)

    assert result["total_videos"] == 3
    assert result["ai_total"] == 3
    assert result["digest_status"] == "fresh"
    assert result["digest"]["progress"].startswith("本期技术主线")
    labels = [group["domain"]["label"] for group in result["groups"]]
    assert labels == ["模型与算法", "算力与硬件", "AI 应用与工具"]
    assert sum(group["count"] for group in result["groups"]) == 3

    again = service.build_ai(hours=24, now_timestamp=1788913600)
    assert again["digest_status"] == "cached"


def test_build_ai_reports_when_no_ai_content(tmp_path, category_config):
    db_path = tmp_path / "monitor.db"
    SQLiteStore(db_path)
    service = ContentSummaryService(
        DashboardDatabase(db_path),
        ContentExtractor(output_dir=tmp_path / "user-data" / "extracted"),
        category_config,
        llm_client=_DigestLLM(),
    )
    result = service.build_ai(hours=24, now_timestamp=1788913600)
    assert result["ai_total"] == 0
    assert result["groups"] == []
    assert result["digest_status"] == "insufficient"


def test_content_summary_groups_items_by_primary_topic(tmp_path, category_config):
    db_path = tmp_path / "monitor.db"
    store = SQLiteStore(db_path)
    store.blogger_add(
        blogger_id="blogger-1",
        alias="研究员",
        source_ref="https://www.douyin.com/user/blogger-1",
        tags=["光通信"],
    )
    for index, title in enumerate(("光模块 CPO 订单上修", "半导体设备国产替代", "光模块 800G 放量")):
        store.video_upsert(
            "blogger-1",
            VideoRecord(
                video_id=f"video-{index}",
                title=title,
                create_time=1788910000 + index,
                share_url=f"https://example.com/video-{index}",
            ),
        )
    service = ContentSummaryService(
        DashboardDatabase(db_path),
        ContentExtractor(output_dir=tmp_path / "user-data" / "extracted"),
        category_config,
    )
    result = service.build(hours=24, now_timestamp=1788913600)

    labels = [group["topic"]["label"] for group in result["groups"]]
    assert labels[0] == "光通信/CPO"
    assert sum(group["count"] for group in result["groups"]) == 3
    assert all("topic" in group and "items" in group for group in result["groups"])
    assert {entry["label"] for entry in result["forms"]} <= {"深度研报", "快讯资讯", "其他"}


def test_default_category_data_matches_shipped_config():
    root = Path(__file__).resolve().parents[1]
    file_config = json.loads(
        (root / "config" / "content_categories.json").read_text(encoding="utf-8")
    )
    assert DEFAULT_CATEGORY_DATA == file_config


def test_infer_form_uses_content_shape():
    config = load_summary_config(Path(__file__).resolve().parents[1])
    assert _infer_form(config, "", "").id == "other"
    assert _infer_form(config, "短标题", "").id == "flash"
    assert _infer_form(config, "", "中等内容。" * 30).id == "opinion"
    assert _infer_form(config, "", "长内容。" * 130).id == "deep_report"


def test_item_cache_survives_taxonomy_edits(tmp_path, category_config):
    db_path = tmp_path / "monitor.db"
    extracted = _seed_analyzed_videos(db_path, tmp_path, 1, category_config)
    llm = _DigestLLM()
    service = ContentSummaryService(
        DashboardDatabase(db_path),
        ContentExtractor(output_dir=extracted),
        category_config,
        llm_client=llm,
    )
    first = service.build(hours=24, now_timestamp=1788913600)
    assert first["items"][0]["analysis_source"] == "llm"
    assert llm.analyze_calls == 1

    retuned = CategoryConfig.from_dict(
        {
            "version": 1,
            "forms": [
                {"id": "deep", "label": "深度研报", "priority": 100, "keywords": ["全新词"]},
                {"id": "flash", "label": "快讯资讯", "priority": 80, "keywords": ["另一个词"]},
                {"id": "other", "label": "其他", "priority": 0, "keywords": []},
            ],
            "topics": [
                {"id": "ai", "label": "AI算力", "priority": 100, "keywords": ["AI", "算力"]},
                {"id": "optical", "label": "光通信/CPO", "priority": 90, "keywords": ["光模块", "CPO"]},
                {"id": "other", "label": "其他", "priority": 0, "keywords": []},
            ],
        }
    )
    second = ContentSummaryService(
        DashboardDatabase(db_path),
        ContentExtractor(output_dir=extracted),
        retuned,
        llm_client=llm,
    ).build(hours=24, now_timestamp=1788913600)
    assert second["items"][0]["analysis_source"] == "llm"
    assert llm.analyze_calls == 1
