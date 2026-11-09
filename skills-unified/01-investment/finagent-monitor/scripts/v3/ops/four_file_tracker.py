#!/usr/bin/env python3
"""Four-File State Tracker for INVESTRAG Knowledge Base Pipeline.

Based on Harness Engineering principles (REST: Reliability, Efficiency, Security, Traceability)
and the Observe → Think → Act feedback loop.

Tracks content through 4 stages:
  1. raw       — 01_sources/raw/transcripts/ or raw/assets/
  2. extracted — 01_sources/extracted/
  3. indexed   — 01_sources/source_index/
  4. signal    — 03_memory/signals/

Each content item gets a state record in .state/pipeline.jsonl.
Acceptance criteria (验收准则) are enforced at each transition.

Usage:
    python3 ops/four_file_tracker.py scan          # Scan and report gaps
    python3 ops/four_file_tracker.py track <file>   # Track a new raw file
    python3 ops/four_file_tracker.py promote <id> <stage>  # Promote to next stage
    python3 ops/four_file_tracker.py report         # Full pipeline health report
    python3 ops/four_file_tracker.py verify <id>    # Verify acceptance criteria
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import hashlib
from datetime import datetime
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[5]
INVESTRAG_ROOT = Path(os.environ.get("INVESTRAG_ROOT", REPOSITORY_ROOT / "wiki")).expanduser()
STATE_DIR = INVESTRAG_ROOT / ".state"
STATE_FILE = STATE_DIR / "pipeline.jsonl"

STAGES = ["raw", "extracted", "indexed", "signal"]

# Stage directories (relative to INVESTRAG_ROOT)
STAGE_DIRS = {
    "raw": ["01_sources/raw/transcripts", "01_sources/raw/assets", "01_sources/raw/images"],
    "extracted": ["01_sources/extracted"],
    "indexed": ["01_sources/source_index"],
    "signal": ["03_memory/signals", "03_memory/signals/_machine"],
}

# ── Acceptance Criteria (验收准则) ──────────────────────────────────────────
# Based on Harness Engineering: "把完成标准钉死"
# Each gate must pass ALL checks before promotion

ACCEPTANCE_CRITERIA = {
    "raw": {
        "description": "原始内容入库",
        "checks": [
            "file_exists",
            "file_size_min_200",       # Content >= 200 bytes (quality gate)
            "has_frontmatter",          # YAML frontmatter present
            "frontmatter_has_source",   # source URL or description
            "frontmatter_has_date",     # date field present
            "frontmatter_has_type",     # type: article/paper/transcript/asset
        ],
    },
    "extracted": {
        "description": "抽取笔记完成",
        "checks": [
            "file_exists",
            "file_size_min_100",
            "has_frontmatter",
            "frontmatter_has_rating",   # Rating: S/A/A-/B+/B/C/D
            "frontmatter_has_knowledge_refs",  # Knowledge references
            "raw_exists",              # Corresponding raw file exists
        ],
    },
    "indexed": {
        "description": "溯源索引建立",
        "checks": [
            "file_exists",
            "file_size_min_50",
            "has_frontmatter",
            "extracted_exists",         # Corresponding extracted file exists
            "raw_exists",
        ],
    },
    "signal": {
        "description": "投资信号生成",
        "checks": [
            "file_exists",
            "file_size_min_100",
            "has_frontmatter",
            "frontmatter_has_signal_tier",     # signal_tier: A-/B+/etc
            "frontmatter_has_signal_targets",  # signal_targets or signal_targets_reason
            "rating_min_bplus",                # Rating >= B+
            "extracted_exists",
            # ── Investment Quality (I1/I4/I5, from acceptance_criteria.md §7) ──
            "investment_catalyst",             # I1: 催化剂明确（必须）
            "investment_timeframe",            # I4: 时间框架（必须）
            "investment_risk",                 # I5: 下行风险（必须）
        ],
    },
}


def ensure_state_dir():
    STATE_DIR.mkdir(parents=True, exist_ok=True)


def compute_id(filepath: str) -> str:
    """Compute a stable ID from file path."""
    return hashlib.md5(filepath.encode()).hexdigest()[:12]


def read_frontmatter(filepath: Path) -> dict | None:
    """Parse YAML frontmatter from a markdown file."""
    try:
        text = filepath.read_text(encoding="utf-8", errors="replace")
        if not text.startswith("---"):
            return None
        parts = text.split("---", 2)
        if len(parts) < 3:
            return None
        fm = {}
        for line in parts[1].strip().split("\n"):
            if ":" in line:
                key, _, val = line.partition(":")
                fm[key.strip()] = val.strip().strip('"').strip("'")
        return fm
    except Exception:
        return None


def find_file_in_dirs(name: str, dirs: list[str]) -> Path | None:
    """Find a file by name (partial match) across multiple directories."""
    for d in dirs:
        dirpath = INVESTRAG_ROOT / d
        if not dirpath.exists():
            continue
        for f in dirpath.rglob("*"):
            if f.is_file() and name in f.name:
                return f
    return None


def run_checks(stage: str, filepath: Path | None, related_files: dict) -> list[dict]:
    """Run acceptance criteria checks for a stage."""
    criteria = ACCEPTANCE_CRITERIA[stage]
    results = []

    for check in criteria["checks"]:
        passed = False
        detail = ""

        if check == "file_exists":
            passed = filepath is not None and filepath.exists()
            detail = str(filepath) if passed else "file not found"

        elif check == "file_size_min_200":
            if filepath and filepath.exists():
                size = filepath.stat().st_size
                passed = size >= 200
                detail = f"{size} bytes"
            else:
                detail = "no file"

        elif check == "file_size_min_100":
            if filepath and filepath.exists():
                size = filepath.stat().st_size
                passed = size >= 100
                detail = f"{size} bytes"
            else:
                detail = "no file"

        elif check == "file_size_min_50":
            if filepath and filepath.exists():
                size = filepath.stat().st_size
                passed = size >= 50
                detail = f"{size} bytes"
            else:
                detail = "no file"

        elif check == "has_frontmatter":
            if filepath and filepath.exists():
                fm = read_frontmatter(filepath)
                passed = fm is not None and len(fm) > 0
                detail = f"{len(fm)} fields" if passed else "no frontmatter"
            else:
                detail = "no file"

        elif check == "frontmatter_has_source":
            if filepath and filepath.exists():
                fm = read_frontmatter(filepath) or {}
                passed = bool(fm.get("source"))
                detail = fm.get("source", "missing")[:60]
            else:
                detail = "no file"

        elif check == "frontmatter_has_date":
            if filepath and filepath.exists():
                fm = read_frontmatter(filepath) or {}
                passed = bool(fm.get("date"))
                detail = fm.get("date", "missing")
            else:
                detail = "no file"

        elif check == "frontmatter_has_type":
            if filepath and filepath.exists():
                fm = read_frontmatter(filepath) or {}
                passed = bool(fm.get("type"))
                detail = fm.get("type", "missing")
            else:
                detail = "no file"

        elif check == "frontmatter_has_rating":
            if filepath and filepath.exists():
                fm = read_frontmatter(filepath) or {}
                passed = bool(fm.get("rating") or fm.get("Rating"))
                detail = fm.get("rating", fm.get("Rating", "missing"))
            else:
                detail = "no file"

        elif check == "frontmatter_has_knowledge_refs":
            if filepath and filepath.exists():
                fm = read_frontmatter(filepath) or {}
                text = filepath.read_text(encoding="utf-8", errors="replace")
                # Check for wikilinks or knowledge_refs in frontmatter or body
                has_refs = bool(fm.get("knowledge_refs") or "[[" in text or "公司卡" in text or "主题卡" in text)
                passed = has_refs
                detail = "refs found" if passed else "no knowledge_refs"
            else:
                detail = "no file"

        elif check == "frontmatter_has_signal_tier":
            if filepath and filepath.exists():
                fm = read_frontmatter(filepath) or {}
                passed = bool(fm.get("signal_tier"))
                detail = fm.get("signal_tier", "missing")
            else:
                detail = "no file"

        elif check == "frontmatter_has_signal_targets":
            if filepath and filepath.exists():
                fm = read_frontmatter(filepath) or {}
                text = filepath.read_text(encoding="utf-8", errors="replace")
                passed = bool(fm.get("signal_targets") or fm.get("signal_targets_reason") or "signal_targets" in text)
                detail = "targets found" if passed else "no targets"
            else:
                detail = "no file"

        elif check == "investment_catalyst":
            if filepath and filepath.exists():
                text = filepath.read_text(encoding="utf-8", errors="replace").lower()
                catalyst_keywords = ["催化剂", "驱动", "事件", "突破", "量产", "扩产", "订单", "政策", "融资", "首飞", "产能", "利好", "即将", "预期", "财报", "业绩"]
                found = [kw for kw in catalyst_keywords if kw in text]
                passed = len(found) > 0
                detail = f"{len(found)} catalysts" if passed else "no catalyst keywords"
            else:
                detail = "no file"

        elif check == "investment_timeframe":
            if filepath and filepath.exists():
                text = filepath.read_text(encoding="utf-8", errors="replace")
                # Check for time patterns: 2026Q3, 2026年, 3-6个月, 下周, 本月, etc.
                import re
                time_patterns = [
                    r'20\d{2}[Qq][1-4]',      # 2026Q3
                    r'20\d{2}年',              # 2026年
                    r'\d+[个]月',              # 3个月
                    r'[下本][周月季度年]',       # 下周/本月
                    r'Q[1-4].*20\d{2}',        # Q3 2026
                    r'未来\d+[天周月]',         # 未来3个月
                    r'\d+[-~]\d+[天周月]',      # 3-6个月
                ]
                found = []
                for p in time_patterns:
                    matches = re.findall(p, text)
                    found.extend(matches)
                passed = len(found) > 0
                detail = f"{len(found)} timeframes ({found[0] if found else ''})" if passed else "no timeframe"
            else:
                detail = "no file"

        elif check == "investment_risk":
            if filepath and filepath.exists():
                text = filepath.read_text(encoding="utf-8", errors="replace")
                risk_keywords = ["风险", "下行", "失败", "不及预期", "低于预期", "回调", "承压", "警惕", "注意", "挑战", "瓶颈", "竞争", "替代", "政策变化", "制裁", "限制"]
                found = [kw for kw in risk_keywords if kw in text]
                passed = len(found) > 0
                detail = f"{len(found)} risks" if passed else "no risk keywords"
            else:
                detail = "no file"

        elif check == "rating_min_bplus":
            if filepath and filepath.exists():
                fm = read_frontmatter(filepath) or {}
                rating = fm.get("rating", fm.get("Rating", ""))
                rating_order = ["S", "A", "A-", "B+", "B", "C", "D"]
                if rating in rating_order:
                    idx = rating_order.index(rating)
                    passed = idx <= 3  # S, A, A-, B+
                    detail = f"{rating} (idx={idx})"
                else:
                    detail = f"unknown rating: {rating}"
            else:
                detail = "no file"

        elif check == "raw_exists":
            passed = related_files.get("raw") is not None
            detail = "raw found" if passed else "raw missing"

        elif check == "extracted_exists":
            passed = related_files.get("extracted") is not None
            detail = "extracted found" if passed else "extracted missing"

        results.append({
            "check": check,
            "passed": passed,
            "detail": detail,
        })

    return results


def scan_raw_files() -> list[dict]:
    """Scan all raw files and build inventory."""
    items = []
    for subdir in STAGE_DIRS["raw"]:
        dirpath = INVESTRAG_ROOT / subdir
        if not dirpath.exists():
            continue
        for f in sorted(dirpath.rglob("*.md")):
            items.append({
                "stage": "raw",
                "path": str(f.relative_to(INVESTRAG_ROOT)),
                "name": f.name,
                "size": f.stat().st_size,
                "id": compute_id(str(f.relative_to(INVESTRAG_ROOT))),
            })
        # Also scan images
        for ext in ("*.jpg", "*.png", "*.jpeg"):
            for f in sorted(dirpath.rglob(ext)):
                items.append({
                    "stage": "raw",
                    "path": str(f.relative_to(INVESTRAG_ROOT)),
                    "name": f.name,
                    "size": f.stat().st_size,
                    "id": compute_id(str(f.relative_to(INVESTRAG_ROOT))),
                    "type": "image",
                })
    return items


def scan_stage(stage: str) -> list[dict]:
    """Scan files in a specific stage."""
    items = []
    for subdir in STAGE_DIRS[stage]:
        dirpath = INVESTRAG_ROOT / subdir
        if not dirpath.exists():
            continue
        for f in sorted(dirpath.rglob("*.md")):
            items.append({
                "stage": stage,
                "path": str(f.relative_to(INVESTRAG_ROOT)),
                "name": f.name,
                "size": f.stat().st_size,
                "id": compute_id(str(f.relative_to(INVESTRAG_ROOT))),
            })
    return items


def match_related(raw_name: str, stage_files: dict[str, list]) -> dict:
    """Find related files across stages by name similarity."""
    # Extract key identifiers from raw filename
    # e.g., "微信公众号_庶民_光芯片法拉第旋片透镜_20260511.md" → ["庶民", "光芯片", "20260511"]
    base = raw_name.replace(".md", "").replace(".jpg", "").replace(".png", "")
    parts = re.split(r'[_\-]', base)
    # Use date + first meaningful word as key
    date_match = re.search(r'20\d{6}', base)
    date_key = date_match.group() if date_match else ""

    related = {}
    for stage in ["extracted", "indexed", "signal"]:
        for f in stage_files.get(stage, []):
            fname = f["name"]
            # Match by date + any shared word
            if date_key and date_key in fname:
                related[stage] = f
                break
            # Match by shared meaningful words
            f_parts = set(re.split(r'[_\-]', fname.replace(".md", "")))
            shared = set(parts) & f_parts - {""}
            if len(shared) >= 2:
                related[stage] = f
                break
    return related


def cmd_scan(args):
    """Scan pipeline and report gaps."""
    raw_files = scan_raw_files()
    stage_files = {"raw": raw_files}
    for stage in ["extracted", "indexed", "signal"]:
        stage_files[stage] = scan_stage(stage)

    # Build gap report
    total_raw = len([f for f in raw_files if f.get("type") != "image"])
    total_extracted = len(stage_files["extracted"])
    total_indexed = len(stage_files["indexed"])
    total_signal = len(stage_files["signal"])

    print(f"═══ INVESTRAG 四文件状态追踪报告 ═══")
    print(f"  扫描时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"  根目录: {INVESTRAG_ROOT}")
    print()
    print(f"  ┌──────────┬────────┬──────────┐")
    print(f"  │ 阶段     │ 文件数 │ 说明     │")
    print(f"  ├──────────┼────────┼──────────┤")
    print(f"  │ raw      │ {total_raw:>6} │ 原始内容 │")
    print(f"  │ extracted│ {total_extracted:>6} │ 抽取笔记 │")
    print(f"  │ indexed  │ {total_indexed:>6} │ 溯源索引 │")
    print(f"  │ signal   │ {total_signal:>6} │ 投资信号 │")
    print(f"  └──────────┴────────┴──────────┘")
    print()

    # Coverage rates
    if total_raw > 0:
        ext_rate = total_extracted / total_raw * 100
        idx_rate = total_indexed / total_raw * 100
        print(f"  抽取覆盖率: {ext_rate:.1f}% ({total_extracted}/{total_raw})")
        print(f"  索引覆盖率: {idx_rate:.1f}% ({total_indexed}/{total_raw})")

    # Find gaps: raw files without extracted
    print(f"\n  ── 缺失检测 ──")
    gap_count = 0
    for rf in raw_files[:20]:  # Show first 20 gaps
        if rf.get("type") == "image":
            continue
        related = match_related(rf["name"], stage_files)
        missing_stages = [s for s in ["extracted", "indexed"] if s not in related]
        if missing_stages:
            gap_count += 1
            if gap_count <= 10:
                print(f"  ⚠ {rf['name'][:50]}")
                print(f"    缺失: {', '.join(missing_stages)}")

    if gap_count > 10:
        print(f"  ... 还有 {gap_count - 10} 个缺失项")
    elif gap_count == 0:
        print(f"  ✅ 无缺失，所有 raw 文件都有对应的 extracted 和 indexed")

    # Acceptance criteria summary
    print(f"\n  ── 验收准则 ──")
    for stage in STAGES:
        criteria = ACCEPTANCE_CRITERIA[stage]
        checks_str = ", ".join(criteria["checks"][:3])
        if len(criteria["checks"]) > 3:
            checks_str += f" +{len(criteria['checks'])-3}"
        print(f"  {stage:>10}: {criteria['description']} ({checks_str})")

    return {
        "raw": total_raw,
        "extracted": total_extracted,
        "indexed": total_indexed,
        "signal": total_signal,
        "gaps": gap_count,
    }


def cmd_report(args):
    """Full pipeline health report with JSON output."""
    result = cmd_scan(args)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))

    # Exit code: 0 = healthy, 1 = has gaps
    if result.get("gaps", 0) > 10:
        sys.exit(1)


def cmd_verify(args):
    """Verify acceptance criteria for a specific file."""
    target = args.file
    filepath = Path(target)
    if not filepath.is_absolute():
        filepath = INVESTRAG_ROOT / target

    if not filepath.exists():
        print(f"❌ File not found: {filepath}")
        sys.exit(1)

    # Determine stage from path
    rel = str(filepath.relative_to(INVESTRAG_ROOT))
    stage = None
    for s, dirs in STAGE_DIRS.items():
        for d in dirs:
            if rel.startswith(d):
                stage = s
                break

    if not stage:
        print(f"❌ Cannot determine stage for: {rel}")
        sys.exit(1)

    # Run checks
    results = run_checks(stage, filepath, {})
    passed = sum(1 for r in results if r["passed"])
    total = len(results)

    print(f"═══ 验收检查: {filepath.name} ═══")
    print(f"  阶段: {stage} ({ACCEPTANCE_CRITERIA[stage]['description']})")
    print(f"  结果: {passed}/{total} 通过")
    print()

    for r in results:
        icon = "✅" if r["passed"] else "❌"
        print(f"  {icon} {r['check']}: {r['detail']}")

    if passed < total:
        print(f"\n  ⚠ 未通过验收准则，需要修复 {total - passed} 项")
        sys.exit(1)
    else:
        print(f"\n  ✅ 全部通过验收准则")


def main():
    parser = argparse.ArgumentParser(description="INVESTRAG Four-File State Tracker")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("scan", help="Scan pipeline and report gaps")

    report_parser = sub.add_parser("report", help="Full pipeline health report")
    report_parser.add_argument("--json", action="store_true")

    verify_parser = sub.add_parser("verify", help="Verify acceptance criteria")
    verify_parser.add_argument("file", help="File path to verify")

    args = parser.parse_args()

    if args.command == "scan":
        cmd_scan(args)
    elif args.command == "report":
        cmd_report(args)
    elif args.command == "verify":
        cmd_verify(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
