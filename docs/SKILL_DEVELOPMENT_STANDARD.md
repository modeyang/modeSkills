# 技能开发规范 - Skill Development Standard

**版本**: v1.0  
**创建时间**: 2026-03-06  
**适用对象**: 技能开发者、贡献者

---

## 📋 目录结构规范

### 标准技能目录

```
<skill-name>/
├── SKILL.md              # 必需 - 技能主文档
├── README.md             # 推荐 - 使用说明
├── requirements.txt      # Python 依赖（如有）
├── package.json          # Node.js 依赖（如有）
├── skill.json            # 技能元数据
├── src/                  # 源代码目录
│   ├── main.py
│   └── utils.py
├── examples/             # 示例代码
│   └── demo.py
├── tests/                # 测试代码
│   └── test_main.py
├── docs/                 # 额外文档
│   └── API.md
└── .env.example          # 环境变量示例
```

### 文件命名规范

**文件名**:
- 使用短横线命名（kebab-case）
- 示例：`skill-name`, `main-script.py`

**目录名**:
- 使用短横线命名
- 示例：`china-stock-analysis`

**避免**:
- ❌ 驼峰命名：`StockAnalysis`
- ❌ 下划线命名：`stock_analysis`
- ✅ 短横线：`stock-analysis`

---

## 📝 文档规范

### SKILL.md 必需部分

```markdown
# {技能名称}

{一句话描述}

## 功能描述
{详细描述}

## 安装依赖
{安装命令}

## 使用方法
{使用示例}

## 注意事项
⚠️ {重要提示}
```

### README.md 推荐部分

```markdown
# {技能名称}

## 简介
{技能简介}

## 快速开始
{5 分钟上手指南}

## 功能特性
- 特性 1
- 特性 2

## 使用示例
{代码示例}

## 配置说明
{环境变量和配置}

## 常见问题
Q: 问题？
A: 回答。

## 贡献指南
{如何贡献}

## 许可证
{许可证类型}
```

---

## 💻 代码规范

### Python 代码规范

**遵循 PEP 8**:

```python
# ✅ 好的命名
def get_stock_price(stock_code: str) -> float:
    """获取股票价格"""
    pass

# ❌ 不好的命名
def getdata(c):
    pass
```

**文档字符串**:
```python
def calculate_macd(prices: list, period: int = 12) -> dict:
    """
    计算 MACD 指标
    
    Args:
        prices: 价格列表
        period: 周期，默认 12
        
    Returns:
        包含 MACD 值的字典
        
    Raises:
        ValueError: 当价格数据不足时
    """
    pass
```

### Node.js 代码规范

**遵循 ESLint 标准**:

```javascript
// ✅ 好的命名
async function fetchStockData(stockCode) {
  // 实现
}

// ❌ 不好的命名
async function fetch(c) {
  // 实现
}
```

**使用 JSDoc**:
```javascript
/**
 * 获取股票数据
 * @param {string} stockCode - 股票代码
 * @returns {Promise<Object>} 股票数据
 */
async function fetchStockData(stockCode) {
  // 实现
}
```

---

## 🔧 依赖管理规范

### Python 依赖

**requirements.txt 格式**:
```txt
# 核心依赖
adata==0.5.0
pandas>=1.5.0
requests>=2.28.0

# 可选依赖
# beautifulsoup4>=4.11.0  # HTML 解析
```

**版本锁定**:
```txt
# ✅ 推荐 - 锁定版本
pandas==1.5.3

# ⚠️ 谨慎 - 最小版本
pandas>=1.5.0

# ❌ 避免 - 不指定版本
pandas
```

### Node.js 依赖

**package.json 格式**:
```json
{
  "dependencies": {
    "axios": "^1.4.0",
    "cheerio": "1.0.0-rc.12"
  },
  "devDependencies": {
    "eslint": "^8.0.0"
  }
}
```

---

## 🧪 测试规范

### 测试目录结构

```
tests/
├── test_main.py          # 主功能测试
├── test_utils.py         # 工具函数测试
├── test_api.py           # API 测试
└── fixtures/             # 测试数据
    └── sample_data.json
```

### 测试用例规范

**Python (pytest)**:
```python
def test_get_stock_price():
    """测试获取股票价格"""
    result = get_stock_price('600519')
    assert result > 0
    assert isinstance(result, float)

def test_invalid_stock_code():
    """测试无效股票代码"""
    with pytest.raises(ValueError):
        get_stock_price('INVALID')
```

**测试覆盖率要求**:
- S 级技能：>80%
- A 级技能：>60%
- B 级技能：>40%

---

## 📦 版本管理规范

### 版本号格式

遵循语义化版本（Semantic Versioning）:

```
主版本号。次版本号。修订号
Major.Minor.Patch
```

**示例**:
- `1.0.0` - 初始版本
- `1.0.1` - Bug 修复
- `1.1.0` - 新功能（向后兼容）
- `2.0.0` - 不兼容的 API 变更

### 更新日志格式

**CHANGELOG.md**:
```markdown
# 更新日志

## [1.1.0] - 2026-03-06

### Added
- 新增功能 1
- 新增功能 2

### Changed
- 改进功能 3

### Fixed
- 修复 Bug 1
- 修复 Bug 2

### Removed
- 移除废弃功能
```

---

## 🎯 代码审查清单

### 提交前检查

**代码质量**:
- [ ] 遵循命名规范
- [ ] 代码有注释
- [ ] 无硬编码
- [ ] 错误处理完善

**文档**:
- [ ] SKILL.md 完整
- [ ] README.md 清晰
- [ ] 示例可运行
- [ ] 依赖说明完整

**测试**:
- [ ] 有测试用例
- [ ] 测试通过
- [ ] 覆盖率达标

**依赖**:
- [ ] 依赖列表完整
- [ ] 版本号明确
- [ ] 无多余依赖

### 审查流程

1. **自检** - 使用审查清单自我检查
2. **提交 PR** - 包含详细说明
3. **代码审查** - 等待审核
4. **修改完善** - 根据反馈修改
5. **合并** - 审核通过合并

---

## 📊 技能评级标准

### S 级 (90-100 分)

**要求**:
- ✅ 功能完整，经过生产验证
- ✅ 文档完善（SKILL.md + README.md）
- ✅ 代码规范，有注释
- ✅ 测试覆盖率 >80%
- ✅ 依赖管理完善

**特权**:
- 作为标杆技能
- 优先推广使用

### A 级 (80-89 分)

**要求**:
- ✅ 功能完整
- ✅ 文档基本完整
- ✅ 代码质量良好
- ✅ 测试覆盖率 >60%

**特权**:
- 优先使用
- 持续优化

### B 级 (70-79 分)

**要求**:
- ✅ 核心功能可用
- ⚠️ 文档不够完整
- ⚠️ 代码质量一般
- ⚠️ 测试覆盖率 >40%

**要求**:
- 制定改进计划

### C 级 (60-69 分)

**问题**:
- ❌ 功能不完整
- ❌ 文档缺失
- ❌ 代码质量差

**处理**:
- 限制使用
- 优先重构

### D 级 (<60 分)

**问题**:
- ❌ 无法正常使用
- ❌ 无文档
- ❌ 代码混乱

**处理**:
- 废弃或删除

---

## 🚀 发布流程

### 发布前准备

1. **更新版本号**
   ```bash
   # 更新 skill.json 中的版本
   vim skill.json
   ```

2. **更新文档**
   ```bash
   # 更新 SKILL.md 版本历史
   # 更新 CHANGELOG.md
   ```

3. **运行测试**
   ```bash
   # 运行所有测试
   pytest tests/
   ```

4. **代码审查**
   ```bash
   # 运行代码检查
   pylint src/
   ```

### 发布步骤

1. **提交代码**
   ```bash
   git add .
   git commit -m "release: v1.1.0 - 新功能描述"
   ```

2. **打标签**
   ```bash
   git tag v1.1.0
   git push origin v1.1.0
   ```

3. **发布说明**
   - 创建 Release
   - 编写发布说明
   - 上传附件（如有）

---

## 📞 支持和反馈

### 文档资源

- **标准模板**: `STANDARD_SKILL_TEMPLATE.md`
- **使用指南**: `SKILLS_USER_GUIDE.md`
- **评价体系**: `SKILL_EVALUATION_SYSTEM.md`

### 问题反馈

1. 查看文档
2. 搜索 Issue
3. 创建 Issue
4. 提交 PR

### 贡献代码

1. Fork 仓库
2. 创建分支
3. 开发功能
4. 提交 PR
5. 代码审查
6. 合并

---

*版本：v1.0*  
*创建时间：2026-03-06*  
*最后更新：2026-03-06*
