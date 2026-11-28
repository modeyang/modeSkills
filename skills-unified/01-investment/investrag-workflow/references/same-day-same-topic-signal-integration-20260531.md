# 同日同主题多源Signal整合原则

> 2026-05-31 session: 戴尔AI服务器757%营收暴增 — 猎人寻研(视频) + 九条九解盘(图片) 双源入库

## 核心问题

同日两个来源覆盖同一主题时：
- 是否新建第二个 Signal？
- Signal 文件名/frontmatter 如何处理？
- extracted 和公司卡更新如何避免重复？

---

## 决策原则

### 何时整合（不新建Signal）

| 条件 | 说明 |
|------|------|
| **同一主题 + 同日** | 哪怕公司数量不同、覆盖角度不同，仍是同一主题的互相补充 |
| 公司数量包含关系 | B包含A的所有公司（A是B子集）→ 合并 |
| 投资方向一致 | 两者都是做多/看多，逻辑无矛盾 → 合并 |
| 时间窗口重叠 | 都指向同一验证节点（如8月底季报）→ 合并 |

### 何时可以新建独立Signal

| 条件 | 说明 |
|------|------|
| 不同投资逻辑 | Source B提出与Source A**不同甚至矛盾**的观点，需分别跟踪验证 |
| 不同时间窗口 | Source B的催化时间明显晚于Source A |
| 不同信号方向 | Source A=做多，Source B=做空/中性 |
| 跨评级 | Source A是B+，Source B发现新标的触发A级Signal |

---

## 整合模式

当决定整合到现有Signal时：

```yaml
# 在已有Signal文件的 sources 数组中追加
sources:
  - "01_sources/raw/transcripts/douyin_猎人寻研_...md"     # Source A
  - "01_sources/extracted/wechat_九条九解盘_...md"          # Source B（新来源）

# 保持已有字段不变（date/expiry/grade/mentioned_tickers）
# 只追加 sources，不要修改核心frontmatter字段
```

---

## 判断检查清单

```
同一主题的新来源到达时：
□ 两个来源是否是同一天发布的？  → YES → 倾向合并
□ 投资方向是否一致？            → YES → 倾向合并
□ 时间窗口是否重叠？            → YES → 倾向合并
□ 公司列表是否是包含关系？      → YES → 倾向合并
□ 以上全部YES → 整合到现有Signal，不新建文件
□ 以上任意NO → 评估是否需要新建独立Signal
```

---

## 本次实战

- Source A（猎人寻研，09:00）：7家，Signal已创建并推送
- Source B（九条九解盘，17:24）：14家（7家+7家新增），**不新建Signal**
- 处理：extracted新建 + 公司卡patch（9家patch+5家新建）+ log.md注明"已整合至现有Signal"