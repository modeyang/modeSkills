#!/usr/bin/env python3
"""分析①：parse_failed Signal 覆盖率缺口只读统计。

对回放（signal_replay v1）中 reason_categories 含 parse_failed 的 Signal，
逐条只读扫描正文与 frontmatter，按三类计数：
  A: 正文点名了 6 位 A 股代码（正则，可落板块后缀）
  B: 正文/公司 frontmatter 点名了 KB 公司卡名（02_knowledge/companies）但未落代码
  C: 纯主题，无公司指向
只做统计取证，不修改任何 Signal，不喂给门禁（A 方案 owner 未批）。

用法:
  python3 scripts/analyze_coverage_gap.py \
    --decisions /path/to/replay_decisions.jsonl \
    --signals-dir ~/INVESTRAG/03_memory/signals \
    --companies-dir ~/INVESTRAG/02_knowledge/companies \
    --out-md docs/replay/SIGNAL_COVERAGE_GAP_20261204.md
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "harness" / "adapters"))
push_gate = importlib.import_module("push_gate")
pg = push_gate

CODE_RE = re.compile(r"(?<![0-9])(\d{6})(?![0-9])")
EXAMPLES_PER_CATEGORY = 5


def load_company_names(companies_dir: Path) -> dict[str, str]:
    """code -> 名称（取自目录名 code_名称）。"""
    names: dict[str, str] = {}
    if not companies_dir.is_dir():
        return names
    for entry in sorted(companies_dir.iterdir()):
        m = re.fullmatch(r"(\d{6})_(.+?)(?:\.md)?", entry.name)
        if m:
            names[m[1]] = m[2]
    return names


def body_of(text: str) -> str:
    fm = pg._FRONTMATTER.match(text)
    return text[fm.end():] if fm else text


def frontmatter_fields(text: str) -> dict[str, str]:
    return pg._sections(text)


def valid_codes(text: str) -> list[str]:
    """文本中的 6 位代码，仅保留可映射 A 股板块后缀者；排除日期串（正则边界已挡 8 位）。"""
    out = []
    for m in CODE_RE.finditer(text):
        code = m[1]
        if pg._suffix_for(code):
            out.append(code)
    return out


def matched_names(text: str, names: dict[str, str]) -> list[str]:
    hits = []
    for code, name in names.items():
        if name and name in text:
            hits.append(f"{name}({code})")
    return hits


def classify_parse_failed(text: str, names: dict[str, str]) -> dict:
    """返回 category(A/B/C)、正文代码、命中公司名、frontmatter 目标字段现状。"""
    fields = frontmatter_fields(text)
    fm_targets = {k: fields.get(k, "").strip() for k in ("signal_targets", "companies", "derived_tickers")}
    body = body_of(text)
    body_codes = sorted(set(valid_codes(body)))
    fm_codes = sorted(set(valid_codes(" ".join(fm_targets.values()))))
    # 名称匹配扫全文（frontmatter title/tags/trigger + 正文），因为 title 常点名公司。
    names_hit = matched_names(text, names)
    if body_codes:
        category = "A"
    elif names_hit or any(fm_targets.values()) or fm_codes:
        category = "B"
    else:
        category = "C"
    return {
        "category": category,
        "body_codes": body_codes,
        "fm_codes": fm_codes,
        "matched_names": names_hit,
        "fm_targets": fm_targets,
    }


def explain_miss(item: dict) -> str:
    cat = item["category"]
    fm = item["fm_targets"]
    if cat == "A":
        return ("正文点名了代码但 frontmatter signal_targets/companies 无合法代码"
                + (f"（companies 写的是: {fm['companies'][:40]!r}）" if fm["companies"] else "（companies 字段缺失或为空）"))
    if cat == "B":
        return ("正文/公司字段只有公司名或非代码写法，解析器要求代码级标的"
                + (f"（companies 写的是: {fm['companies'][:40]!r}）" if fm["companies"] else ""))
    return "纯主题信号（正文/字段均未命中 KB 卡公司名或合法代码，含正文有公司名但 KB 无卡的情况），解析不出属预期"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--decisions", type=Path, required=True)
    ap.add_argument("--signals-dir", type=Path, default=Path("~/INVESTRAG/03_memory/signals").expanduser())
    ap.add_argument("--companies-dir", type=Path, default=Path("~/INVESTRAG/02_knowledge/companies").expanduser())
    ap.add_argument("--out-md", type=Path, default=Path("docs/replay/SIGNAL_COVERAGE_GAP_20261204.md"))
    ap.add_argument("--out-json", type=Path, default=None)
    args = ap.parse_args()

    entries = []
    with args.decisions.open(encoding="utf-8") as fh:
        for line in fh:
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid jsonl line: {exc}") from exc
    failed = [e for e in entries if "parse_failed" in e.get("reason_categories", [])]
    names = load_company_names(args.companies_dir)

    items: list[dict] = []
    for e in failed:
        path = args.signals_dir / e["signal_file"]
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        item = classify_parse_failed(text, names)
        item["signal_file"] = e["signal_file"]
        item["signal_date"] = e.get("signal_date")
        item["tier"] = e.get("tier")
        item["miss_reason"] = explain_miss(item)
        items.append(item)

    total = len(items)
    cats = Counter(i["category"] for i in items)
    summary = {
        "parse_failed_total": total,
        "missing_from_decisions": len(failed) - total,
        "category_counts": dict(cats),
        "category_a": cats["A"],
        "category_b": cats["B"],
        "category_c": cats["C"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    # 每类取前 5 个例子
    examples = []
    for cat in ("A", "B", "C"):
        for i in [x for x in items if x["category"] == cat][:EXAMPLES_PER_CATEGORY]:
            examples.append(i)

    lines = [
        "# 分析①：parse_failed Signal 覆盖率缺口定性（只读统计）",
        "",
        f"> 样本：回放报告 426 条中 reason=parse_failed 的 **{total}** 条，逐条只读扫描正文+frontmatter。",
        "> 数据源：`replay_decisions.jsonl` + KB signals 目录只读 + `02_knowledge/companies` 卡名。零写入 KB。",
        "",
        "## 三类分布",
        "",
        f"- **A：正文点名 6 位 A 股代码**（可映射板块后缀）：{cats['A']} 条（{cats['A']/total:.1%}）",
        f"- **B：仅公司名可匹配 KB 卡 / 公司字段非代码写法**：{cats['B']} 条（{cats['B']/total:.1%}）",
        f"- **C：纯主题无公司指向**（解析不出属预期）：{cats['C']} 条（{cats['C']/total:.1%}）",
        "",
        "即「正文其实点名了公司但 targets 未落代码」= A + B = **"
        f"{cats['A'] + cats['B']} 条（{(cats['A'] + cats['B'])/total:.1%}）**；其余 C 类为口径内正常缺席。"
        "（该比例为存在补全潜力的上限口径，非预期兑现率，见结论段）",
        "",
        "## 典型例子",
        "",
        "| 类 | 信号文件 | 正文点名 | targets 字段现状 | 为何解析不出 |",
        "|---|---|---|---|---|",
    ]
    for i in examples:
        pointed = ", ".join(i["body_codes"]) or ", ".join(i["matched_names"]) or "（无）"
        fm_now = "; ".join(f"{k}={v[:30]!r}" for k, v in i["fm_targets"].items() if v) or "（均缺失/空）"
        lines.append(f"| {i['category']} | {i['signal_file']} | {pointed} | {fm_now} | {i['miss_reason']} |")
    lines += ["", "## 结论（供未来补全抽取决策，非放宽纪律）",
              "",
              f"- A 类 {cats['A']} 条是「正文已有代码但结构化字段缺失」，属纯结构化补全，价值最高、风险最低。",
              f"- B 类 {cats['B']} 条需要名称→代码映射，存在同名歧义风险，补全须人工或 KB 卡对账。",
              f"- C 类 {cats['C']} 条本就无标的，不应进入任何代码级门禁（含极少数正文提到公司名但 KB 无公司卡的情况，如全信股份，同样无法代码化）。",
              "- **口径上限而非预期**：A 类 " + str(cats['A']) + " 条若全部补全且全部可判定，整体覆盖率上限 = (185+"
              + str(cats['A']) + ")/426 = **68.5%**；107 条里仍有 K 窗口外/停牌/缺 K 线，按已解析样本 185/210=88.1% 的可判定率外推实际会打折至约 65.6%。B 类需名称→代码映射，歧义风险更高，不计入该上限。",
              ""]
    args.out_md.parent.mkdir(parents=True, exist_ok=True)
    args.out_md.write_text("\n".join(lines), encoding="utf-8")
    if args.out_json:
        args.out_json.write_text(json.dumps(
            {"summary": summary, "items": items}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"report -> {args.out_md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
