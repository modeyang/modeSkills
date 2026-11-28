# 手动 web_search 数据采集 Fallback

> 场景：`daily_premarket.main` 脚本因 Bug 8（HOLDINGS_PATH 不存在）或 iwencai 401 整体崩溃时，使用 web_search 手动采集数据生成盘前纪要。
> 验证日期：2026-06-15

## 触发条件

- `python3 /Users/yanggenxing/agent_knb/scripts/daily-premarket/main.py` 返回 exit_code != 0
- 错误包含 `FileNotFoundError` 或 `iwencai` 401 连续出现

## 采集步骤（execute_code 内完成）

### 1. 美股隔夜数据
```python
web_search("美股 道琼斯 纳斯达克 标普500 最新收盘 2026年{M}月", limit=5)
```
- 关注收盘价、涨跌幅、重大个股事件（如 IPO）
- 优先取最近交易日数据

### 2. A股昨日收盘
```python
web_search("A股 2026年{M}月{D}日 收盘 上证指数 深证成指 创业板指 板块", limit=5)
web_search("2026年{M}月{D}日 A股 板块 涨幅 跌幅", limit=5)
```
- 需获取：三大指数涨跌幅、强势/弱势板块、成交额、涨跌家数
- 如果当日数据未出，取上一交易日

### 3. 大宗商品
```python
web_search("黄金 原油 铜 2026年{M}月{D}日 期货价格", limit=5)
```
- 关注：WTI原油、COMEX黄金、LME铜、沪金沪银
- 注意区分现货和期货价格

### 4. A50期货
```python
web_search("A50期货 {M}月{D}日 富时中国", limit=3)
```
- 关注夜盘收盘和盘后变动

### 5. 今日重要新闻
```python
web_search("2026年{M}月{D}日 财经 早报 盘前 重要新闻 政策", limit=5)
web_search("2026年{M}月{D}日 A股 利好 利空", limit=5)
```
- 分类：【重要】/【一般】标注
- 关注：政策、地缘、IPO、行业催化

### 6. 持仓数据
- 读取 `/Users/yanggenxing/INVESTRAG/_archive/daily_raw/每日交易明细/latest-holdings.md`
- 提取持仓代码、名称、成本价、市价、浮盈亏比

## 报告结构

```markdown
# 盘前纪要 {YYYY-MM-DD}

## 隔夜市场
- 美股：道指/纳指/标普 涨跌幅 + 重大事件
- A50期货：涨跌幅
- 大宗商品：黄金/原油/铜

## 昨日回顾
- 主要指数：上证/深成/创业板 涨跌幅 + 成交额
- 强势板块 / 弱势板块

## 今日消息面
- 重要新闻（标注【重要】或【一般】）

## 今日关注
- 重点板块（3-5个，含逻辑）
- 持仓股相关提示（盈亏状态 + 操作建议）
- 风险提示
```

## 输出步骤

1. 保存到 `/Users/yanggenxing/ClawdInvestment/INVESTRAG/01_sources/research/daily/{YYYY-MM-DD}/report.md`
2. 发送飞书（用 temp file 避免 shell 转义问题）：
   ```bash
   # 写入临时文件
   cat > /tmp/feishu_premarket_{YYYYMMDD}.md << 'REPORT_EOF'
   {报告内容}
   REPORT_EOF

   # 发送
   lark-cli im +messages-send --chat-id "oc_2dacf1e9a6b5e7d0263847d25123e27a" --markdown "$(cat /tmp/feishu_premarket_{YYYYMMDD}.md)"
   ```

## 注意事项

- web_search 返回的数据可能跨多天（搜索结果包含近一周内容），需要人工判断哪个是最近交易日数据
- 持仓文件在 `_archive` 目录下，每次都要确认最新版本（看 capture_time）
- 飞书消息用列表格式，禁止表格（飞书 markdown 表格渲染不稳定）
- 报告控制在 300-500 字，重点突出可操作性
