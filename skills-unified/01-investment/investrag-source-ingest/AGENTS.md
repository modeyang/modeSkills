# AGENTS.md — investrag-source-ingest

Intake 层：接收 URL/文件/图片 → 转写/抓取/OCR → raw transcript。不涉及 KB 写入。

## Startup Workflow

Before writing code:
1. Read SKILL.md（理解 provider 注册表和 I/O 契约）
2. Read TODO.md（了解待办和方向）
3. Run `python3 -m pytest tests/ -q`（基线验证）
4. Check `failed_douyin.json`（是否有待重试的失败）

## Working Rules

- One provider change at a time
- Test before claiming done
- Update TODO.md when completing items
- Provider changes must update both `providers.py` and `executors.py`

## Definition of Done

A change is done when:
- [ ] Code change complete
- [ ] `python3 -m pytest tests/ -q` passes
- [ ] Manual smoke test on one real URL (for provider changes)
- [ ] SKILL.md updated if behavior changed
- [ ] TODO.md updated

## Key Files

| File | Purpose |
|------|---------|
| `SKILL.md` | Provider registry, I/O contract, known issues |
| `scripts/providers.py` | Provider definitions + availability rules |
| `scripts/executors.py` | Execution plans (primary + fallbacks) |
| `scripts/ingest.py` | Main entry point, runtime execution |
| `scripts/cleaners.py` | Content cleaning per provider |
| `scripts/raw_writer.py` | Raw markdown rendering |
| `failed_douyin.json` | Douyin transcribe failure records for retry |
| `TODO.md` | Backlog and direction |

## Provider Status

Check provider health:
```bash
python3 -c "from scripts.providers import provider_status_map; print(provider_status_map())"
```

## End of Session

Before ending:
1. Update TODO.md if anything completed
2. Run `python3 -m pytest tests/ -q`
3. Commit with descriptive message
