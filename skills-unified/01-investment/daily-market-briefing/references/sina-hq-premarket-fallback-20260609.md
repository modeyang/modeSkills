# 新浪行情接口作为盘前数据兜底（2026-06-09）

## 触发场景

当 `daily-premarket/main.py` 生成的 JSON 中 `raw.us_indices`、`raw.ashare_yesterday`、`raw.commodities` 为 error，或 Yahoo Finance / Moomoo 受限时，用新浪 `hq.sinajs.cn` 快速补齐短报告所需的外围与A股指数数据。

## 已验证命令

必须带 Referer：

```bash
curl -L --max-time 20 -s \
  'https://hq.sinajs.cn/list=gb_dji,gb_ixic,gb_inx,hf_CHA50CFD,hf_GC,hf_CL,hf_HG,hf_CAD,s_sh000001,s_sz399001,s_sz399006' \
  -H 'Referer: https://finance.sina.com.cn'
```

## 字段解读（实测够用版）

### 美股指数：`gb_dji,gb_ixic,gb_inx`

示例：

```text
var hq_str_gb_dji="道琼斯,50786.0117,-0.16,2026-06-09 04:57:03,-80.7700,..."
```

- 第 1 字段：名称
- 第 2 字段：最新/收盘点位
- 第 3 字段：涨跌幅百分比
- 第 4 字段：时间

### A50 / 商品：`hf_CHA50CFD,hf_GC,hf_CL,hf_HG,hf_CAD`

示例：

```text
var hq_str_hf_CHA50CFD="15209.520,,15205.000,15211.000,15238.000,15168.000,05:02:17,15191.000,15194.000,..."
```

字段没有直接涨跌幅；短报告中可用：

```python
change_pct = (last - prev_settle_or_ref) / prev_settle_or_ref * 100
```

实测可优先用第 1 字段作为最新价，第 8/9 字段作为前值/参考价；若字段含义不确定，输出“约 +x%”或“近持平”，避免伪精确。

常用符号：

- `hf_CHA50CFD`：富时中国A50期货/CFD
- `hf_GC`：纽约黄金
- `hf_CL`：纽约原油
- `hf_HG`：纽约铜
- `hf_CAD`：伦铜（部分名称乱码但数值可用）

### A股昨日指数：`s_sh000001,s_sz399001,s_sz399006`

示例：

```text
var hq_str_s_sh000001="上证指数,3959.3378,-68.3984,-1.70,6592935,126727724";
```

- 第 1 字段：名称
- 第 2 字段：收盘点位
- 第 3 字段：涨跌点数
- 第 4 字段：涨跌幅百分比

## 使用原则

- 这是“盘前短纪要兜底数据源”，不是完整行情系统。
- 对字段不确定的期货品种，宁可写“约/小幅/近持平”，不要硬造精确值。
- 只用于补齐用户要求的四块：美股、A50、商品、A股主要指数；板块强弱仍优先用脚本 JSON 的 `details.recap` 或权威财经新闻。