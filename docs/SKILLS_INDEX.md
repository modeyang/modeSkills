# 技能总览索引 - Skills Index

**创建时间**: 2026-03-06  
**版本**: v1.0  
**技能总数**: 88 个

---

## 📊 统计概览

| 分类 | 技能数量 | 百分比 | 有 README | 无 README | 评估状态 |
|------|---------|--------|----------|----------|---------|
| 01-investment | 29 | 33% | 2 | 27 | 部分评估 |
| 02-content-extraction | 15 | 17% | 6 | 9 | 部分评估 |
| 03-agent-framework | 5 | 6% | 2 | 3 | 部分评估 |
| 04-content-creation | 11 | 12% | 1 | 10 | 待评估 |
| 05-mcp-tools | 3 | 3% | 0 | 3 | 待评估 |
| 06-utilities | 24 | 27% | 5 | 19 | 待评估 |
| 07-other | 1 | 1% | 1 | 0 | 待评估 |
| **总计** | **88** | **100%** | **17** | **71** | **6 个已评估** |

---

## 🏆 技能评级

### S 级 (90-100 分) - 生产就绪

| 技能名称 | 分类 | 评分 | 特点 |
|---------|------|------|------|
| [adata](01-investment/adata/) | 01-investment | 92 | 功能全面，文档完善，标杆技能 |

### A 级 (80-89 分) - 良好

| 技能名称 | 分类 | 评分 | 特点 |
|---------|------|------|------|
| [douyin-extractor](02-content-extraction/douyin-extractor/) | 02-content-extraction | 86 | 文档完善，多种解析方式 |
| [invest-master](01-investment/invest-master/) | 01-investment | 83 | 量化交易框架，功能完整 |

### B 级 (70-79 分) - 可用

| 技能名称 | 分类 | 评分 | 特点 |
|---------|------|------|------|
| [mp-article-exporter](02-content-extraction/mp-article-exporter/) | 02-content-extraction | 78 | 公众号文章导出，需改进文档 |

### D 级 (<60 分) - 需要重构/废弃

| 技能名称 | 分类 | 评分 | 状态 |
|---------|------|------|------|
| stock_analysis_skill | - | 32 | 已废弃，移动到 deprecated_skills/ |

### 未评估技能

**82 个技能待评估** - 需要在阶段四完成评估

---

## 📁 分类详细列表

### 01-investment (投资分析类) - 29 个技能

**用途**: 股票分析、量化交易、投资决策

| # | 技能名称 | 评分 | 等级 | README | 说明 |
|---|---------|------|------|--------|------|
| 1 | adata | 92 | S | ✅ | A 股数据获取，标杆技能 |
| 2 | analyze | - | - | ❌ | 个股深度分析 |
| 3 | a-stock-news-analyzer | - | - | ❌ | A 股新闻分析 |
| 4 | a-stock-test-framework | - | - | ❌ | 股票技能测试框架 |
| 5 | brief | - | - | ❌ | 投资简报生成 |
| 6 | china-stock-analysis | - | - | ❌ | A 股价值投资分析 |
| 7 | committee | - | - | ❌ | 多模型投资委员会 |
| 8 | huagong-price | - | - | ❌ | 化工产品价格数据 |
| 9 | invest-master | 83 | A | ❌ | 量化交易基础设施 |
| 10 | jvquant | - | - | ❌ | 量化交易框架 |
| 11 | MarketSentimentSkill | - | - | ❌ | 市场情绪分析 |
| 12 | MarketTimingAnalyzer | - | - | ❌ | 市场时机分析 |
| 13 | PortfolioOptimizationSkill | - | - | ❌ | 投资组合优化 |
| 14 | pywencai-skill | - | - | ❌ | 同花顺问财查询 |
| 15 | review | - | - | ❌ | 周期性复盘分析 |
| 16 | RiskManagementSkill | - | - | ❌ | 风险管理 |
| 17 | scan | - | - | ❌ | 市场扫描与推荐 |
| 18 | sector-hotness-analysis | - | - | ❌ | 板块热度分析 |
| 19 | stock-analyst | - | - | ❌ | 股票技术分析 |
| 20 | stock-txapi | - | - | ❌ | 腾讯股票 API 封装 |
| 21 | technical-analysis | - | - | ❌ | 技术指标计算 |
| 22 | trade | - | - | ❌ | 交易记录 |
| 23 | xtdata | - | - | ❌ | XtData 数据处理 |
| 24 | xtquant | - | - | ✅ | XtQuant 量化交易 |
| 25 | TechnicalAnalysisSkill | - | - | ❌ | 技术分析专家 |
| 26 | TradePatternAnalysisSkill | - | - | ❌ | 交易模式分析 |
| 27 | stock_analysis_skill | 32 | D | ❌ | 已废弃 |
| 28 | stock-finance-analyze | - | - | ❌ | 股票财务分析 |
| 29 | a-stock-news-analyzer | - | - | ❌ | A 股新闻分析 |

**小计**: 29 个技能  
**文档化**: 2/29 (6.9%)  
**已评估**: 4 个

---

### 02-content-extraction (内容提取类) - 15 个技能

**用途**: 视频解析、文章抓取、内容提取

| # | 技能名称 | 评分 | 等级 | README | 说明 |
|---|---------|------|------|--------|------|
| 1 | bilibili-parser | - | - | ❌ | B 站视频解析 |
| 2 | douyin | - | - | ❌ | 抖音视频下载 |
| 3 | douyin-extractor | 86 | A | ✅ | 抖音视频提取 |
| 4 | douyin-monitor | - | - | ✅ | 抖音博主监控 |
| 5 | douyin-parser | - | - | ❌ | 抖音链接解析 |
| 6 | mp-article-exporter | 78 | B | ❌ | 公众号文章导出 |
| 7 | ocr-document-processor | - | - | ❌ | OCR 文档处理 |
| 8 | video-generation | - | - | ❌ | 视频生成 |
| 9 | video-parser-universal | - | - | ❌ | 统一视频解析 |
| 10 | wanyi-watermark | - | - | ❌ | 去水印 + 文本转写 |
| 11 | wechat-article-extractor | - | - | ❌ | 微信文章提取 |
| 12 | wechat-article-fetcher | - | - | ❌ | 微信公众号抓取 |
| 13 | youtube-ai-digest | - | - | ✅ | YouTube AI 摘要 |
| 14 | youtube-parser | - | - | ❌ | YouTube 视频解析 |
| 15 | xiaohongshu-parser | - | - | ❌ | 小红书链接解析 |

**小计**: 15 个技能  
**文档化**: 4/15 (26.7%)  
**已评估**: 2 个

---

### 03-agent-framework (Agent 框架类) - 5 个技能

**用途**: Agent 架构、多 Agent 协作

| # | 技能名称 | 评分 | 等级 | README | 说明 |
|---|---------|------|------|--------|------|
| 1 | agent-browser | - | - | ❌ | 浏览器 Agent |
| 2 | multi-agent | - | - | ❌ | 多 Agent 管理 |
| 3 | planning-with-files | - | - | ❌ | 文件规划 Agent |
| 4 | proactive-agent-1-2-4 | - | - | ✅ | 主动代理模式 |
| 5 | self-improving-agent | - | - | ❌ | 自我改进 Agent |

**小计**: 5 个技能  
**文档化**: 1/5 (20%)  
**已评估**: 0 个

---

### 04-content-creation (内容创作类) - 11 个技能

**用途**: 内容生成、设计、发布

| # | 技能名称 | 评分 | 等级 | README | 说明 |
|---|---------|------|------|--------|------|
| 1 | ASR | - | - | ❌ | 语音识别 |
| 2 | canvas-design | - | - | ❌ | Canvas 设计 |
| 3 | flashcard-generator | - | - | ❌ | 抽认卡生成 |
| 4 | frontend-design | - | - | ❌ | 前端设计 |
| 5 | geo-article-writer | - | - | ❌ | 地理文章写作 |
| 6 | huashu-wechat-creation | - | - | ❌ | 华数微信创建 |
| 7 | image-generation | - | - | ❌ | 图像生成 |
| 8 | markdown-to-wechat | - | - | ✅ | Markdown 转微信 |
| 9 | md2wechat | - | - | ❌ | Markdown 转微信 |
| 10 | TTS | - | - | ❌ | 语音合成 |
| 11 | video-generation | - | - | ❌ | 视频生成 |

**小计**: 11 个技能  
**文档化**: 1/11 (9.1%)  
**已评估**: 0 个

---

### 05-mcp-tools (MCP 工具类) - 3 个技能

**用途**: MCP 相关工具

| # | 技能名称 | 评分 | 等级 | README | 说明 |
|---|---------|------|------|--------|------|
| 1 | mcp-add | - | - | ❌ | MCP 添加 |
| 2 | mcp-builder | - | - | ❌ | MCP 构建器 |
| 3 | mcp-del | - | - | ❌ | MCP 删除 |

**小计**: 3 个技能  
**文档化**: 0/3 (0%)  
**已评估**: 0 个

---

### 06-utilities (通用工具类) - 24 个技能

**用途**: 搜索、阅读、管理等通用工具

| # | 技能名称 | 评分 | 等级 | README | 说明 |
|---|---------|------|------|--------|------|
| 1 | bird-cli | - | - | ❌ | X(Twitter) CLI |
| 2 | deep-reading | - | - | ❌ | 深度阅读 |
| 3 | evomap | - | - | ❌ | EvoMap |
| 4 | find-skills | - | - | ❌ | 发现安装 skills |
| 5 | gemini | - | - | ❌ | Gemini CLI |
| 6 | getnote-knowledge-base | - | - | ❌ | GetNote 知识库 |
| 7 | jina-reader | - | - | ❌ | Jina 网页读取 |
| 8 | json-canvas | - | - | ❌ | JSON Canvas |
| 9 | LLM | - | - | ❌ | LLM 工具 |
| 10 | notebooklm | - | - | ❌ | NotebookLM |
| 11 | obsidian-bases | - | - | ❌ | Obsidian Bases |
| 12 | obsidian-manager | - | - | ❌ | Obsidian 管理 |
| 13 | obsidian-markdown | - | - | ❌ | Obsidian Markdown |
| 14 | qmd | - | - | ❌ | Markdown 笔记搜索 |
| 15 | skill-add | - | - | ❌ | 技能添加 |
| 16 | skill-creator | - | - | ❌ | 技能创建 |
| 17 | skill-manager | - | - | ❌ | 技能管理 |
| 18 | skills-updater | - | - | ❌ | 技能更新 |
| 19 | skill-vetter | - | - | ❌ | 技能审核 |
| 20 | tavily-search | - | - | ❌ | Tavily 搜索 |
| 21 | tikhub-api | - | - | ❌ | TikHub API |
| 22 | web-reader | - | - | ❌ | 网页读取 |
| 23 | web-search | - | - | ❌ | 网页搜索 |
| 24 | zlibrary-to-notebooklm | - | - | ❌ | ZLibrary 转换 |

**小计**: 24 个技能  
**文档化**: 0/24 (0%)  
**已评估**: 0 个

---

### 07-other (其他技能) - 1 个技能

**用途**: 未分类技能

| # | 技能名称 | 评分 | 等级 | README | 说明 |
|---|---------|------|------|--------|------|
| 1 | weixin-article | - | - | ✅ | 微信文章 |

**小计**: 1 个技能  
**文档化**: 1/1 (100%)  
**已评估**: 0 个

---

## 🔍 快速查找

### 按功能查找

**股票数据获取**:
- adata (S 级) ⭐ 推荐
- xueqiu-extractor
- pywencai-skill
- stock-txapi

**抖音视频**:
- douyin-extractor (A 级) ⭐ 推荐
- douyin
- douyin-monitor
- douyin-parser

**微信公众号**:
- mp-article-exporter (B 级)
- wechat-article-extractor
- wechat-article-fetcher
- markdown-to-wechat
- md2wechat

**量化交易**:
- invest-master (A 级) ⭐ 推荐
- jvquant
- xtquant

**Agent 框架**:
- proactive-agent-1-2-4 ⭐ 推荐
- multi-agent
- self-improving-agent

**搜索工具**:
- tavily-search
- qmd
- web-search

---

## 📊 依赖关系统计

### Python 依赖

| 依赖包 | 使用技能数 | 技能列表 |
|--------|-----------|---------|
| requests | ~20 | 大部分技能 |
| pandas | ~10 | 投资分析类 |
| beautifulsoup4 | ~5 | 内容提取类 |
| adata | 1 | adata |
| akshare | 1 | china-stock-analysis |
| pysnowball | 1 | xueqiu-extractor |
| pywencai | 1 | pywencai-skill |

### Node.js 依赖

| 依赖包 | 使用技能数 | 技能列表 |
|--------|-----------|---------|
| you-get | 1 | bilibili-parser |
| yt-dlp | 2 | douyin-extractor, youtube-parser |

---

## 📈 评估进度

### 已完成评估 (6 个)
- ✅ adata (S 级)
- ✅ douyin-extractor (A 级)
- ✅ invest-master (A 级)
- ✅ mp-article-exporter (B 级)
- ✅ stock_analysis_skill (D 级，已废弃)

### 待评估 (82 个)
- 🔄 01-investment: 25 个
- 🔄 02-content-extraction: 13 个
- 🔄 03-agent-framework: 5 个
- 🔄 04-content-creation: 11 个
- 🔄 05-mcp-tools: 3 个
- 🔄 06-utilities: 24 个
- 🔄 07-other: 1 个

---

## 🎯 下一步行动

### 优先级排序

**🔴 高优先级** - 补充 S/A 级技能文档
- [ ] 为 adata 创建最佳实践文档
- [ ] 为 douyin-extractor 创建最佳实践文档
- [ ] 为 invest-master 创建最佳实践文档

**🟡 中优先级** - 改进 B 级技能
- [ ] 为 mp-article-exporter 补充 README
- [ ] 优化 mp-article-exporter 代码质量

**🟢 低优先级** - 评估其他技能
- [ ] 评估 01-investment 剩余技能
- [ ] 评估 02-content-extraction 剩余技能
- [ ] 评估其他分类技能

---

## 📞 使用指南

### 查找技能

```bash
# 按分类查找
ls skills-unified/01-investment/

# 搜索特定技能
find skills-unified/ -name "*douyin*"

# 查看技能详情
cat skills-unified/01-investment/adata/SKILL.md
```

### 添加新技能

1. 确定技能分类
2. 在对应目录创建文件夹
3. 使用标准模板创建 SKILL.md
4. 添加依赖文件
5. 提交 git

### 更新技能

1. 更新代码
2. 更新 SKILL.md 版本号
3. 更新 CHANGELOG.md
4. 提交 git

---

*创建时间：2026-03-06*  
*最后更新：2026-03-06*  
*版本：v1.0*
