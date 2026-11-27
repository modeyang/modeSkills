#!/usr/bin/env python3
"""Source-grounded business steps for the existing INVESTRAG harness.

A single social source may finish research intake with explicit no-promotion
and no-signal decisions. It never silently becomes verified knowledge.
"""
from __future__ import annotations

from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent / "v3"))
from finagent_monitor_v3.analysis.content import RISK_CUES, safe_source_url

KB_ROOT = Path(os.environ.get("FINAGENT_KB_ROOT") or os.environ.get("INVESTRAG_KB_ROOT", "")).expanduser().resolve()
RUN_DIR = Path(os.environ.get("INVESTRAG_RUN_DIR", "")).expanduser().resolve()
SOURCE_URI = Path(os.environ.get("INVESTRAG_SOURCE_URI", "")).expanduser().resolve()
STEP = os.environ.get("INVESTRAG_STEP_NAME", "")


def load_payload() -> dict[str, Any]:
    payload = json.loads(SOURCE_URI.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("signal"), dict):
        raise ValueError("workflow source must contain a signal object")
    return payload


def write_text(path: Path, content: str) -> Path:
    path = path.resolve()
    if not path.is_relative_to(KB_ROOT) and not path.is_relative_to(RUN_DIR):
        raise ValueError("artifact path escapes workflow roots")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return path
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        out.write(content)
    os.replace(temporary, path)
    return path


def frontmatter(fields: dict[str, Any]) -> str:
    return "---\n" + yaml.safe_dump(fields, allow_unicode=True, sort_keys=False) + "---\n"


def context(payload: dict[str, Any]) -> dict[str, Any]:
    signal = payload["signal"]
    assessment = (payload.get("analysis") or {}).get("assessment") or {}
    body = str(signal.get("full_text") or signal.get("canonical_text") or "")
    url = str(signal.get("source_url") or "")
    digest = hashlib.sha256(body.encode()).hexdigest()
    if (not signal.get("complete_source") or assessment.get("gate") != "accepted"
            or assessment.get("purpose") != "research" or assessment.get("policy_version") != 4):
        raise ValueError("source is not an eligible complete research body")
    if assessment.get("body_sha256") != digest or not body.strip():
        raise ValueError("research assessment does not match source body")
    if not safe_source_url(url):
        raise ValueError("research source URL missing")
    claims = assessment.get("claims") or []
    criteria = assessment.get("criteria") or {}
    if (not isinstance(criteria, dict) or set(criteria) != {"question", "evidence", "reasoning", "conditions"}
            or any(not isinstance(quote, str) or len(quote.strip()) < 8 or quote not in body for quote in criteria.values())
            or len(set(criteria.values())) < 3 or not RISK_CUES.search(str(criteria.get("conditions") or ""))):
        raise ValueError("research lacks distinct source-grounded evidence, reasoning or conditions")
    if not claims or any(not isinstance(item, dict) or not str(item.get("quote") or "").strip()
                         or item["quote"] not in body for item in claims):
        raise ValueError("research claims lack matching source quotations")
    key = hashlib.sha256(url.encode()).hexdigest()[:16] + "_" + digest[:12]
    return {"signal": signal, "assessment": assessment, "body": body, "url": url, "key": key,
            "raw": KB_ROOT / "01_sources/raw/finagent" / f"{key}.md",
            "extracted": KB_ROOT / "01_sources/extracted/finagent" / f"{key}.md",
            "index": KB_ROOT / "01_sources/source_index/finagent" / f"{key}.md"}


def _json_artifact(name: str, value: dict[str, Any]) -> Path:
    value = {"source_id": context(load_payload())["key"], **value}
    return write_text(RUN_DIR / f"finagent_{name}.json", json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def _read_artifact(name: str) -> dict[str, Any]:
    return json.loads((RUN_DIR / f"finagent_{name}.json").read_text(encoding="utf-8"))


def run_ingest(payload: dict[str, Any]) -> list[Path]:
    c = context(payload)
    fields = {"title": c["assessment"]["summary"][:100], "source_type": "report", "from_pool": "01_sources",
              "origin_path": str(c["raw"].relative_to(KB_ROOT)),
              "origin_url": c["url"], "author": c["signal"].get("author_username") or "unknown",
              "published_at": c["signal"].get("post_created_at") or "unknown", "body_sha256": c["assessment"]["body_sha256"],
              "status": "raw", "source_id": c["key"]}
    return [write_text(c["raw"], frontmatter(fields) + "\n" + c["body"] + "\n")]


def _cards() -> tuple[list[tuple[Path, dict[str, Any], str]], list[dict[str, Any]]]:
    cards, gaps = [], []
    for folder in ("companies", "themes"):
        root = KB_ROOT / "02_knowledge" / folder
        for path in sorted(root.glob("*.md")):
            if not path.resolve().is_relative_to(KB_ROOT):
                raise ValueError("knowledge card escapes KB root")
            text = path.read_text(encoding="utf-8")
            if not text.startswith("---\n") or "\n---" not in text[4:]:
                continue
            try:
                meta = yaml.safe_load(text.split("---", 2)[1])
            except yaml.YAMLError as exc:
                gaps.append({"path": str(path.relative_to(KB_ROOT)), "reason": "frontmatter_unreadable", "error": str(exc)})
                continue
            if isinstance(meta, dict):
                cards.append((path, meta, text))
    return cards, gaps


def run_verify(payload: dict[str, Any]) -> list[Path]:
    c = context(payload)
    matches, unresolved = [], []
    entities = list(c["assessment"].get("entities") or [])
    if not entities:
        raise ValueError("research entities are missing")
    cards, gaps = _cards()
    for gap in gaps:
        gap['raw_event_id'] = c['signal'].get('raw_event_id')
        gap['affected_entities'] = [entity for entity in entities if entity in Path(gap['path']).stem]
        gap['impact'] = 'identity_coverage_incomplete'
    for path, meta, text in cards:
        name = str(meta.get("name") or meta.get("stock_name") or meta.get("title") or "")
        code = str(meta.get("code") or meta.get("stock_code") or "").zfill(6)
        if not name or name not in c["body"]:
            continue
        if meta.get("type") == "company":
            if not re.fullmatch(r"\d{6}", code) or not path.name.startswith(code + "_") or name not in path.stem:
                continue
        matches.append({"name": name, "code": code if meta.get("type") == "company" else None,
                        "type": meta.get("type"), "path": str(path.relative_to(KB_ROOT)),
                        "identity_source_sha256": hashlib.sha256(text.encode()).hexdigest(),
                        "verification_scope": "existing_KB_identity_only", "business_verification": "not_verified"})
    matched_names = {item["name"] for item in matches}
    for entity in entities:
        if entity not in matched_names:
            unreadable = [gap["path"] for gap in gaps if entity in Path(gap["path"]).stem]
            unresolved.append({"name": entity, "tier": "T3", "reason": "引用不可读，未核实身份" if unreadable else "未在当前KB核实身份；不写正式标的，不推断代码", "unreadable_refs": unreadable})
    return [_json_artifact("verify", {"status": "success", "identity_matches": matches,
        "gaps": gaps, "unresolved": unresolved, "derived_tickers": {"T1": [m for m in matches if m["type"] == "company"],
        "T2": [], "T3": unresolved}, "t2_reason": "没有可独立核验的映射证据，不新增推断标的",
        "claim_verification": "unverified", "checked_at": date.today().isoformat()})]


def run_extract(payload: dict[str, Any]) -> list[Path]:
    c = context(payload)
    verified = _read_artifact("verify")
    source = str(c["raw"].relative_to(KB_ROOT))
    fields = {"title": c["assessment"]["summary"][:100], "date": str(c["signal"].get("post_created_at") or "")[:10],
              "type": "extracted", "rating": "B+", "source": source, "tags": c["assessment"].get("entities") or [],
              "derived_tickers": verified["derived_tickers"], "verification_status": "unverified"}
    body = "\n# 原作者研究观点\n\n" + c["assessment"]["summary"] + "\n\n## 可定位证据\n\n"
    for claim in c["assessment"]["claims"]:
        body += f"- 作者主张：{claim['claim']}\n  原文：{claim['quote']}\n"
    body += "\n## 适用条件与研究依据\n\n" + "\n".join(f"- {k}: {v}" for k, v in c["assessment"].get("criteria", {}).items())
    body += "\n\n## 升格边界\n\n单一来源的观点尚未独立核验；不作为已核实事实，不直接生成正式知识或Signal。\n"
    extracted = write_text(c["extracted"], frontmatter(fields) + body)
    companies = verified["derived_tickers"]["T1"]
    if len(companies) == 1:
        company = companies[0]
        folder = KB_ROOT / "01_sources/research/companies" / f"{company['name']}_{company['code']}"
    else:
        folder = KB_ROOT / "01_sources/research/themes"
    source_date = str(c["signal"].get("post_created_at") or "unknown")[:10]
    research = write_text(folder / f"{source_date}_研究_{c['key']}.md", frontmatter({
        "title": c["assessment"]["summary"][:100], "type": "research", "rating": "B+",
        "source_refs": [source, str(extracted.relative_to(KB_ROOT))], "verification_status": "unverified",
        "report_date": c["assessment"].get("report_date"), "origin_url": c["url"]}) + "\n" + body)
    index = write_text(c["index"], frontmatter({"title": fields["title"], "source_id": c["key"],
        "source_type": "report", "from_pool": "01_sources", "status": "extracted",
        "publish_time": c["signal"].get("post_created_at") or "unknown",
        "origin_url": c["url"], "origin_path": source, "extracted_path": str(extracted.relative_to(KB_ROOT)),
        "research_path": str(research.relative_to(KB_ROOT)), "related_cards": [m["path"] for m in verified["identity_matches"]],
        "workflow_status": "processing"}) + "\n# 研究来源索引\n")
    return [extracted, research, index]


def run_knowledge(payload: dict[str, Any]) -> list[Path]:
    c = context(payload)
    verified = _read_artifact("verify")
    decisions = []
    for match in verified["identity_matches"]:
        text = (KB_ROOT / match["path"]).read_text(encoding="utf-8")
        present = all(claim["quote"] in text for claim in c["assessment"]["claims"])
        decisions.append({"path": match["path"], "action": "no_change", "knowledge_effect": "duplicate" if present else "unverified_candidate",
                          "reason": "原文观点已覆盖" if present else "新主张缺少独立核验，保留研究层，不改写正式主档"})
    if not decisions:
        decisions.append({"action": "no_new_card", "reason": "只有单一来源，未满足新实体至少两个独立来源的准入条件"})
    return [_json_artifact("knowledge", {"status": "success", "decisions": decisions,
        "formal_promotion": False, "extracted_path": str(c["extracted"].relative_to(KB_ROOT))})]


def run_signal(payload: dict[str, Any]) -> list[Path]:
    context(payload)
    return [_json_artifact("signal", {"status": "success", "decision": "NO",
        "reason": "单一来源未完成事实交叉核验及正式知识升格，不创建Signal或交易指令"})]


def run_memory(payload: dict[str, Any]) -> list[Path]:
    context(payload)
    return [_json_artifact("memory", {"status": "success", "decision": "NO",
        "reason": "单一来源研究不直接创建chain/framework/thesis；保留研究层供后续多来源关联"})]


def run_log(payload: dict[str, Any]) -> list[Path]:
    c = context(payload)
    index = c["index"].read_text(encoding="utf-8").replace("workflow_status: processing", "workflow_status: source_processing_complete").replace("\nstatus: extracted\n", "\nstatus: reviewed\n")
    write_text(c["index"], index)
    marker = f"<!-- finagent:{c['key']} -->"
    path = KB_ROOT / "log.md"
    previous = path.read_text(encoding="utf-8") if path.exists() else "# INVESTRAG 日志\n"
    if marker not in previous:
        entry = f"{marker}\n## {date.today().isoformat()} FinAgent 精选研究\n\n- 来源：{c['url']}\n- 研究资格：B+（内容实质通过，非事实核验评级）\n- 原文：{c['raw'].relative_to(KB_ROOT)}\n- 抽取：{c['extracted'].relative_to(KB_ROOT)}\n- 去重：稳定来源与正文版本哈希；同版本幂等\n- KB比对：已执行；单一来源待核验，不升格主档\n- Signal：NO；Memory：NO\n\n"
        if previous.startswith("# ") and "\n" in previous:
            heading, rest = previous.split("\n", 1)
            previous = heading + "\n\n" + entry + rest.lstrip("\n")
        else:
            previous = entry + previous
        write_text(path, previous)
    return [path, c["index"], _json_artifact("log", {"status": "success", "source_processing_complete": True,
        "formal_promotion": False, "reason": "来源研究全流程已处理，正式知识和记忆升格分别未通过"})]


HANDLERS = {"ingest": run_ingest, "verify": run_verify, "extract": run_extract, "knowledge": run_knowledge,
            "signal": run_signal, "memory": run_memory, "log": run_log}


def validate_step(name: str, step: dict[str, Any], *, kb_root: Path, runtime_root: Path) -> None:
    """Check the business outcome, not merely a nonempty list of files."""
    kb_root, runtime_root = kb_root.resolve(), runtime_root.resolve()
    if step.get("status") != "success":
        raise ValueError(f"{name}: step is not successful")
    output = Path(str(step.get("output_ref") or "")).resolve()
    if not output.is_relative_to(runtime_root.resolve()):
        raise ValueError(f"{name}: output escapes runtime root")
    record = json.loads(output.read_text(encoding="utf-8"))
    paths = [Path(str(item)).resolve() for item in record.get("artifacts", [])]
    if record.get("mode") != "direct_business" or not paths:
        raise ValueError(f"{name}: not a business outcome")
    for path in paths:
        if not any(path.is_relative_to(root.resolve()) for root in (kb_root, runtime_root)) or not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"{name}: missing or out-of-root artifact")
    expected_source = context(json.loads(Path(str(step.get("input_ref") or "")).read_text(encoding="utf-8")))["key"]
    if name == "ingest":
        raw = next((path for path in paths if path.is_relative_to(kb_root / "01_sources/raw/finagent")), None)
        text = raw.read_text(encoding="utf-8") if raw else ""
        match = re.fullmatch(r"---\n(.*?)\n---\n\n(.*)\n", text, re.S)
        meta = yaml.safe_load(match[1]) if match else {}
        if not match or not isinstance(meta, dict) or meta.get("source_id") != expected_source or meta.get("body_sha256") != hashlib.sha256(match[2].encode()).hexdigest() or not meta.get("origin_url"):
            raise ValueError("ingest: original body/hash/provenance is invalid")
    elif name == "extract":
        extracted = next((path for path in paths if path.is_relative_to(kb_root / "01_sources/extracted/finagent")), None)
        index = next((path for path in paths if path.is_relative_to(kb_root / "01_sources/source_index/finagent")), None)
        if extracted is None or index is None or "原作者研究观点" not in extracted.read_text(encoding="utf-8"):
            raise ValueError("extract: research extraction/index is missing")
        meta = yaml.safe_load(index.read_text(encoding="utf-8").split("---", 2)[1])
        if meta.get("source_id") != expected_source or meta.get("source_type") != "report" or meta.get("from_pool") != "01_sources":
            raise ValueError("extract: source registry identity/schema is invalid")
        for key in ("origin_path", "extracted_path", "research_path"):
            target = (kb_root / str(meta.get(key) or "")).resolve()
            if not target.is_relative_to(kb_root) or expected_source not in target.stem or not target.is_file() or target.stat().st_size == 0:
                raise ValueError(f"extract: {key} is invalid")
    else:
        artifact = next((path for path in paths if path.name == f"finagent_{name}.json"), None)
        value = json.loads(artifact.read_text(encoding="utf-8")) if artifact else {}
        if value.get("status") != "success" or value.get("source_id") != expected_source:
            raise ValueError(f"{name}: business decision is missing")
        if name == "verify":
            if not isinstance(value.get("unresolved"), list) or not isinstance(value.get("identity_matches"), list) or set(value.get("derived_tickers") or {}) != {"T1", "T2", "T3"}:
                raise ValueError("verify: entity decisions are missing")
            for identity in value["identity_matches"]:
                card = (kb_root / identity["path"]).resolve()
                if not card.is_relative_to(kb_root) or not card.is_file() or hashlib.sha256(card.read_bytes()).hexdigest() != identity.get("identity_source_sha256"):
                    raise ValueError("verify: KB identity source changed or is unavailable")
        elif name == "knowledge":
            if value.get("formal_promotion") is not False or not value.get("decisions") or any(not item.get("reason") for item in value["decisions"]):
                raise ValueError("knowledge: promotion decision lacks reasons")
        elif name in {"signal", "memory"}:
            if value.get("decision") != "NO" or not value.get("reason"):
                raise ValueError(f"{name}: single-source decision is invalid")
        elif name == "log":
            if value.get("source_processing_complete") is not True or value.get("formal_promotion") is not False:
                raise ValueError("log: completion boundaries are missing")
            log_path = kb_root / "log.md"
            if log_path not in paths or f"<!-- finagent:{expected_source} -->" not in log_path.read_text(encoding="utf-8"):
                raise ValueError("log: actual source log is missing")


def main() -> int:
    artifacts = HANDLERS[STEP](load_payload())
    print(json.dumps({"status": "success", "artifacts": [str(path) for path in artifacts]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
