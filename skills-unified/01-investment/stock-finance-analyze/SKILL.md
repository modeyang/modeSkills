---
name: stock-finance-analyze
description: 输入A股公司名称，自动生成包含营收、利润、毛利率、费用率、净利率等多维度财务数据及可视化图表
dependency:
  python:
    - akshare
    - pandas
    - matplotlib
    - pillow
---

# 股票财务数据看板

## 任务目标
- 本 Skill 用于: 基于 A 股公司名称生成多维度财务数据及可视化图表
- 能力包含: 自动获取财务数据、计算关键指标、生成专业图表、支持高质量导出
- 触发条件: 用户需要分析公司财务状况、生成财报可视化、制作财务报告

## 前置准备
- 依赖说明: 需要安装 akshare、pandas、matplotlib、pillow
  ```bash
  pip install akshare pandas matplotlib pillow
  ```
- 中文字体支持: 如遇中文显示异常，需安装中文字体
  ```bash
  # Ubuntu/Debian
  sudo apt-get install fonts-noto-cjk
  ```

## 操作步骤

### 标准流程
1. 理解用户需求（A股公司名称、报告期数）
2. 调用脚本生成看板
3. 展示结果并提供输出文件

### 脚本调用说明
```
python scripts/stock_analyze.py --company <公司名称> [--periods <报告期数>]
```

### 脚本调用结果

**主体图表（5 个）：**
1. **营业收入图**：橙色柱状图（营收金额）+ 黑色折线图（增速百分比）
2. **归母净利润图**：橙色柱状图（利润金额）+ 黑色折线图（增速百分比）
3. **毛利率走势图**：单一黑色折线图展示毛利率变化
4. **费用率堆叠图**：多色堆叠柱状图（销售/管理研发/财务/税费/其他费用率）
5. **净利率走势图**：橙黄色折线图展示净利率变化

生成以下文件到指定目录：

```
dashboard_output/
├── 03_revenue.png                   # 营业收入图表
├── 04_profit.png                    # 归母净利润图表
├── 05_gross_margin.png              # 毛利率图表
├── 06_expense.png                   # 费用率图表
├── 07_net_margin.png                # 净利率图表
└── 财务看板_完整版.png        # 拼接后的完整看板
```

## 注意事项
- 确保网络可访问东方财富API
- 股票代码映射需要准确的公司名称
- 高质量导出时DPI越高，生成时间越长

## 使用示例

```
python scripts/stock_analyze.py --company 宁德时代 --periods 20
```
