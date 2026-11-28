# Code-anchored company card patching + hithink exact-code verification (2026-06-08)

## Trigger

Use this when a content-ingest workflow derives/ verifies a company and then patches INVESTRAG company cards, especially when the same company name appears in multiple KB files or a stale card has the wrong stock code.

## Session pattern

In the Douyin `祥和实业` ingest:

- Video directly discussed `祥和实业`.
- hithink query by name only (`祥和实业 股票代码 主营业务`) returned a broad irrelevant list because the query parser treated it as a generic concept query.
- Exact-code query (`603500 祥和实业 股票简称 所属行业 主营产品`) returned the correct company: `603500.SH 祥和实业`.
- Company-card patching by name matched both a stale/wrong card `603185_英维克.md` and the correct `002837_英维克.md`. The stale card was later cleaned so evidence remained only on the verified code card.

## Durable rule

After hithink/KB Verify produces a code, patch company cards by **verified code first**, not by name alone.

### Patch selection decision tree

1. Verify target as `code + official_short_name`.
2. Search company cards by code.
   - If exact-code card exists, patch that card.
   - If no exact-code card exists, search by official short name.
3. If name search returns multiple cards:
   - Patch all only when they are known duplicates/variants of the **same verified code**.
   - Do **not** patch cards whose frontmatter/body code conflicts with the verified code.
   - If a conflicting stale card was accidentally patched, remove the new evidence from the wrong card and report the cleanup.
4. When hithink name-only query returns irrelevant broad results, retry with exact stock code + name before falling back.

## Minimal validation

After patching:

```python
# Evidence should appear in exact-code card and not in conflicting-code stale cards.
evidence = "douyin_7648826315084139795"
correct = "/Users/yanggenxing/INVESTRAG/02_knowledge/companies/002837_英维克.md"
wrong = "/Users/yanggenxing/INVESTRAG/02_knowledge/companies/603185_英维克.md"
assert evidence in open(correct).read()
assert evidence not in open(wrong).read()
```

## Why this matters

The existing "same company multiple KB cards" rule is useful for true duplicates, but it is unsafe when the name collision represents a stale or wrong-code file. Code anchoring prevents evidence_refs from contaminating unrelated or corrupted company cards.
