# 每日盘前扫描 — Hot-Topics 重建路径

**场景**：当 `daily_premarket/main.py` 崩溃（report_renderer NoneType bug）且 delivery=feishu 的 cron 任务未保存本地文件时，用 hot-topics 数据重建报告。

## 确认 hot-topics 数据存在

```bash
ls -lt /Users/yanggenxing/agent_knb/SHARED/新闻聚合/raw_hot_topics_{YYYYMMDD}.txt
```

文件名格式：`raw_hot_topics_20260506.txt`（无横线）

## 关键数据字段位置（从 raw_hot_topics 文件提取）

### 指数行情
从文件顶部提取，格式如：
```
上证指数
4112.16
▲
+4.64(+0.11%)
深证成指
15107.55
▼
-13.37(-0.09%)
创业板指
3677.15
▼
-10.02(-0.27%)
```

### 板块涨跌幅
```
热门板块
半导体
+3.38%
明微电子+20.00%
寒武纪 +20.00%
能源金属
+2.50%
融捷股份+10.00%
```

### 隔夜美股
搜索文件中的 `美股收盘` 相关段落：
```
美股三大指数集体收涨，纳指涨1.03%，标普500指数涨0.81%，道指涨0.73%。
其中，纳指、标普500指数再创历史新高。
费城半导体指数涨4.23%，存储概念股延续强势表现，英特尔涨超12%，闪迪、美光科技涨超11%，均创历史新高。
```

### 大宗商品
```
COMEX黄金期货涨0.73%，报4566.7美元/盎司
WTI原油期货6月合约跌3.9%
```

### 热门资讯（从财联社电报提取）
搜索 `财联社电报2026.{MMDD}` 段落，从 `07:xx` 时间戳行提取最新资讯。

## 报告重建模板

参见 `/Users/yanggenxing/INVESTRAG/01_sources/daily/盘前扫描/latest.md`（2026-05-06 版本）

标准结构：
1. 韭研公社状态说明
2. 市场总判断（外围动态 + A股映射）
3. 昨日盘面复盘
4. 持仓标的状态
5. Signal 关联
6. 风险提示
7. 开盘验证点
8. 今日重要资讯

## 发送飞书

```bash
lark-cli config default-as bot
lark-cli im +messages-send --chat-id "oc_2dacf1e9a6b5e7d0263847d25123e27a" --markdown "$(cat << 'EOF'
$(cat /Users/yanggenxing/INVESTRAG/01_sources/daily/盘前扫描/latest.md)
EOF
)"
```

## 相关 cron 任务

| Job ID | 名称 | delivery | 本地保存 |
|--------|------|----------|---------|
| 82be8e339ab6 | 每日盘前整合扫描 | feishu | ❌ |
| d9a9312823d3 | 韭研公社盘前纪要 | feishu | ❌ |
| d9a9312823d3 | （最新成功运行） | - | ✅ 最新输出在 `~/.hermes/cron/output/d9a9312823d3/` |

**d9a9312823d3 最新输出文件**：
```bash
ls -lt ~/.hermes/cron/output/d9a9312823d3/ | head -3
# 2026-05-06_07-37-38.md 包含完整 hot-topics + MX_FinSearch 数据
```
