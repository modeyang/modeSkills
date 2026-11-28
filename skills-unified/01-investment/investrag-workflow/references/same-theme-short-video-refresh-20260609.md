# 同主题短视频刷新入库：电感涨价案例（2026-06-09）

## 适用场景

短视频内容不是全新主题，而是对 INVESTRAG 中已有主题/产业链/Signal 的边际刷新。例如：已有 `theme_AI芯片电感_2026`、`chain_一体化电感产业链` 和多条 TLVR/电感 Signal，新视频新增的是“电感涨价函 + 三家公司纯度排序”。

## 推荐流程

1. **Phase 1 用 subagent 做阻塞转写**
   - 只让 subagent 解析/转写抖音链接并写 raw transcript。
   - 不让 subagent 同时做 extracted、Signal、公司卡 patch，避免超时和目标混淆。

2. **主会话读取 raw transcript 后先查既有 KB**
   - 搜索已有主题/产业链/Signal：如 `*电感*`、`*被动*`。
   - 如果已有同主题内容，不要机械新建主题；更新既有 theme/chain，并在新 Signal 中写清 `differentiation_from_history`。

3. **Derive/Verify 用内容点名 + hithink 窄查询**
   - 对视频直接点名公司逐一查 `basic / market / finance / event`。
   - 本案例：铂科新材、顺络电子、麦捷科技。
   - 产业宽查询可能返回 0，不应因此否定已点名标的；用公司级窄查询验证主营、行情、财务。

4. **写入位置**
   - raw：`01_sources/raw/transcripts/`
   - extracted：`01_sources/extracted/`
   - source_index：`01_sources/source_index/`
   - Signal：`03_memory/signals/YYYY-MM-DD_<theme>_Bplus.md`
   - report：`~/INVESTMENT/YYYY-MM-DD/主题分析/`
   - 更新已有 theme/chain/company cards/log。

5. **Signal 必须说明与历史差异**
   - 推荐字段：`differentiation_from_history:`
   - 示例：相比既有 TLVR/一体化电感信号，本视频新增“涨价函催化 + AI服务器功耗提升到金属软磁芯片电感 + 铂科/顺络/麦捷纯度排序”。

6. **验证必须覆盖所有被更新 KB 卡**
   - 不只验证新建文件，也要验证被 append 的 theme/chain/company cards YAML。
   - 若公司卡 YAML 在本次操作前已有损坏，不能带病完成；应最小修复 frontmatter 后再结束。

## YAML 修复要点（本案例）

- `evidence_refs` 缩进缺失会导致 `while parsing a block mapping`。
- 快速修复：把 frontmatter 读入，修正 `evidence_refs` 下所有 `- item` 为 `  - item`。
- 若多行旧 frontmatter 已严重混乱，保留 body，重建一份干净 frontmatter（`yaml.safe_dump(..., allow_unicode=True, sort_keys=False)`），再写回。
- 修复后再次对 raw/extracted/source_index/signal/theme/chain/company cards 全部 `yaml.safe_load`。

## 飞书与 pushed 状态

- 交互式会话：使用 `send_message` 推送到 `feishu:modeClub` 或已知飞书目标。
- 消息内容用 bullet list，不使用 Markdown 表格。
- 推送成功后立即把 Signal `pushed: false` 改为 `pushed: true`，并再次验证 YAML。

## 本案例关键输出

- 评级：B+
- 标的：T1 铂科新材、T1 顺络电子、T2 麦捷科技
- 核心判断：电感涨价是 MLCC/被动元器件周期扩散，真正验证点是涨价落地、客户导入、2026 中报/三季报利润兑现。
