# 雪球结构化多标的文章入库：PCB辅材案例（2026-06-10）

## 适用场景

雪球文章满足以下特征时，按 A-/A 级结构化文章处理，而不是只做 raw 存档：

- 覆盖多标的（本案例 33 家 A 股）
- 覆盖多环节（本案例 PCB 辅材 11 个细分环节）
- 给出硬数据（成本占比、需求量、市场规模、同比增速等）
- 明确产业逻辑（AI服务器PCB升级 → 辅材需求/国产替代/涨价扩散）

案例链接：`https://xueqiu.com/1458375579/393796742`

## 抓取路径

首选 `opencli web read`，本案例直接成功：

```bash
cd /Users/yanggenxing/agent_knb
opencli web read --url "https://xueqiu.com/1458375579/393796742"
```

输出中的 `saved:` 是相对路径，实际位于：

```text
/Users/yanggenxing/agent_knb/web-articles/<标题>/<标题>.md
```

若 opencli 成功且文件内容已从 `# 标题` 开始，可直接复制/包装为 raw transcript，不必再走 XCrawl。若内容含雪球导航噪音，再按 `xueqiu-article-trim-and-naming-20260605.md` trim。

## 入库文件命名

本案例采用 ASCII-safe slug，避免中文 Signal 文件名和 shell/execute_code 编码问题：

```text
raw:          01_sources/raw/transcripts/20260610120000_xueqiu_393796742_PCB_auxiliary_materials.md
extracted:    01_sources/extracted/20260610120000_xueqiu_393796742_PCB_auxiliary_materials_extracted.md
source_index: 01_sources/source_index/2026-06-10_xueqiu_393796742_PCB_auxiliary_materials.md
signal:       03_memory/signals/2026-06-10_xueqiu_393796742_PCB_auxiliary_materials_Aminus.md
report:       INVESTMENT/2026-06-10/industry/2026-06-10_xueqiu_393796742_PCB_auxiliary_materials_analysis.md
```

## Derive / Verify 模式

文章自带雪球股票链接，可用正则直接抽取公司名和代码：

```python
import re
items=[]
for m in re.finditer(r'\[([^\]]+)\]\(https://xueqiu\.com/S/([A-Z]{2})(\d{6})[^)]*\)', text):
    name=m.group(1).strip().replace('**','')
    market=m.group(2)
    code=m.group(3)
    items.append((code, name, market))
```

高标的数量时不要逐个 hithink 查询，优先合并为一次自然语言查询，减少 401/限流概率：

```bash
cd /Users/yanggenxing/agent_knb/skills/hithink-basicinfo-query
python3 scripts/cli.py --query "联瑞新材 国瓷材料 凌玮科技 ... 格林达 股票代码" --limit 50
```

本案例一次返回 `code_count=33`、`returned_count=33`，同时给出现价与涨跌幅，可直接写入 extracted 的 Derive 分层表。

## Signal 决策

若雪球长文与既有主题高度相关，不一定新建多个 Signal。按“同主题多源 Signal 创建决策”判断：

- 已有 PCB/CCL 主链 Signal 很多。
- 本文新增视角是“辅材二阶扩散”，区别于 PCB板厂/CCL主材。
- 包含明确硬数据与 3-9 个月验证窗口。

因此本案例创建 1 个 A- 聚合 Signal，并在 frontmatter 写：

```yaml
differentiation_from_history: "区别于近期PCB/CCL主链Signal，本条专注PCB辅材二阶扩散：辅材成本占比20%-30%、电子树脂占CCL成本26%-27%、钻针需求5-10倍、铜粉需求翻倍，核心在小市值细分材料龙头的弹性。"
```

## 知识卡更新策略

- 更新既有主题卡：`theme_PCB高端材料.md`、`theme_PCB与CCL产业链.md`
- 更新既有产业链卡：`chain_AI_PCB产业链.md`
- 公司卡采用 code-first 定位；找不到再按名称 fallback；仍找不到则新建最小公司卡。
- 高标的文章可先在公司卡 body 追加“新增证据”章节，避免批量改 YAML frontmatter 引入损坏。

## YAML 陷阱：证据描述中含 `#`

本案例发现既有 `theme_PCB高端材料.md` 的 frontmatter 中有未加引号的 `#`：

```yaml
evidence_refs:
  - 01_sources/extracted/...md [2026-06-09] # 投知君君-PCB贝塔vs光模块阿尔法框架
```

YAML 会把 `#` 后内容当注释，下一行若继续缩进文本，可能触发 `while scanning a simple key`。修复方式：重建 frontmatter，将含 `#`、`:`、`→`、`[`、`]` 的证据项统一加双引号，或改用 block style。

## 验证清单

- raw / extracted / source_index / Signal 均存在，且 YAML frontmatter 可解析。
- source_index 中引用的 raw/extracted/theme/chain/signal 均存在。
- company card evidence 命中数与目标公司数量大体一致（允许同公司多卡导致命中数大于公司数）。
- `02_knowledge/chains/` 不存在；chain 只写入 `03_memory/chains/`。
- 如果修复了既有 YAML，必须保留 `.bak_YYYYMMDD_*` 备份。
