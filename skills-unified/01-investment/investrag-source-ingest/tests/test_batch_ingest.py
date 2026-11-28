from pathlib import Path

import pytest

from investrag_source_ingest_executors import build_execution_plan
from investrag_source_ingest_models import ProviderResult
from scripts import ingest as ingest_module


def _make_single_result(path: Path, provider_id: str = "generic_url"):
    path.write_text("example", encoding="utf-8")
    return ingest_module.SingleIngestResult(
        written=path,
        provider=ProviderResult(provider_id=provider_id, status="enabled"),
        execution_plan=build_execution_plan(provider_id),
    )


def test_ingest_many_writes_one_file_per_source(tmp_path, monkeypatch):
    seen: list[str] = []

    def fake_ingest_one(*, source, output_root=None, **kwargs):
        assert output_root == tmp_path
        seen.append(source)
        return _make_single_result(Path(output_root) / f"item-{len(seen)}.md")

    monkeypatch.setattr(ingest_module, "ingest_one", fake_ingest_one)

    results = ingest_module.ingest_many(
        sources=["https://example.com/one", "https://example.com/two"],
        output_root=tmp_path,
    )

    assert seen == ["https://example.com/one", "https://example.com/two"]
    assert len(results) == 2
    assert all(item.success for item in results)
    assert all(item.path is not None and item.path.exists() for item in results)


def test_ingest_many_continues_after_failure_when_fail_fast_false(tmp_path, monkeypatch):
    calls: list[str] = []

    def fake_ingest_one(*, source, output_root=None, **kwargs):
        calls.append(source)
        if source == "bad":
            raise RuntimeError("boom")
        return _make_single_result(Path(output_root) / f"item-{len(calls)}.md")

    monkeypatch.setattr(ingest_module, "ingest_one", fake_ingest_one)

    results = ingest_module.ingest_many(
        sources=["good-1", "bad", "good-2"],
        output_root=tmp_path,
        fail_fast=False,
    )

    assert calls == ["good-1", "bad", "good-2"]
    assert len(results) == 3
    assert [item.success for item in results] == [True, False, True]
    assert results[1].error is not None
    assert results[1].path is None
    assert results[2].path is not None and results[2].path.exists()


def test_ingest_many_fail_fast_stops_at_first_failure(tmp_path, monkeypatch):
    calls: list[str] = []

    def fake_ingest_one(*, source, output_root=None, **kwargs):
        calls.append(source)
        if source == "bad":
            raise RuntimeError("boom")
        return _make_single_result(Path(output_root) / f"item-{len(calls)}.md")

    monkeypatch.setattr(ingest_module, "ingest_one", fake_ingest_one)

    with pytest.raises(RuntimeError, match="boom"):
        ingest_module.ingest_many(
            sources=["good-1", "bad", "good-2"],
            output_root=tmp_path,
            fail_fast=True,
        )

    assert calls == ["good-1", "bad"]


def test_ingest_one_uses_unique_filename_when_source_repeats(tmp_path, monkeypatch):
    def fake_resolve_provider(source: str, source_hint: str | None = None):
        return type("Provider", (), {"id": "generic_url"})()

    def fake_provider_status(provider_id: str) -> str:
        return "enabled"

    def fake_build_execution_plan(provider_id: str):
        return build_execution_plan(provider_id)

    def fake_executor(*, request, provider, execution_plan, step):
        return {
            "title": "Repeated title",
            "content": "Repeated content",
            "author": "Example author",
            "source_type": provider.id,
        }

    monkeypatch.setattr(ingest_module, "resolve_provider", fake_resolve_provider)
    monkeypatch.setattr(ingest_module, "provider_status", fake_provider_status)
    monkeypatch.setattr(ingest_module, "build_execution_plan", fake_build_execution_plan)
    monkeypatch.setattr(ingest_module, "default_executor", fake_executor)

    first = ingest_module.ingest_one(source="https://example.com/repeated", output_root=tmp_path)
    second = ingest_module.ingest_one(source="https://example.com/repeated", output_root=tmp_path)

    assert first.path.exists()
    assert second.path.exists()
    assert first.path != second.path
    assert first.path.name == "generic-url-https-example-com-repeated.md"
    assert second.path.name == "generic-url-https-example-com-repeated-2.md"


def test_ingest_one_uses_provider_title_for_whitespace_context(tmp_path, monkeypatch):
    def fake_resolve_provider(source: str, source_hint: str | None = None):
        return type("Provider", (), {"id": "generic_url"})()

    def fake_provider_status(provider_id: str) -> str:
        return "enabled"

    def fake_build_execution_plan(provider_id: str):
        return build_execution_plan(provider_id)

    def fake_executor(*, request, provider, execution_plan, step):
        return {
            "content": "Blank context content",
            "author": "Example author",
            "source_type": provider.id,
        }

    monkeypatch.setattr(ingest_module, "resolve_provider", fake_resolve_provider)
    monkeypatch.setattr(ingest_module, "provider_status", fake_provider_status)
    monkeypatch.setattr(ingest_module, "build_execution_plan", fake_build_execution_plan)
    monkeypatch.setattr(ingest_module, "default_executor", fake_executor)

    result = ingest_module.ingest_one(
        source="https://example.com/blank-context",
        context="   \n\t  ",
        output_root=tmp_path,
    )

    assert result.path.exists()
    assert "Generic Url" in result.path.read_text()


def test_ingest_one_mapping_source_hint_falls_back_to_argument(tmp_path, monkeypatch):
    seen: dict[str, object] = {}

    def fake_resolve_provider(source: str, source_hint: str | None = None):
        seen["source_hint"] = source_hint
        return type("Provider", (), {"id": "generic_url"})()

    def fake_provider_status(provider_id: str) -> str:
        return "enabled"

    def fake_build_execution_plan(provider_id: str):
        return build_execution_plan(provider_id)

    def fake_executor(*, request, provider, execution_plan, step):
        return {
            "title": "Hint title",
            "content": "Hint content",
            "author": "Example author",
            "source_type": provider.id,
        }

    monkeypatch.setattr(ingest_module, "resolve_provider", fake_resolve_provider)
    monkeypatch.setattr(ingest_module, "provider_status", fake_provider_status)
    monkeypatch.setattr(ingest_module, "build_execution_plan", fake_build_execution_plan)
    monkeypatch.setattr(ingest_module, "default_executor", fake_executor)

    result = ingest_module.ingest_one(
        {"source": "https://example.com/mapping"},
        source_hint="weixin",
        output_root=tmp_path,
    )

    assert seen["source_hint"] == "weixin"
    assert result.path.exists()
