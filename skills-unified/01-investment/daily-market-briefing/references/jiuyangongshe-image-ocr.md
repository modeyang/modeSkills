# 韭研公社图片OCR提取流程

## 触发条件
盘前纪要文章包含K线图、板块分布图、机构席位数据表等图片内容时使用。

## 执行步骤

### Step 1: 获取图片列表
```bash
browser_get_images()
```
筛选条件：
- 保留 `width>200` 且 `height>200` 的图片
- 排除含 `avatar`、`logo`、`default`、`medal`、`default_touxiang` 等关键词的装饰图
- 内容图片特征：K线图、涨停板分布图、机构席位净买入表格、游资席位数据、热榜截图

### Step 2: mmx vision 提取图片文字
```bash
mmx vision describe --image "<图片URL>" --prompt "<根据图片类型定制prompt>" --output text --quiet
```

常用prompt模板：

**涨停热点分布图**：
```
"提取图片中的涨停股名单、连板梯队、板块分布数据"
```

**机构席位净买入/净卖出表格**：
```
"提取表格中的机构名称、股票代码、净买入金额、净卖出金额"
```

**游资席位数据**：
```
"提取游资席位名称、标的股票、买卖金额"
```

**热榜截图**：
```
"提取热榜排名、股票名称、热度数值"
```

### Step 3: 保存OCR结果
文件路径优先遵循 cron prompt 指定路径；当前韭研公社任务通常使用：`/Users/yanggenxing/ClawdInvestment/INVESTRAG/01_sources/research/daily/韭研公社_{YYYYMMDD}_图片OCR分析.md`。

不要使用过时路径 `/Users/yanggenxing/agent_knb/INVESTRAG/...`，除非用户明确指定。

### 已知坑
- 图片URL需包含完整域名（oss-cn-beijing.aliyuncs.com等）
- watermark参数可能干扰文字识别
- 有些图片是装饰性图片（ medal、avatar等），需过滤
