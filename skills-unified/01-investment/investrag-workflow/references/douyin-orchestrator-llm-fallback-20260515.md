# douyin_knowledge_orchestrator.py Silent LLM Fallback (2026-05-15)

## Problem

When `douyin_knowledge_orchestrator.py` is invoked with `--llm` but the API key is unavailable or the LLM call fails, it **silently** falls back to rule-based extraction without any error indication in the exit code.

## Symptom

```bash
$ uv run python scripts/douyin_knowledge_orchestrator.py --input <transcript.md> --llm
LLM 调用失败: 缺少 API key，请设置 MINIMAX_API_KEY 或通过 --api-key 传入
📥 输入: /path/to/transcript.md
⚠️ LLM 调用失败，回退到规则提取
📤 输出: /path/to/extracted/
   - Facts: 8
   - Themes: 5
   - Companies: 4
   - Events: 0
   - Relations: 0
$ echo $?
0  # ← Exit code is 0, looks like success!
```

The orchestrator exits 0 but only produces `fact_*.md` files in `extracted/facts/`, NOT the full extracted note that the investrag workflow expects.

## What Gets Created

```
01_sources/extracted/
  facts/
    fact_20260515_真正有.md    ← Single claim per file, minimal metadata
    fact_20260515_但是这.md
    ...
```

## What the Full Workflow Expects

```
01_sources/extracted/
  2026-05-15_牛奶之路Milky_访华天团_extracted.md  ← Full structured extracted note
```

## Root Cause

The orchestrator's LLM failure path writes rule-based extracted facts but does NOT produce the canonical `YYYY-MM-DD_{blogger}_{title}_extracted.md` file that downstream KB steps (Company Card patch, Signal creation) reference.

## Session Case (2026-05-15)

- Video: 7639756636131456497 (牛奶之路Milky, 访华天团)
- Orchestrator output: 8 facts in `facts/` subdirectory
- No extracted note at expected path
- Manual workaround: Created Signal file directly using the transcript content

## Workaround

After `douyin_knowledge_orchestrator.py` returns 0 with LLM failure:
1. Check if expected extracted note was created: `ls extracted/*访华天团*`
2. If missing, the facts are in `extracted/facts/` — use them directly for Signal creation
3. Don't wait for full extracted note; build Signal from transcript + facts

## Detection

```bash
# Check if expected extracted note exists
EXPECTED=$(ls ~/INVESTRAG/01_sources/extracted/*访华天团*.md 2>/dev/null)
if [ -z "$EXPECTED" ]; then
    echo "WARNING: Full extracted note missing, facts only in facts/"
fi
```

## Related

- `references/article-to-stock-derivation-20260513.md` —标的推导流程
- `investrag-workflow/SKILL.md` — 主流程说明
