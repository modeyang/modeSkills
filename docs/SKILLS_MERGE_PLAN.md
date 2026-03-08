# 技能融合计划 - modeSkills 目录整合

## 📊 当前状态

### 目录结构
- **主技能目录**: `/root/modeSkills/skills/` (67 个技能)
- **TX 技能目录**: `/root/modeSkills/tx_skills/` (32 个技能)
- **总计**: 99 个技能需要评估和融合

### 目录对比分析

#### tx_skills 独有技能 (需要评估是否合并到 skills)
```
adata, analyze, brief, china-stock-analysis, committee, douyin, 
douyin-extractor, evomap, find-skills, frontend-design, huagong-price, 
invest-master, mp-article-exporter, multi-agent, ocr-document-processor, 
proactive-agent-1-2-4, pywencai-skill, qmd, review, scan, 
self-improving-agent, stock-analyst, stock-txapi, technical-analysis, 
tikhub-api, trade, wanyi-watermark, wechat-article-extractor, 
wechat-article-fetcher, xueqiu-extractor, a-stock-test-framework
```

#### skills 目录技能 (67 个)
```
agent-browser, ASR, a-stock-news-analyzer, a-stock-test-framework, 
bilibili-parser, bird-cli, canvas-design, deep-reading, douyin-extractor, 
douyin-monitor, douyin-parser, flashcard-generator, frontend-design, 
gemini, geo-article-writer, getnote-knowledge-base, huashu-wechat-creation, 
image-generation, invest-master, jina-reader, json-canvas, jvquant, LLM, 
markdown-to-wechat, MarketSentimentSkill, MarketTimingAnalyzer, mcp-add, 
mcp-builder, mcp-del, md2wechat, mp-article-exporter, multi-agent, 
notebooklm, obsidian-bases, obsidian-manager, obsidian-markdown, 
planning-with-files, PortfolioOptimizationSkill, proactive-agent-1-2-4, 
RiskManagementSkill, sector-hotness-analysis, ...
```

---

## 🎯 融合目标

1. **去重合并**: 识别并合并功能重复的技能
2. **统一标准**: 建立技能评价体系和质量标准
3. **优化结构**: 重新组织技能目录结构
4. **文档完善**: 为每个技能提供完整的 SKILL.md 文档
5. **版本管理**: 建立技能版本控制和更新机制

---

## 📋 评价体系设计

### 评分维度 (总分 100 分)

#### 1. 功能完整性 (25 分)
- [ ] 核心功能实现 (10 分)
- [ ] 边界情况处理 (5 分)
- [ ] 错误处理机制 (5 分)
- [ ] 功能可扩展性 (5 分)

#### 2. 代码质量 (25 分)
- [ ] 代码规范和可读性 (8 分)
- [ ] 模块化设计 (7 分)
- [ ] 注释和文档 (5 分)
- [ ] 无冗余代码 (5 分)

#### 3. 文档完善度 (20 分)
- [ ] SKILL.md 完整 (8 分)
- [ ] README.md 清晰 (5 分)
- [ ] 使用示例 (4 分)
- [ ] 依赖说明 (3 分)

#### 4. 实用性和稳定性 (20 分)
- [ ] 实际使用频率 (8 分)
- [ ] 运行稳定性 (7 分)
- [ ] 性能表现 (5 分)

#### 5. 维护性 (10 分)
- [ ] 易于更新和维护 (5 分)
- [ ] 依赖管理 (3 分)
- [ ] 测试覆盖 (2 分)

### 评级标准
- **S 级 (90-100 分)**: 生产就绪，推荐使用
- **A 级 (80-89 分)**: 良好，少量改进即可
- **B 级 (70-79 分)**: 可用，需要改进
- **C 级 (60-69 分)**: 基础功能，大量改进需要
- **D 级 (<60 分)**: 需要重构或废弃

---

## 🔄 去重评估矩阵

### 重复/相似技能识别

| 功能类别 | skills 目录 | tx_skills 目录 | 处理建议 |
|---------|------------|---------------|---------|
| 抖音视频提取 | douyin-extractor | douyin, douyin-extractor | 合并，保留功能更全的版本 |
| 公众号文章导出 | mp-article-exporter | mp-article-exporter | 对比版本，合并更新 |
| 投资分析框架 | invest-master | invest-master | 对比功能，合并 |
| 前端设计 | frontend-design | frontend-design | 对比版本，合并 |
| 多 Agent 管理 | multi-agent | multi-agent | 对比功能，合并 |
| 主动代理 | proactive-agent-1-2-4 | proactive-agent-1-2-4 | 对比版本，合并 |
| 自我改进 | self-improving-agent | self-improving-agent | 对比版本，合并 |
| 技术分析 | technical-analysis | technical-analysis | 对比功能，合并 |
| 股票分析 | - | china-stock-analysis, stock-analyst, analyze | 保留，补充到 skills |
| 雪球数据 | - | xueqiu-extractor | 保留，补充到 skills |
| 问财数据 | - | pywencai-skill | 保留，补充到 skills |
| Adata 数据 | - | adata | 保留，补充到 skills |
| 去水印服务 | - | wanyi-watermark | 保留，补充到 skills |
| 微信文章 | markdown-to-wechat, md2wechat | wechat-article-fetcher, wechat-article-extractor | 整合功能 |
| MCP 工具 | mcp-add, mcp-builder, mcp-del | - | 保留 |
| 量化交易 | jvquant | - | 保留 |
| 板块分析 | sector-hotness-analysis | - | 保留 |

---

## ✅ TODO List

### 阶段一：准备和评估 (Week 1)

#### 1.1 技能清单整理
- [ ] 1.1.1 创建完整技能清单 Excel/表格
- [ ] 1.1.2 为每个技能填写基本信息卡（名称、功能、依赖、作者、最后更新）
- [ ] 1.1.3 标注技能来源（skills 或 tx_skills）
- [ ] 1.1.4 初步标记重复/相似技能

#### 1.2 评价体系实施
- [ ] 1.2.1 制定评分细则文档
- [ ] 1.2.2 对 skills 目录 67 个技能进行评分
- [ ] 1.2.3 对 tx_skills 目录 32 个技能进行评分
- [ ] 1.2.4 生成评分报告和问题清单

#### 1.3 重复技能深度对比
- [ ] 1.3.1 对比 douyin-extractor (两个版本)
  - [ ] 功能对比
  - [ ] 代码质量对比
  - [ ] 文档完整性对比
  - [ ] 选择保留版本或合并
- [ ] 1.3.2 对比 mp-article-exporter (两个版本)
- [ ] 1.3.3 对比 invest-master (两个版本)
- [ ] 1.3.4 对比 frontend-design (两个版本)
- [ ] 1.3.5 对比 multi-agent (两个版本)
- [ ] 1.3.6 对比 proactive-agent (两个版本)
- [ ] 1.3.7 对比 self-improving-agent (两个版本)
- [ ] 1.3.8 对比 technical-analysis (两个版本)

### 阶段二：融合实施 (Week 2-3)

#### 2.1 创建统一技能目录结构
- [ ] 2.1.1 设计新的目录结构（按功能分类）
  ```
  /root/modeSkills/skills-unified/
  ├── 01-investment/        # 投资分析类
  │   ├── adata/
  │   ├── china-stock-analysis/
  │   ├── stock-analyst/
  │   ├── technical-analysis/
  │   ├── xueqiu-extractor/
  │   ├── pywencai-skill/
  │   └── ...
  ├── 02-content-extraction/ # 内容提取类
  │   ├── douyin-extractor/
  │   ├── wanyi-watermark/
  │   ├── mp-article-exporter/
  │   └── ...
  ├── 03-agent-framework/    # Agent 框架类
  │   ├── multi-agent/
  │   ├── proactive-agent/
  │   └── ...
  ├── 04-mcp-tools/          # MCP 工具类
  ├── 05-quant-trading/      # 量化交易类
  ├── 06-content-creation/   # 内容创作类
  └── 07-utilities/          # 工具类
  ```
- [ ] 2.1.2 创建目录结构
- [ ] 2.1.3 编写目录说明文档

#### 2.2 技能合并操作
- [ ] 2.2.1 合并 douyin-extractor
- [ ] 2.2.2 合并 mp-article-exporter
- [ ] 2.2.3 合并 invest-master
- [ ] 2.2.4 合并 frontend-design
- [ ] 2.2.5 合并 multi-agent
- [ ] 2.2.6 合并 proactive-agent
- [ ] 2.2.7 合并 self-improving-agent
- [ ] 2.2.8 合并 technical-analysis
- [ ] 2.2.9 整合微信相关文章工具

#### 2.3 独有技能迁移
- [ ] 2.3.1 迁移 tx_skills 独有技能到统一目录
  - [ ] adata
  - [ ] analyze
  - [ ] brief
  - [ ] china-stock-analysis
  - [ ] committee
  - [ ] douyin (如果与 extractor 不同)
  - [ ] evomap
  - [ ] huagong-price
  - [ ] ocr-document-processor
  - [ ] pywencai-skill
  - [ ] qmd
  - [ ] review
  - [ ] scan
  - [ ] stock-analyst
  - [ ] stock-txapi
  - [ ] tikhub-api
  - [ ] trade
  - [ ] wanyi-watermark
  - [ ] wechat-article-extractor
  - [ ] wechat-article-fetcher
  - [ ] xueqiu-extractor

#### 2.4 技能优化和改进
- [ ] 2.4.1 为 D 级技能制定改进计划或废弃
- [ ] 2.4.2 为 C 级技能补充文档和功能
- [ ] 2.4.3 为 B 级技能优化代码质量
- [ ] 2.4.4 为 A/S 级技能编写最佳实践文档

### 阶段三：文档和标准化 (Week 4)

#### 3.1 统一 SKILL.md 模板
- [ ] 3.1.1 设计标准 SKILL.md 模板
  ```markdown
  # 技能名称
  
  ## 功能描述
  ## 安装依赖
  ## 使用方法
  ## API 参考
  ## 示例代码
  ## 注意事项
  ## 版本历史
  ```
- [ ] 3.1.2 为所有技能更新 SKILL.md
- [ ] 3.1.3 检查依赖声明完整性

#### 3.2 创建技能索引
- [ ] 3.2.1 创建技能总览文档 (SKILLS_INDEX.md)
  - [ ] 按功能分类列表
  - [ ] 评分和评级
  - [ ] 快速查找表
  - [ ] 依赖关系图
- [ ] 3.2.2 创建技能使用指南
- [ ] 3.2.3 创建技能开发规范

#### 3.3 版本管理
- [ ] 3.3.1 为每个技能添加 version 字段
- [ ] 3.3.2 创建 CHANGELOG.md 模板
- [ ] 3.3.3 建立版本更新流程

### 阶段四：测试和验证 (Week 5)

#### 4.1 功能测试
- [ ] 4.1.1 对 S/A 级技能进行功能验证
- [ ] 4.1.2 测试合并后的技能功能完整性
- [ ] 4.1.3 记录测试报告

#### 4.2 集成测试
- [ ] 4.2.1 测试技能间的兼容性
- [ ] 4.2.2 测试依赖关系
- [ ] 4.2.3 测试与主系统的集成

#### 4.3 性能测试
- [ ] 4.3.1 测试关键技能的性能
- [ ] 4.3.2 优化性能瓶颈
- [ ] 4.3.3 记录性能基准

### 阶段五：部署和迁移 (Week 6)

#### 5.1 备份和迁移
- [ ] 5.1.1 备份原有 skills 和 tx_skills 目录
- [ ] 5.1.2 迁移到新的统一目录
- [ ] 5.1.3 更新所有引用路径

#### 5.2 配置更新
- [ ] 5.2.2 更新技能加载配置
- [ ] 5.2.3 更新文档中的路径引用
- [ ] 5.2.4 更新自动化脚本

#### 5.3 验证和回滚计划
- [ ] 5.3.1 验证所有技能正常工作
- [ ] 5.3.2 准备回滚方案
- [ ] 5.3.3 制定问题响应流程

---

## 📊 进度追踪

### 里程碑
- [ ] M1: 完成技能评估和评分 (Week 1 结束)
- [ ] M2: 完成技能合并和迁移 (Week 3 结束)
- [ ] M3: 完成文档标准化 (Week 4 结束)
- [ ] M4: 完成测试验证 (Week 5 结束)
- [ ] M5: 完成部署上线 (Week 6 结束)

### 风险点
1. **技能依赖复杂**: 某些技能可能有复杂的依赖关系
2. **功能冲突**: 合并时可能发现功能冲突
3. **文档缺失**: 部分技能可能缺少关键文档
4. **测试覆盖不足**: 某些技能可能缺乏测试

### 应对措施
- 建立依赖关系图
- 保留原始代码作为参考
- 优先补充核心文档
- 制定最小可用测试集

---

## 📁 输出文件清单

1. **技能清单**: `skills_inventory.xlsx` / `skills_inventory.md`
2. **评分报告**: `skills_evaluation_report.md`
3. **去重分析**: `deduplication_analysis.md`
4. **新目录结构**: `skills-unified/`
5. **技能索引**: `SKILLS_INDEX.md`
6. **开发规范**: `SKILL_DEVELOPMENT_STANDARD.md`
7. **测试报告**: `skills_test_report.md`
8. **迁移指南**: `MIGRATION_GUIDE.md`
9. **版本历史**: `CHANGELOG.md`

---

## 🎯 成功标准

- [ ] 所有技能完成评分和分级
- [ ] 重复技能 100% 合并或标记
- [ ] 统一目录结构建立完成
- [ ] 所有技能具备完整 SKILL.md
- [ ] 建立技能索引和查找系统
- [ ] 通过功能测试和集成测试
- [ ] 完成迁移并正常运行
- [ ] 建立持续维护机制

---

*创建时间：2026-03-06*
*最后更新：2026-03-06*
