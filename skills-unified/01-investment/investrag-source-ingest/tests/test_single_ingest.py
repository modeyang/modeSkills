import os
from pathlib import Path
import subprocess

import pytest

from investrag_source_ingest_models import IngestRequest, ProviderResult
from investrag_source_ingest_executors import build_execution_plan
from scripts import ingest as ingest_module


def test_skill_scaffold_exists():
    skill_dir = Path(__file__).resolve().parents[1]
    assert (skill_dir / "SKILL.md").exists()
    assert (skill_dir / "scripts/ingest.py").exists()
    assert (skill_dir / "scripts/models.py").exists()


def test_workflow_step1_points_to_source_ingest():
    workflow_doc = Path(__file__).resolve().parents[1] / "../investrag-workflow/SKILL.md"
    content = workflow_doc.resolve().read_text(encoding="utf-8")

    assert "investrag-source-ingest" in content
    assert "Step 1" in content
    assert "统一来源摄取" in content
    assert "raw 文件先生成并落盘" in content


def test_default_executor_runs_opencli_web_read_and_extracts_content(monkeypatch):
    request = IngestRequest(source="https://example.com")
    provider = type("Provider", (), {"id": "generic_url"})()
    plan = build_execution_plan("generic_url")
    seen: dict[str, object] = {}

    def fake_run(command, capture_output, text, check, cwd=None, timeout=None):
        seen["command"] = command
        return subprocess.CompletedProcess(command, 0, stdout="Example body", stderr="")

    monkeypatch.setattr(ingest_module.subprocess, "run", fake_run)

    payload = ingest_module.default_executor(
        request=request,
        provider=provider,
        execution_plan=plan,
        step=plan.primary,
    )

    assert seen["command"][:3] == ("opencli", "web", "read")
    assert "--url" in seen["command"]
    assert "https://example.com" in seen["command"]
    assert payload["content"] == "Example body"
    assert payload["source_type"] == "generic_url"


def test_default_executor_rejects_help_output(monkeypatch):
    request = IngestRequest(source="https://x.com/user/status/1234567890")
    provider = type("Provider", (), {"id": "x_twitter"})()
    plan = build_execution_plan("x_twitter")

    def fake_run(command, capture_output, text, check, cwd=None, timeout=None):
        return subprocess.CompletedProcess(command, 0, stdout="Usage: opencli twitter [options] [command]", stderr="")

    monkeypatch.setattr(ingest_module.subprocess, "run", fake_run)

    with pytest.raises(RuntimeError, match="help output"):
        ingest_module.default_executor(
            request=request,
            provider=provider,
            execution_plan=plan,
            step=plan.fallbacks[0],
        )


def test_default_executor_uses_distinct_youtube_primary_and_fallback_commands(monkeypatch):
    request = IngestRequest(source="https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    provider = type("Provider", (), {"id": "youtube"})()
    plan = build_execution_plan("youtube")
    seen: list[tuple[str, ...]] = []

    def fake_run(command, capture_output, text, check, cwd=None, timeout=None):
        seen.append(tuple(command))
        return subprocess.CompletedProcess(command, 0, stdout="ok", stderr="")

    monkeypatch.setattr(ingest_module.subprocess, "run", fake_run)

    ingest_module.default_executor(
        request=request,
        provider=provider,
        execution_plan=plan,
        step=plan.primary,
    )
    ingest_module.default_executor(
        request=request,
        provider=provider,
        execution_plan=plan,
        step=plan.fallbacks[0],
    )

    assert seen[0][:5] == ("uv", "run", "--with", "youtube-transcript-api", "python3")
    assert seen[0][5].endswith("skills/media/youtube-content/scripts/fetch_transcript.py")
    assert seen[0][-2:] == ("--text-only", "--timestamps")
    assert seen[1][:3] == ("opencli", "youtube", "transcript")
    assert seen[0] != seen[1]


def test_douyin_uses_openclaw_key_in_environment_and_redacts_failure(monkeypatch, tmp_path):
    skill_dir = tmp_path / ".hermes/skills/media/douyin-parser"
    skill_dir.mkdir(parents=True)
    config = tmp_path / ".config/openclaw/env"
    config.parent.mkdir(parents=True)
    secret = "test-dashscope-secret"
    config.write_text(f"DASHSCOPE_API_KEY={secret}\n", encoding="utf-8")
    monkeypatch.setattr(ingest_module.Path, "home", lambda: tmp_path)

    seen: dict[str, object] = {}
    failures: list[dict[str, str]] = []

    def fake_run(command, **kwargs):
        seen["command"] = tuple(command)
        seen["env"] = kwargs["env"]
        raise RuntimeError(f"provider echoed {secret}")

    monkeypatch.setattr(ingest_module, "_run_command", fake_run)
    monkeypatch.setattr(ingest_module, "_try_douyin_parse_meta", lambda *_: {})
    monkeypatch.setattr(ingest_module, "_record_douyin_failure", lambda **kwargs: failures.append(kwargs))

    request = IngestRequest(source="https://v.douyin.com/DWLkt8mBbfU/")
    with pytest.raises(RuntimeError) as raised:
        ingest_module._execute_skill_adapter(
            request=request,
            provider_id="douyin",
            step=build_execution_plan("douyin").primary,
        )

    assert seen["command"] == ("uv", "run", "video-parser", "transcribe", "douyin", request.source)
    assert secret not in seen["command"]
    assert seen["env"]["DASHSCOPE_API_KEY"] == secret
    assert secret not in str(raised.value)
    assert secret not in failures[0]["error"]
    assert raised.value.__suppress_context__


def test_run_command_passes_explicit_environment(monkeypatch):
    expected_env = {"DASHSCOPE_API_KEY": "test-only"}
    seen: dict[str, object] = {}

    def fake_run(command, **kwargs):
        seen["env"] = kwargs.get("env")
        return subprocess.CompletedProcess(command, 0, stdout="ok", stderr="")

    monkeypatch.setattr(ingest_module.subprocess, "run", fake_run)
    ingest_module._run_command(("example",), retries=0, env=expected_env)

    assert seen["env"] == expected_env


def test_build_cli_command_for_xiaohongshu_uses_note_not_search():
    request = IngestRequest(source="https://xhslink.com/a/abc123")
    step = build_execution_plan("xiaohongshu").primary

    command = ingest_module._build_cli_command(step, request, "xiaohongshu")

    assert command[:3] == ("opencli", "xiaohongshu", "note")
    assert "search" not in command


def test_single_ingest_orchestrates_provider_resolution_and_writes_markdown(tmp_path, monkeypatch):
    calls: list[tuple[str, object]] = []

    def fake_resolve_provider(source: str, source_hint: str | None = None):
        calls.append(("resolve_provider", (source, source_hint)))
        if source_hint == "generic_url":
            return type("Provider", (), {"id": "generic_url"})()
        return type("Provider", (), {"id": "weixin_article"})()

    def fake_provider_status(provider_id: str) -> str:
        calls.append(("provider_status", provider_id))
        return "enabled"

    def fake_build_execution_plan(provider_id: str):
        calls.append(("build_execution_plan", provider_id))
        return build_execution_plan(provider_id)

    def fake_executor(*, request, provider, execution_plan, step):
        calls.append(("executor", (request.source, provider.id, execution_plan.provider_id, step.kind)))
        return {
            "title": "Example title",
            "content": "Example content",
            "author": "Example author",
            "source_type": provider.id,
        }

    monkeypatch.setattr(ingest_module, "resolve_provider", fake_resolve_provider)
    monkeypatch.setattr(ingest_module, "provider_status", fake_provider_status)
    monkeypatch.setattr(ingest_module, "build_execution_plan", fake_build_execution_plan)
    monkeypatch.setattr(ingest_module, "default_executor", fake_executor)

    result = ingest_module.ingest_one(
        source="https://mp.weixin.qq.com/s/example",
        source_hint="weixin",
        context="context line",
        tags=["alpha"],
        output_root=tmp_path,
    )

    assert result.written.exists()
    assert result.written.name.endswith(".md")
    assert result.written.parent == tmp_path
    assert result.path == result.written
    assert result.name == result.written.name
    assert os.fspath(result) == os.fspath(result.written)
    assert result.provider.provider_id == "weixin_article"
    assert result.provider.status == "enabled"
    assert "Example content" in result.written.read_text()
    assert calls[0] == ("resolve_provider", ("https://mp.weixin.qq.com/s/example", "weixin"))
    assert calls[1] == ("build_execution_plan", "weixin_article")
    assert calls[2] == ("provider_status", "weixin_article")
    assert calls[3] == ("executor", ("https://mp.weixin.qq.com/s/example", "weixin_article", "weixin_article", "skill"))


def test_single_ingest_retries_fallback_step_when_primary_fails(tmp_path, monkeypatch):
    calls: list[tuple[str, object]] = []

    def fake_resolve_provider(source: str, source_hint: str | None = None):
        calls.append(("resolve_provider", (source, source_hint)))
        if source_hint == "generic_url":
            return type("Provider", (), {"id": "generic_url"})()
        return type("Provider", (), {"id": "weixin_article"})()

    def fake_provider_status(provider_id: str) -> str:
        calls.append(("provider_status", provider_id))
        return "disabled"

    def fake_build_execution_plan(provider_id: str):
        calls.append(("build_execution_plan", provider_id))
        return build_execution_plan(provider_id)

    def fake_executor(*, request, provider, execution_plan, step):
        calls.append(("executor", provider.id, execution_plan.provider_id, step.kind))
        if step.kind == "skill":
            raise RuntimeError("primary failed")
        return {
            "title": "Fallback title",
            "content": "Fallback content",
            "author": "Fallback author",
            "source_type": provider.id,
        }

    monkeypatch.setattr(ingest_module, "resolve_provider", fake_resolve_provider)
    monkeypatch.setattr(ingest_module, "provider_status", fake_provider_status)
    monkeypatch.setattr(ingest_module, "build_execution_plan", fake_build_execution_plan)
    monkeypatch.setattr(ingest_module, "default_executor", fake_executor)

    result = ingest_module.ingest_one(source="https://mp.weixin.qq.com/s/example", output_root=tmp_path)

    assert result.written.exists()
    assert calls[3] == ("executor", "weixin_article", "weixin_article", "skill")
    assert calls[4] == ("resolve_provider", ("https://mp.weixin.qq.com/s/example", "generic_url"))
    assert calls[5] == ("build_execution_plan", "generic_url")
    assert calls[6] == ("provider_status", "generic_url")
    assert calls[7] == ("executor", "generic_url", "generic_url", "cli")
    assert result.provider.provider_id == "generic_url"
    assert result.provider.payload["selected_step"]["kind"] == "cli"
    assert result.provider.payload["attempted_steps"][0]["provider_id"] == "weixin_article"
    assert result.provider.payload["attempted_steps"][0]["requested_step"]["kind"] == "skill"
    assert result.provider.payload["attempted_steps"][1]["provider_id"] == "generic_url"
    assert result.provider.payload["attempted_steps"][1]["executed_step"]["kind"] == "cli"


def test_mapping_input_parses_falsey_write_to_investrag(tmp_path, monkeypatch):
    seen: dict[str, object] = {}

    def fake_resolve_provider(source: str, source_hint: str | None = None):
        return type("Provider", (), {"id": "generic_url"})()

    def fake_provider_status(provider_id: str) -> str:
        return "enabled"

    def fake_build_execution_plan(provider_id: str):
        return build_execution_plan(provider_id)

    def fake_executor(*, request, provider, execution_plan, step):
        seen["write_to_investrag"] = request.write_to_investrag
        return {
            "title": "Mapping title",
            "content": "Mapping content",
            "author": "Mapping author",
            "source_type": provider.id,
        }

    monkeypatch.setattr(ingest_module, "resolve_provider", fake_resolve_provider)
    monkeypatch.setattr(ingest_module, "provider_status", fake_provider_status)
    monkeypatch.setattr(ingest_module, "build_execution_plan", fake_build_execution_plan)
    monkeypatch.setattr(ingest_module, "default_executor", fake_executor)

    result = ingest_module.ingest_one(
        {
            "source": "https://example.com/article",
            "write_to_investrag": "false",
        },
        output_root=tmp_path,
    )

    assert seen["write_to_investrag"] is False
    assert result.written.exists()


def test_single_ingest_all_candidates_fail_without_writing(tmp_path, monkeypatch):
    def fake_resolve_provider(source: str, source_hint: str | None = None):
        if source_hint == "generic_url":
            return type("Provider", (), {"id": "generic_url"})()
        return type("Provider", (), {"id": "weixin_article"})()

    def fake_provider_status(provider_id: str) -> str:
        return "enabled"

    def fake_build_execution_plan(provider_id: str):
        return build_execution_plan(provider_id)

    def fake_executor(*, request, provider, execution_plan, step):
        raise RuntimeError(f"{provider.id}:{step.kind}")

    monkeypatch.setattr(ingest_module, "resolve_provider", fake_resolve_provider)
    monkeypatch.setattr(ingest_module, "provider_status", fake_provider_status)
    monkeypatch.setattr(ingest_module, "build_execution_plan", fake_build_execution_plan)
    monkeypatch.setattr(ingest_module, "default_executor", fake_executor)

    with pytest.raises(RuntimeError, match="generic_url:cli"):
        ingest_module.ingest_one(source="https://mp.weixin.qq.com/s/example", output_root=tmp_path)

    assert not any(tmp_path.iterdir())


def test_ingest_request_defaults():
    req = IngestRequest(source="https://example.com")
    assert req.mode == "single"
    assert req.write_to_investrag is True
    assert req.source_hint is None


def test_provider_result_tracks_status():
    result = ProviderResult(provider_id="generic_url", status="enabled")
    assert result.provider_id == "generic_url"
    assert result.status == "enabled"


def test_default_mutable_fields_are_not_shared():
    req_one = IngestRequest(source="https://one.example")
    req_two = IngestRequest(source="https://two.example")
    req_one.tags.append("alpha")

    result_one = ProviderResult(provider_id="generic_url", status="enabled")
    result_two = ProviderResult(provider_id="generic_url", status="enabled")
    result_one.payload["key"] = "value"

    assert req_two.tags == []
    assert result_two.payload == {}
    assert req_one.tags is not req_two.tags
    assert result_one.payload is not result_two.payload


def test_weixin_execution_plan_prefers_skill():
    plan = build_execution_plan("weixin_article")
    assert plan.primary.kind == "skill"
    assert plan.primary.target == "weixin-article"


def test_generic_url_prefers_opencli_web_read():
    plan = build_execution_plan("generic_url")
    assert plan.primary.kind == "cli"
    assert plan.primary.command[:3] == ("opencli", "web", "read")
    assert plan.fallbacks[0].kind == "agent"
    assert plan.fallbacks[0].target == "browser"
    assert plan.fallbacks[1].command[:2] == ("summarize", "--extract")
    assert plan.fallbacks[2].kind == "skill"
    assert plan.fallbacks[2].target == "jina-reader"


def test_quality_gate_rejects_low_signal_generic_content():
    payload = {"content": "公告"}
    request = IngestRequest(source="https://news.10jqka.com.cn/item")
    step = build_execution_plan("generic_url").primary

    with pytest.raises(RuntimeError, match="low-signal marker"):
        ingest_module._validate_payload_quality(
            payload,
            provider_id="generic_url",
            source=request.source,
            step=step,
        )


def test_xueqiu_execution_plan_fallback_shapes():
    xueqiu = build_execution_plan("xueqiu_article")

    assert xueqiu.primary.kind == "skill"
    assert xueqiu.fallbacks[0].kind == "cli"
    assert xueqiu.fallbacks[1].kind == "provider"
    assert xueqiu.fallbacks[1].target == "generic_url"


def test_youtube_execution_plan_fallback_shapes():
    youtube = build_execution_plan("youtube")

    assert youtube.primary.kind == "skill"
    assert youtube.fallbacks[0].command[:3] == ("opencli", "youtube", "transcript")
    assert youtube.fallbacks[1].kind == "skill"
    assert youtube.fallbacks[1].target == "youtube-asr-local"
    assert youtube.fallbacks[2].command[:2] == ("summarize", "--extract")
    assert "--video-mode" in youtube.fallbacks[2].command
    assert "--youtube" in youtube.fallbacks[2].command
    assert youtube.fallbacks[3].kind == "provider"
    assert youtube.fallbacks[3].target == "generic_url"


def test_bilibili_execution_plan_fallback_shapes():
    bilibili = build_execution_plan("bilibili")

    assert bilibili.primary.kind == "cli"
    assert bilibili.fallbacks[0].command[:2] == ("you-get",)
    assert bilibili.fallbacks[1].command[:2] == ("yt-dlp",)
    assert bilibili.fallbacks[-1].target == "generic_url"


def test_douyin_execution_plan_fallback_shapes():
    douyin = build_execution_plan("douyin")

    assert douyin.primary.kind == "skill"
    assert douyin.primary.target == "douyin-parser"
    assert douyin.primary.wrapper == "douyin-skill-execution"
    assert douyin.fallbacks[0].command[:2] == ("opencli", "douyin")
    assert douyin.fallbacks[1].target == "generic_url"


def test_x_twitter_execution_plan_fallback_shapes():
    x_twitter = build_execution_plan("x_twitter")

    assert x_twitter.primary.kind == "cli"
    assert x_twitter.primary.command[:1] == ("bird",)
    assert x_twitter.fallbacks[0].command[:2] == ("opencli", "twitter")
    assert x_twitter.fallbacks[1].kind == "skill"
    assert x_twitter.fallbacks[2].command[:2] == ("summarize", "--extract")


def test_xiaohongshu_execution_plan_fallback_shapes():
    xiaohongshu = build_execution_plan("xiaohongshu")

    assert xiaohongshu.primary.command[:2] == ("opencli", "xiaohongshu")
    assert xiaohongshu.fallbacks[0].kind == "provider"
    assert xiaohongshu.fallbacks[0].target == "generic_url"


def test_bloomberg_execution_plan_fallback_shapes():
    bloomberg = build_execution_plan("bloomberg")

    assert bloomberg.primary.command[:3] == ("opencli", "bloomberg", "news")
    assert bloomberg.fallbacks[0].command[:2] == ("summarize", "--extract")


def test_rss_feed_execution_plan_shape():
    rss_feed = build_execution_plan("rss_feed")

    assert rss_feed.primary.command[:1] == ("blogwatcher-cli",)
    assert len(rss_feed.fallbacks) == 1
    assert rss_feed.fallbacks[0].kind == "provider"
    assert rss_feed.fallbacks[0].target == "generic_url"


def test_local_image_execution_plan_optional_followups():
    local_image = build_execution_plan("local_image")

    assert local_image.primary.kind == "skill"
    assert local_image.primary.target == "ocr-and-documents"
    assert local_image.fallbacks == ()
    assert local_image.optional_followups[0].kind == "cli"
    assert local_image.optional_followups[0].command[:1] == ("mmx",)
    assert local_image.optional_followups[0].optional is True
