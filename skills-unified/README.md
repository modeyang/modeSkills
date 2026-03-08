# 统一技能目录结构 - Unified Skills Directory

**创建时间**: 2026-03-06  
**目的**: 按功能分类组织所有技能，便于查找、维护和使用

---

## 📁 目录结构

```
skills-unified/
├── 01-investment/          # 投资分析类技能
├── 02-content-extraction/  # 内容提取类技能
├── 03-agent-framework/     # Agent 框架类技能
├── 04-content-creation/    # 内容创作类技能
├── 05-mcp-tools/           # MCP 工具类技能
├── 06-utilities/           # 通用工具类技能
├── 07-other/               # 其他技能
└── README.md               # 本文件
```

---

## 📊 分类说明

### 01-investment (投资分析类)

**用途**: 股票分析、量化交易、投资决策相关技能

**包含技能**:
- adata - A 股数据获取
- analyze - 个股深度分析
- china-stock-analysis - A 股价值投资分析
- stock-analyst - 股票技术分析
- stock-txapi - 腾讯股票 API 封装
- technical-analysis - 技术指标计算
- xueqiu-extractor - 雪球数据获取
- pywencai-skill - 同花顺问财查询
- invest-master - 量化交易基础设施
- jvquant - 量化交易框架
- sector-hotness-analysis - 板块热度分析
- MarketSentimentSkill - 市场情绪分析
- MarketTimingAnalyzer - 市场时机分析
- PortfolioOptimizationSkill - 投资组合优化
- RiskManagementSkill - 风险管理
- a-stock-news-analyzer - A 股新闻分析
- a-stock-test-framework - 股票技能测试框架
- brief - 投资简报生成
- committee - 多模型投资委员会
- review - 周期性复盘分析
- scan - 市场扫描与推荐
- trade - 交易记录
- huagong-price - 化工产品价格数据
- xtdata - XtData 数据处理
- xtquant - XtQuant 量化交易

**预期数量**: ~25 个技能

---

### 02-content-extraction (内容提取类)

**用途**: 从各种平台提取内容、解析视频、抓取文章等

**包含技能**:
- douyin-extractor - 抖音视频提取
- douyin - 抖音视频下载
- douyin-monitor - 抖音博主监控
- douyin-parser - 抖音链接解析
- wanyi-watermark - 去水印 + 文本转写
- mp-article-exporter - 公众号文章导出
- wechat-article-extractor - 微信文章提取
- wechat-article-fetcher - 微信公众号抓取
- bilibili-parser - B 站视频解析
- youtube-parser - YouTube 视频解析
- youtube-ai-digest - YouTube AI 内容摘要
- xiaohongshu-parser - 小红书链接解析
- ocr-document-processor - OCR 文档处理
- video-parser-universal - 统一视频解析

**预期数量**: ~15 个技能

---

### 03-agent-framework (Agent 框架类)

**用途**: Agent 架构、多 Agent 协作、主动代理等框架性技能

**包含技能**:
- multi-agent - 多 Agent 管理
- proactive-agent-1-2-4 - 主动代理模式
- self-improving-agent - 自我改进 Agent
- agent-browser - 浏览器 Agent
- planning-with-files - 文件规划 Agent

**预期数量**: ~5 个技能

---

### 04-content-creation (内容创作类)

**用途**: 内容生成、设计、发布等创作相关技能

**包含技能**:
- frontend-design - 前端设计
- image-generation - 图像生成
- video-generation - 视频生成
- flashcard-generator - 抽认卡生成
- geo-article-writer - 地理文章写作
- markdown-to-wechat - Markdown 转微信
- md2wechat - Markdown 转微信
- huashu-wechat-creation - 华数微信创建
- x-article-publisher - X(Twitter) 文章发布
- TTS - 语音合成
- ASR - 语音识别

**预期数量**: ~12 个技能

---

### 05-mcp-tools (MCP 工具类)

**用途**: MCP (Model Context Protocol) 相关工具

**包含技能**:
- mcp-builder - MCP 构建器
- mcp-add - MCP 添加
- mcp-del - MCP 删除

**预期数量**: 3 个技能

---

### 06-utilities (通用工具类)

**用途**: 通用工具、搜索、阅读、管理等

**包含技能**:
- find-skills - 发现和安装 skills
- qmd - Markdown 笔记搜索
- tavily-search - Tavily 网页搜索
- jina-reader - Jina 网页读取
- web-reader - 网页读取
- web-search - 网页搜索
- bird-cli - X(Twitter) CLI 工具
- json-canvas - JSON Canvas
- obsidian-manager - Obsidian 管理
- obsidian-bases - Obsidian Bases
- obsidian-markdown - Obsidian Markdown
- getnote-knowledge-base - GetNote 知识库
- notebooklm - NotebookLM
- zlibrary-to-notebooklm - ZLibrary 转 NotebookLM
- canvas-design - Canvas 设计
- LLM - LLM 工具
- gemini - Gemini CLI
- deep-reading - 深度阅读
- tikhub-api - TikHub API
- evomap - EvoMap

**预期数量**: ~20 个技能

---

### 07-other (其他技能)

**用途**: 未分类或特殊用途技能

**包含技能**:
- skill-creator - 技能创建工具
- skill-manager - 技能管理工具
- skill-add - 技能添加工具
- skills-updater - 技能更新工具
- skill-vetter - 技能审核工具

**预期数量**: ~5 个技能

---

## 🔄 迁移计划

### 阶段 1: 迁移 skills/ 目录 (已完成)
- [ ] 迁移 01-investment (16 个技能)
- [ ] 迁移 02-content-extraction (12 个技能)
- [ ] 迁移 03-agent-framework (5 个技能)
- [ ] 迁移 04-content-creation (10 个技能)
- [ ] 迁移 05-mcp-tools (3 个技能)
- [ ] 迁移 06-utilities (15 个技能)
- [ ] 迁移 07-other (5 个技能)

### 阶段 2: 迁移 tx_skills/ 目录 (独有技能)
- [ ] 迁移 01-investment (9 个技能)
  - analyze, brief, china-stock-analysis, committee, review, scan, stock-analyst, stock-txapi, trade
- [ ] 迁移 02-content-extraction (3 个技能)
  - douyin, wanyi-watermark, wechat-article-extractor, wechat-article-fetcher
- [ ] 迁移 03-agent-framework (0 个技能)
- [ ] 迁移 06-utilities (6 个技能)
  - find-skills, qmd, huagong-price, ocr-document-processor, tikhub-api, evomap

### 阶段 3: 清理和验证
- [ ] 验证所有技能迁移完成
- [ ] 删除旧的 skills/ 和 tx_skills/ 目录（备份后）
- [ ] 更新所有引用路径

---

## 📝 命名规范

### 目录命名
- 使用短横线命名（kebab-case）
- 添加数字前缀表示顺序
- 示例：`01-investment`, `02-content-extraction`

### 技能命名
- 统一使用短横线命名（kebab-case）
- 示例：`china-stock-analysis`, `mp-article-exporter`

### 文件命名
- `SKILL.md` - 技能主文档（必需）
- `README.md` - 使用说明（推荐）
- `requirements.txt` - Python 依赖
- `package.json` - Node.js 依赖
- `skill.json` - 技能元数据

---

## 🎯 使用指南

### 查找技能

```bash
# 查找投资分析类技能
ls skills-unified/01-investment/

# 查找内容提取类技能
ls skills-unified/02-content-extraction/

# 搜索特定技能
find skills-unified/ -name "*douyin*"
```

### 添加新技能

1. 确定技能分类
2. 在对应目录下创建技能文件夹
3. 创建 SKILL.md 和 README.md
4. 添加依赖文件（requirements.txt 或 package.json）

### 更新技能

1. 更新技能代码
2. 更新 SKILL.md 版本号
3. 更新 CHANGELOG.md
4. 提交 git 更新

---

## 📊 统计信息

| 分类 | 预期技能数 | 已迁移 | 待迁移 | 完成率 |
|------|-----------|--------|--------|--------|
| 01-investment | 25 | 0 | 25 | 0% |
| 02-content-extraction | 15 | 0 | 15 | 0% |
| 03-agent-framework | 5 | 0 | 5 | 0% |
| 04-content-creation | 12 | 0 | 12 | 0% |
| 05-mcp-tools | 3 | 0 | 3 | 0% |
| 06-utilities | 20 | 0 | 20 | 0% |
| 07-other | 5 | 0 | 5 | 0% |
| **总计** | **85** | **0** | **85** | **0%** |

---

## 🔗 相关文档

- [技能融合计划](../SKILLS_MERGE_PLAN.md)
- [技能清单](../SKILLS_INVENTORY.md)
- [评价体系](../SKILL_EVALUATION_SYSTEM.md)
- [评分细则](../EVALUATION_CRITERIA.md)

---

*创建时间：2026-03-06*  
*最后更新：2026-03-06*
