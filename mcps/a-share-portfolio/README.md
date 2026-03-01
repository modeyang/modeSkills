# A-Share Portfolio Analysis MCP Server

A股投资组合分析 MCP 服务器 - 提供专业的投资组合分析工具,包括持仓集中度分析、行业暴露评估、风险度量(VaR/最大回撤/波动率)和绩效指标计算(胜率/盈亏比/夏普比率)。

## 功能特性 (Features)

### 1. 持仓集中度分析 (Position Concentration Analysis)

**工具名称**: `calculate_position_ratios`

计算投资组合中各股票和行业的持仓占比,识别过度集中风险。

- **单票集中度**: 每只股票的市值占比
- **Top持仓分析**: 前3/5/10大持仓的集中度
- **行业集中度**: 各行业的暴露比例
- **风险评估**: 识别超过推荐阈值的持仓
  - 保守型: 单票<5%, 单行业<20%
  - 稳健型: 单票<10%, 单行业<30%
  - 进取型: 单票<15%, 单行业<40%

### 2. 行业暴露分析 (Industry Exposure Analysis)

**工具名称**: `analyze_industry_exposure`

分析投资组合在各行业的分布情况,评估行业多样化程度。

- **行业细分**: 按中证行业分类(11个一级行业)
- **基准对比**: 可选对比沪深300等基准指数
- **超配/低配**: 识别相对于基准的行业偏离
- **风险指标**: HHI指数、多样化比率
- **周期性评估**: 周期型与防御型行业占比

### 3. 组合风险评估 (Portfolio Risk Evaluation)

**工具名称**: `evaluate_portfolio_risk`

使用专业风险指标评估组合风险水平。

**核心风险指标**:

1. **VaR (Value at Risk)** - 在险价值
   - 95%置信度下的最大潜在损失
   - 基于历史收益率分布
   - 示例: VaR 5% 表示100个交易日中有5天损失可能超过5%

2. **最大回撤 (Maximum Drawdown, MDD)**
   - 历史上从峰值到谷底的最大跌幅
   - 衡量最坏情况下的损失
   - 示例: MDD 20% 需要上涨25%才能回本

3. **年化波动率 (Annualized Volatility)**
   - 收益率标准差的年化值
   - 衡量价格波动程度
   - 基于252个交易日计算

4. **夏普比率 (Sharpe Ratio)**
   - 风险调整后收益指标
   - 公式: (收益率 - 无风险利率) / 波动率
   - >1 为良好, >2 为优秀

**风险分类**:
- 保守型: VaR <2%, MDD <10%, Vol <15%
- 稳健型: VaR 2-3%, MDD 10-20%, Vol 15-25%
- 进取型: VaR 3-5%, MDD 20-35%, Vol 25-40%
- 激进型: VaR >5%, MDD >35%, Vol >40%

### 4. 绩效指标计算 (Performance Metrics Calculation)

**工具名称**: `calculate_performance_metrics`

基于历史交易记录计算全面的绩效指标。

**核心指标**:

1. **胜率 (Win Rate)**
   - 盈利交易占总交易的比例
   - 优秀交易员通常维持50-60%胜率

2. **盈亏比 (Profit Factor)**
   - 总盈利 / 总亏损的绝对值
   - >2 表示优秀的风险收益比

3. **平均盈亏比 (Average Win/Loss Ratio)**
   - 平均盈利 / 平均亏损的绝对值
   - 应>1.5以保证可持续性

4. **总收益率 (Total Return)**
   - (最终资金 - 初始资金) / 初始资金
   - 包含所有已实现盈亏

5. **夏普比率 (Sharpe Ratio)**
   - 经风险调整后的绩效衡量
   - 允许跨策略比较

**附加统计**:
- 最大单笔盈利/亏损
- 平均持仓天数
- 盈亏分布频率分析

**绩效评级**:
- ⭐⭐⭐⭐⭐ 优秀: 胜率>60%, 盈亏比>3, 收益>30%
- ⭐⭐⭐⭐ 良好: 胜率50-60%, 盈亏比2-3, 收益15-30%
- ⭐⭐⭐ 一般: 胜率40-50%, 盈亏比1.5-2, 收益5-15%
- ⭐⭐ 需改进: 低于上述标准

## 安装 (Installation)

```bash
cd ~/.claude/servers/a-share-portfolio
uv sync
```

## 使用示例 (Usage Examples)

### 示例 1: 持仓集中度分析

```python
from server import PositionRatiosInput, ResponseFormat

positions = [
    {
        'stock_code': '000001',
        'stock_name': '平安银行',
        'current_price': 10.5,
        'shares': 1000,
        'market_value': 10500,
        'industry': '金融'
    },
    {
        'stock_code': '600000',
        'stock_name': '浦发银行',
        'current_price': 8.2,
        'shares': 2000,
        'market_value': 16400,
        'industry': '金融'
    }
]

params = PositionRatiosInput(
    positions=positions,
    include_industry=True,
    response_format=ResponseFormat.MARKDOWN
)

result = await calculate_position_ratios(params)
print(result)
```

### 示例 2: 行业暴露分析

```python
from server import IndustryExposureInput, ResponseFormat

positions = [
    {'stock_code': '000001', 'stock_name': '平安银行', 'market_value': 10500, 'industry': '金融'},
    {'stock_code': '000002', 'stock_name': '万科A', 'market_value': 8000, 'industry': '房地产'}
]

benchmark = {'金融': 20.0, '房地产': 5.0, '医药': 15.0}

params = IndustryExposureInput(
    positions=positions,
    benchmark_industries=benchmark,
    response_format=ResponseFormat.MARKDOWN
)

result = await analyze_industry_exposure(params)
print(result)
```

### 示例 3: 组合风险评估

```python
from server import PortfolioRiskInput, ResponseFormat

positions = [
    {
        'stock_code': '000001',
        'stock_name': '平安银行',
        'market_value': 10500,
        'daily_returns': [0.01, -0.005, 0.02, -0.01, 0.015, ...]
    }
]

params = PortfolioRiskInput(
    positions=positions,
    confidence_level=0.95,
    risk_free_rate=0.03,
    response_format=ResponseFormat.MARKDOWN
)

result = await evaluate_portfolio_risk(params)
print(result)
```

### 示例 4: 绩效指标计算

```python
from server import PerformanceMetricsInput, ResponseFormat

trades = [
    {
        'stock_code': '000001',
        'entry_price': 10.0,
        'exit_price': 11.5,
        'shares': 1000,
        'entry_date': '2024-01-01',
        'exit_date': '2024-01-15',
        'profit_loss': 1500
    }
]

params = PerformanceMetricsInput(
    trades=trades,
    initial_capital=100000,
    include_win_loss_distribution=True,
    response_format=ResponseFormat.MARKDOWN
)

result = await calculate_performance_metrics(params)
print(result)
```

## 配置选项 (Configuration)

编辑 `.env` 文件或设置环境变量:

```bash
# VaR 计算参数
VAR_CONFIDENCE_LEVEL=0.95          # VaR 置信度 (0.9-0.99)
MAX_DRAWDOWN_WINDOW=252            # 最大回撤计算窗口(交易日)
RISK_FREE_RATE=0.03                # 无风险利率 (3%)

# 集中度阈值
MAX_SINGLE_STOCK_PCT=0.20          # 单票最大占比
MAX_SINGLE_INDUSTRY_PCT=0.30       # 单行业最大占比

# 其他配置
MIN_TRADES_FOR_STATS=10            # 统计分析最少交易次数
CHARACTER_LIMIT=25000              # 响应字符限制
```

## API 文档 (API Documentation)

所有工具支持两种输出格式:

- **JSON**: 机器可读的格式化数据
- **Markdown**: 人类友好的格式化报告

### 输入验证

使用 Pydantic BaseModel 进行严格的输入验证:

- 类型检查 (type validation)
- 范围验证 (range validation)
- 格式验证 (format validation)
- 必填字段检查 (required field validation)

## 依赖项 (Dependencies)

- `mcp>=1.0.0` - MCP 协议框架
- `pydantic>=2.0.0` - 数据验证
- `pandas>=2.0.0` - 数据处理
- `numpy>=1.24.0` - 数值计算
- `scipy>=1.11.0` - 科学计算
- `diskcache>=5.6.0` - 缓存
- `python-dotenv>=1.0.0` - 环境变量

## 测试 (Testing)

```bash
# 运行服务器测试
python test_server.py

# 运行单元测试
pytest tests/

# 运行覆盖率测试
pytest --cov=server tests/
```

## 项目结构 (Project Structure)

```
a-share-portfolio/
├── server.py              # 主服务器实现
├── config.py              # 配置管理
├── pyproject.toml         # 项目依赖
├── test_server.py         # 测试脚本
├── README.md              # 项目文档
├── cache/                 # 缓存目录
└── tests/                 # 单元测试
```

## 风险警告 (Risk Warnings)

⚠️ **重要提示**:

1. **历史表现不代表未来**: 所有指标基于历史数据,不能准确预测未来表现
2. **VaR 假设正态分布**: 实际尾部风险可能高于VaR预测
3. **相关性变化**: 市场压力期间股票相关性可能急剧上升
4. **A股特殊性**: 涨跌停板、散户主导等因素影响风险度量

## 使用建议 (Best Practices)

1. **定期分析**: 建议每周或每月重新评估组合风险
2. **设置止损**: 根据最大回撤设置合理的止损点
3. **分散投资**: 保持适度的行业和个股多样化
4. **记录交易**: 详细记录每笔交易以准确计算绩效
5. **对比基准**: 将绩效与基准指数进行比较

## 技术支持 (Support)

- GitHub Issues: https://github.com/your-repo/a-share-portfolio/issues
- 文档: 见 `/docs` 目录
- 邮件: support@example.com

## 许可证 (License)

MIT License - 详见 LICENSE 文件

## 更新日志 (Changelog)

### v1.0.0 (2024-01-09)
- ✅ 初始版本发布
- ✅ 4个核心分析工具实现
- ✅ 支持 JSON 和 Markdown 输出
- ✅ 完整的输入验证
- ✅ 详细的文档和示例
