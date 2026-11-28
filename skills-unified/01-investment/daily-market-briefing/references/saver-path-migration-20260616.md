# saver.py 路径迁移记录 (2026-06-16)

## 迁移内容

**旧路径**：`01_sources/daily/每日盘前纪要/{YYYY-MM-DD}.md` / `{YYYY-MM-DD}.json`
**新路径**：`01_sources/research/daily/{YYYY-MM-DD}/report.md` / `snapshot.json`

## 变更文件

### 代码文件（2处）
- `agent_knb/scripts/daily_premarket/saver.py` — 活跃版（pathlib）
- `agent_knb/scripts/daily-premarket/saver.py` — 遗留版（os.path）

### 技能文档（22+处）
- `feishu-message-sending/SKILL.md` — 9 处主路径引用
- `daily-market-briefing/references/` 下 13+ 个 reference 文件
- `daily-market-briefing/SKILL.md` — Step 1/2/3/Canonical Paths

## 迁移后文件结构

```
01_sources/research/daily/
└── 2026-06-16/
    ├── report.md          ← save_report() 输出
    ├── snapshot.json      ← save_snapshot() 输出
    ├── 韭研公社_20260616.md          ← 手动/韭研原始
    ├── 韭研公社_20260616_图片OCR分析.md
    └── 2026-06-16.md      ← 手动整合版（如有）
```

## 注意事项

1. **双 saver.py 模式**：`daily_premarket/`（活跃，pathlib）和 `daily-premarket/`（遗留，os.path）并存
2. **main.py 中的 LEGACY_OUTPUT_DIR**：`daily-premarket/` 下还输出 `premarket_data_{date}.json` 到 legacy 路径
3. **搜索旧路径验证**：迁移后用 `search_files` 搜索 `01_sources/daily/每日盘前纪要` 确认零残留
