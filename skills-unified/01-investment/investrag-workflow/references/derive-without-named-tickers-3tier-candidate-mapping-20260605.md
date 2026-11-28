# 未点名A股标的的 Derive + 3-Tier 候选映射（2026-06-05 实测）

## 触发场景

产业分析/产业链视频中**博主只给方向/逻辑，不点名 A 股具体公司**。例如：
- 橙子股手视频 "VCSEL 国产替代+业绩兑现" — 全程只说"国内厂商"，未给任何股票代码
- 京北月光早期文章 — 提产业链结构，未给 A 股标的
- 任何"投资框架式"内容（逻辑+数据完整，但标的池留白）

**特征**：
- 内容有完整投资逻辑（明暗双线、三重共振等）
- 有具体数据（产能/价格/毛利率）
- 有时间窗口
- 有预期差
- **唯独缺 A 股具体公司名/代码** → 无法用"内容直接点名"建 Signal

**评级**：通常 B+（逻辑完整 + 数据明确 + 缺直接映射）

## 正确流程（橙子股手 VCSEL 案例验证）

### Step 1: 主题查询（往往 0 命中）
```bash
python3 cli.py --query "数通VCSEL 国产替代 A股 上市公司" --limit 8
python3 cli.py --query "光芯片 VCSEL 50G 100G 量产 A股" --limit 8
python3 cli.py --query "VCSEL 激光芯片 国产 上市公司" --limit 8
```
**预期结果**：3 条查询大概率 0 命中 或 返回不相关行业（如"激光设备"）。

**根因**：hithink 的主题查询对**窄向技术词**（VCSEL/光DSP/InP/光引擎等）通常返回 0 条；返回"激光设备"等宽匹配但与 A 股 VCSEL 业务不对口。

### Step 2: 候选公司逐一 Verify（核心步骤）

基于行业 mapping 列出候选池（参考产业链 mapping 知识库 + 历史 Signal 中出现过的相关公司），**逐一用 hithink 业务查询验证**：

```python
candidates = [
    ("长光华芯", "688048"),    # 历史光芯片 Signal 多次出现
    ("源杰科技", "688498"),    # 历史VCSEL/光芯片 Signal
    ("三安光电", "600703"),    # 化合物半导体光通信
    ("华工科技", "000988"),    # 子公司华工正源做 VCSEL
    ("光迅科技", "002281"),    # 自研 VCSEL，光器件全产业链
    ("仕佳光子", "688313"),    # 光芯片+PLC分路器
    ("博创科技", "300548"),    # KB中含VCSEL业务
    ("天通股份", "600330"),    # KB中含VCSEL业务
]
```

每个候选用 hithink **业务关键词查询**（不是行业查询）：
```python
q = f"{name} {code} VCSEL 光芯片 业务"
r = cli.py --query q --limit 3
# 取返回的「所属概念」+「最新价」+「经营范围」做业务匹配度判断
```

### Step 3: KB 二次验证（处理 hithink 0 命中的候选）

部分公司 hithink 返回 0 条（如长光华芯的"光DSP 50G 100G"业务披露），用 KB grep 补充：
```python
import subprocess
r = subprocess.run(
    ['grep', '-l', 'VCSEL', '-ri', '/Users/yanggenxing/INVESTRAG/02_knowledge/companies/'],
    capture_output=True, text=True
)
# 找 KB 中已记录 VCSEL 业务的公司卡 → 视为业务已披露
```

### Step 4: 3-Tier 分层映射

| Tier | 含义 | 验证标准 | Signal 标注 |
|------|------|---------|------------|
| **T1** | hithink 直接命中业务 | hithink 业务查询返回「所属概念」含 VCSEL/光芯片/光器件 | `signal_targets.tier1` |
| **T2** | KB 中已有 VCSEL 业务披露 | KB grep 命中 + 业务相关性高 | `signal_targets.tier2` |
| **T3** | 候选待验证 | 仅基于产业链 mapping 推测，hithink+KB 均未明确披露 | `signal_targets.tier3` |

**Signal frontmatter 模板**：
```yaml
signal_targets:
  tier1:
    - 源杰科技(688498)  # hithink直接命中VCSEL/光芯片
    - 光迅科技(002281)  # hithink直接命中自研数通VCSEL
  tier2:
    - 长光华芯(688048)  # KB已披露VCSEL业务
    - 仕佳光子(688313)  # KB已披露光芯片+PLC分路器
  tier3:
    - 三安光电(600703)  # 候选待验证：化合物半导体光通信
    - 华工科技(000988)  # 候选待验证：子公司华工正源
    - 博创科技(300548)  # 候选待验证：KB含VCSEL
    - 天通股份(600330)  # 候选待验证：KB含VCSEL
signal_targets_reason: 视频未点名A股具体公司，候选池基于产业链 mapping 找到 N 家（hithink 验证 + KB 中已有VCSEL业务披露）；T1 最对口，T2/T3 业务相关性递减
```

### Step 5: 公司卡 Patch 策略

**8 家候选全部 patch evidence_refs 和 sources**，不区分 tier（区分 tier 只在 Signal 中体现）：
- 每个公司卡添加：`01_sources/extracted/<extracted_file>.md [2026-06-05] 简短业务匹配说明`
- 每个公司卡 sources 添加：`{博主名} 抖音 {date} '{视频标题}'`

**业务匹配说明的写法**（每个公司一句话）：
```python
descriptions = {
    ("688498", "源杰科技"): "橙子股手视频核心暗牌VCSEL候选；50G/100G M4数通VCSEL已批量量产验证",
    ("688048", "长光华芯"): "橙子股手视频VCSEL候选；光芯片/激光芯片厂商",
    # ... 每个公司一句
}
```

## 实战案例：橙子股手_光通信暗牌VCSEL（2026-06-05）

**输入**：
- 视频 5.1KB 转写，发布 2026-06-04
- 标题暗示"明牌 vs 暗牌"，博主给完整框架但未点名 A 股

**Derive 结果**：
- T1 (2): 源杰科技、光迅科技
- T2 (2): 长光华芯、仕佳光子
- T3 (4): 三安光电、华工科技、博创科技、天通股份

**Signal**: B+ 级推送飞书成功，8 家公司卡全部 patch

**公司卡 patch 遇到的实际问题**：

### 源杰科技 (688498) 第二次遇到 YAML 损坏

**症状**：
- evidence_refs 段含跨行 entry（如第 9-10 行是同一 ref 但第 10 行缺 `-` 前缀）
- `yaml.safe_load()` 报 `ParserError: while scanning a simple key`

**根因**（第二次遇到，与 2026-05-21 案例同源）：
- 历史 patch 时把含 markdown link 语法的字符串写入 flow sequence
- 或跨行 entry 的续行漏写 `-` 前缀

**正确处理**：用 Python 重建 frontmatter，**先合并跨行 entry**（去除 `- ` 前缀后空格拼接）：
```python
import re, yaml
# 找到 evidence_refs 段，对每个 "- xxx" 项收集所有续行
# 直到下一个 "- xxx" 或顶级 key
# 合并后写回
```

**重要**：YAML 解析报错时，**不要强行 patch**（会产生二次破坏），必须用 Python 重建。

## 关键陷阱

1. ❌ **不要脑补 A 股公司**：博主说"国内厂商"→ 你不能直接写"长光华芯/源杰科技/三安光电"作为已点名
   - 错误示例：extracted `mentioned_tickers: [688048, 688498]`
   - 正确：`mentioned_tickers: []`（博主没点名），在 Signal 的 `signal_targets.tier1/2/3` 中分层

2. ❌ **不要用行业宽查询结果当 T1**：
   - hithink "VCSEL 国产" 返回"华工科技"（行业=机械设备/激光设备）→ **这不是 T1**，华工科技是激光设备龙头而非 VCSEL 厂商
   - 验证 T1 必须查具体公司的业务描述

3. ❌ **不要把所有候选都进 T1**：8 家候选中实际只有 1-2 家业务最对口
   - T1 应该是 hithink 业务查询直接命中的（如源杰的"光芯片"概念、光迅的"自研VCSEL"业务）
   - 业务相关性弱的（如三安光电/华工科技）放 T3

4. ❌ **不要因为博主未点名就不创建 Signal**：
   - 满足"有逻辑+有数据+有时间窗口+有预期差"4 个条件之一即可
   - 候选映射是 Derive 的工作，不是阻止 Signal 的理由

5. ❌ **不要用规则提取或网络搜索脑补 A 股公司名**：
   - 信号的真实价值在于博主给的逻辑
   - 候选映射应该基于产业链知识 + KB 历史 Signal 池，不应该从百度搜索结果中找

## 与现有 reference 的关系

- `industry-analysis-derive-trigger-20260520.md` — 触发条件和关键词映射（基础框架）
- `article-to-stock-derivation-20260513.md` — 文章→A股标的的标准流程（针对已点名）
- `hithink-rate-limit-fallback-20260520.md` — hithink 限流时的 fallback 链
- `hithink-env-loading-fallback-20260529.md` — hithink subprocess env 注入

**本文档新增**：
- hithink 0 命中的具体场景（窄向技术词）
- 3-Tier 候选映射的方法论
- 未点名 A 股内容的 Signal 评级策略
- 源杰科技第二次 YAML 损坏案例（与 2026-05-21 同源）

## 经验

橙子股手这类博主风格：给完整框架 + 数据 + 逻辑，但标的池留白。处理这类内容时：
1. **不要因为没标的就降级** — 完整框架本身就是 B+ 级
2. **3-Tier 候选映射**让 Signal 有可操作性，不至于空泛
3. **8 家 patch**是合理工作量（execute_code 一气呵成 < 30s）
4. **differentiator_from_history** 字段要明确写"首次系统化提出X框架"，避免与历史 Signal 混淆
