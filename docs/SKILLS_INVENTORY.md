# 技能清单 - Skills Inventory

> 用于记录所有技能的基本信息、评分和状态

---

## 📊 统计概览

| 目录 | 技能数量 | S 级 | A 级 | B 级 | C 级 | D 级 | 未评分 |
|------|---------|-----|-----|-----|-----|-----|--------|
| skills/ | 66 | 0 | 0 | 0 | 0 | 0 | 66 |
| tx_skills/ | 31 | 0 | 0 | 0 | 0 | 0 | 31 |
| **总计** | **97** | **0** | **0** | **0** | **0** | **0** | **97** |

### 分类统计
| 分类 | 技能数量 | 有 README | 无 README |
|------|---------|----------|----------|
| 01-投资分析 | 28 | 2 | 26 |
| 02-内容提取 | 25 | 6 | 19 |
| 03-Agent 框架 | 15 | 2 | 13 |
| 04-内容创作 | 5 | 1 | 4 |
| 05-MCP 工具 | 3 | 0 | 3 |
| 06-工具类 | 18 | 5 | 13 |
| 07-其他 | 3 | 1 | 2 |

### 重复技能识别 (2026-03-06)
已发现 **8 个重复技能**：

| # | 技能名称 | skills/ | tx_skills/ | 处理建议 |
|---|---------|---------|------------|---------|
| 1 | a-stock-test-framework | ✅ | ✅ | 对比合并 |
| 2 | douyin-extractor | ✅ | ✅ | 对比合并 |
| 3 | frontend-design | ✅ | ✅ | 对比合并 |
| 4 | invest-master | ✅ | ✅ | 对比合并 |
| 5 | mp-article-exporter | ✅ | ✅ | 对比合并 |
| 6 | multi-agent | ✅ | ✅ | 对比合并 |
| 7 | proactive-agent-1-2-4 | ✅ | ✅ | 对比合并 |
| 8 | technical-analysis | ✅ | ✅ | 对比合并 |

---

## 📋 技能详细清单

### 投资分析类 (Investment)

| # | 技能名称 | 来源目录 | 功能描述 | 依赖 | 版本 | 评分 | 等级 | 状态 | 备注 |
|---|---------|---------|---------|------|------|------|------|------|------|
| 1 | adata | tx_skills | A 股数据获取 | adata, proxy | - | - | - | 待评估 | |
| 2 | analyze | tx_skills | 个股深度分析 | - | - | - | - | 待评估 | |
| 3 | china-stock-analysis | tx_skills | A 股价值投资分析 | akshare | - | - | - | 待评估 | |
| 4 | stock-analyst | tx_skills | 股票技术分析 | - | - | - | - | 待评估 | |
| 5 | stock-txapi | tx_skills | 腾讯股票 API 封装 | - | - | - | - | 待评估 | |
| 6 | technical-analysis | tx_skills/skills | 技术指标计算 | - | - | - | - | 待评估 | 重复 |
| 7 | xueqiu-extractor | tx_skills | 雪球数据获取 | pysnowball | - | - | - | 待评估 | |
| 8 | pywencai-skill | tx_skills | 同花顺问财查询 | pywencai | - | - | - | 待评估 | |
| 9 | invest-master | tx_skills/skills | 量化交易基础设施 | jvQuant | - | - | - | 待评估 | 重复 |
| 10 | jvquant | skills | 量化交易框架 | - | - | - | - | 待评估 | |
| 11 | sector-hotness-analysis | skills | 板块热度分析 | - | - | - | - | 待评估 | |
| 12 | MarketSentimentSkill | skills | 市场情绪分析 | - | - | - | - | 待评估 | |
| 13 | MarketTimingAnalyzer | skills | 市场时机分析 | - | - | - | - | 待评估 | |
| 14 | PortfolioOptimizationSkill | skills | 投资组合优化 | - | - | - | - | 待评估 | |
| 15 | RiskManagementSkill | skills | 风险管理 | - | - | - | - | 待评估 | |
| 16 | a-stock-news-analyzer | skills | A 股新闻分析 | - | - | - | - | 待评估 | |
| 17 | a-stock-test-framework | skills/tx_skills | 股票技能测试框架 | - | - | - | - | 待评估 | 重复 |
| 18 | brief | tx_skills | 投资简报生成 | - | - | - | - | 待评估 | |
| 19 | committee | tx_skills | 多模型投资委员会 | - | - | - | - | 待评估 | |
| 20 | review | tx_skills | 周期性复盘分析 | - | - | - | - | 待评估 | |
| 21 | scan | tx_skills | 市场扫描与推荐 | - | - | - | - | 待评估 | |
| 22 | trade | tx_skills | 交易记录 | - | - | - | - | 待评估 | |
| 23 | huagong-price | tx_skills | 化工产品价格数据 | - | - | - | - | 待评估 | |
| 24 | evomap | tx_skills | - | - | - | - | - | 待评估 | 需了解功能 |

### 内容提取类 (Content Extraction)

| # | 技能名称 | 来源目录 | 功能描述 | 依赖 | 版本 | 评分 | 等级 | 状态 | 备注 |
|---|---------|---------|---------|------|------|------|------|------|------|
| 25 | douyin-extractor | skills/tx_skills | 抖音视频提取 | - | - | - | - | 待评估 | 重复 |
| 26 | douyin | tx_skills | 抖音视频下载 | - | - | - | - | 待评估 | |
| 27 | wanyi-watermark | tx_skills | 去水印 + 文本转写 | dashscope | - | - | - | 待评估 | |
| 28 | mp-article-exporter | skills/tx_skills | 公众号文章导出 | - | - | - | - | 待评估 | 重复 |
| 29 | wechat-article-extractor | tx_skills | 微信文章提取 | - | - | - | - | 待评估 | |
| 30 | wechat-article-fetcher | tx_skills | 微信公众号抓取 | - | - | - | - | 待评估 | |
| 31 | douyin-monitor | skills | 抖音监控 | - | - | - | - | 待评估 | |
| 32 | douyin-parser | skills | 抖音解析 | - | - | - | - | 待评估 | |
| 33 | bilibili-parser | skills | B 站解析 | - | - | - | - | 待评估 | |
| 34 | ocr-document-processor | tx_skills | OCR 文档处理 | - | - | - | - | 待评估 | |
| 35 | tikhub-api | tx_skills | TikHub API | - | - | - | - | 待评估 | |

### Agent 框架类 (Agent Framework)

| # | 技能名称 | 来源目录 | 功能描述 | 依赖 | 版本 | 评分 | 等级 | 状态 | 备注 |
|---|---------|---------|---------|------|------|------|------|------|------|
| 36 | multi-agent | skills/tx_skills | 多 Agent 管理 | - | - | - | - | 待评估 | 重复 |
| 37 | proactive-agent-1-2-4 | skills/tx_skills | 主动代理模式 | - | - | - | - | 待评估 | 重复 |
| 38 | self-improving-agent | skills/tx_skills | 自我改进 Agent | - | - | - | - | 待评估 | 重复 |
| 39 | agent-browser | skills | 浏览器 Agent | - | - | - | - | 待评估 | |
| 40 | planning-with-files | skills | 文件规划 Agent | - | - | - | - | 待评估 | |

### 内容创作类 (Content Creation)

| # | 技能名称 | 来源目录 | 功能描述 | 依赖 | 版本 | 评分 | 等级 | 状态 | 备注 |
|---|---------|---------|---------|------|------|------|------|------|------|
| 41 | frontend-design | skills/tx_skills | 前端设计 | - | - | - | - | 待评估 | 重复 |
| 42 | markdown-to-wechat | skills | Markdown 转微信 | - | - | - | - | 待评估 | |
| 43 | md2wechat | skills | Markdown 转微信 | - | - | - | - | 待评估 | 可能重复 |
| 44 | huashu-wechat-creation | skills | 华数微信创建 | - | - | - | - | 待评估 | |
| 45 | geo-article-writer | skills | 地理文章写作 | - | - | - | - | 待评估 | |
| 46 | flashcard-generator | skills | 抽认卡生成 | - | - | - | - | 待评估 | |
| 47 | image-generation | skills | 图像生成 | - | - | - | - | 待评估 | |

### MCP 工具类 (MCP Tools)

| # | 技能名称 | 来源目录 | 功能描述 | 依赖 | 版本 | 评分 | 等级 | 状态 | 备注 |
|---|---------|---------|---------|------|------|------|------|------|------|
| 48 | mcp-builder | skills | MCP 构建器 | - | - | - | - | 待评估 | |
| 49 | mcp-add | skills | MCP 添加 | - | - | - | - | 待评估 | |
| 50 | mcp-del | skills | MCP 删除 | - | - | - | - | 待评估 | |

### 工具类 (Utilities)

| # | 技能名称 | 来源目录 | 功能描述 | 依赖 | 版本 | 评分 | 等级 | 状态 | 备注 |
|---|---------|---------|---------|------|------|------|------|------|------|
| 51 | find-skills | skills/tx_skills | 发现安装 skills | clawhub | - | - | - | 待评估 | 重复 |
| 52 | qmd | tx_skills | Markdown 笔记搜索 | bun, sqlite | - | - | - | 待评估 | |
| 53 | bird-cli | skills | Bird CLI 工具 | - | - | - | - | 待评估 | |
| 54 | json-canvas | skills | JSON Canvas | - | - | - | - | 待评估 | |
| 55 | obsidian-manager | skills | Obsidian 管理 | - | - | - | - | 待评估 | |
| 56 | obsidian-bases | skills | Obsidian Bases | - | - | - | - | 待评估 | |
| 57 | obsidian-markdown | skills | Obsidian Markdown | - | - | - | - | 待评估 | |
| 58 | getnote-knowledge-base | skills | GetNote 知识库 | - | - | - | - | 待评估 | |
| 59 | notebooklm | skills | NotebookLM | - | - | - | - | 待评估 | |
| 60 | jina-reader | skills | Jina Reader | - | - | - | - | 待评估 | |
| 61 | canvas-design | skills | Canvas 设计 | - | - | - | - | 待评估 | |
| 62 | ASR | skills | 语音识别 | - | - | - | - | 待评估 | |
| 63 | LLM | skills | LLM 工具 | - | - | - | - | 待评估 | |
| 64 | gemini | skills | Gemini CLI | - | - | - | - | 待评估 | |
| 65 | deep-reading | skills | 深度阅读 | - | - | - | - | 待评估 | |

---

## 🆕 新增技能 (2026-03-08)

已完成以下新技能的迁移和分类：

### 核心迁移
| # | 技能名称 | 新位置 | 原始来源 | 状态 |
|---|---------|-------|---------|------|
| 1 | a-share-stock-dossier | 01-investment | skills/ | ✅ 已迁移 |
| 2 | a-stock-trading-assistant | 01-investment | skills/ | ✅ 已迁移 |
| 3 | hhxg-market | 01-investment | skills/ | ✅ 已迁移 |
| 4 | bibigpt-skill | 02-content-extraction | skills/ | ✅ 已迁移 |
| 5 | humanizer | 04-content-creation | skills/ | ✅ 已迁移 |
| 6 | x-article-publisher | 04-content-creation | skills/ | ✅ 已迁移 |
| 7 | VLM | 06-utilities | skills/ | ✅ 已迁移 |
| 8 | browser-cookie-helper | 06-utilities | skills/ | ✅ 已迁移 |
| 9 | manus | 06-utilities | skills/ | ✅ 已迁移 |
| 10 | clawsec | 08-security | skills/ | ✅ 已迁移 |
| 11 | union-search-skill | 06-utilities | skills/ | ✅ 已迁移 |
| 12 | markdown-convert | 06-utilities | skills/ | ✅ 已迁移 |
| 13 | seedance-prompt | 07-other | skills/ | ✅ 已迁移 |

### 清理与归档
- **skills/**: 已清理所有技能文件夹，仅保留配置和文档。
- **tx_skills/**: 已确认所有技能均已合并至 unified 目录，清理了原始副本。
- **getnote**: 已处理版本冲突，保留了最新的 `getnote-knowledge-base`。
- **self-improving-agent**: 已清理重复副本。

**注**：其他在 `skills/` 中发现的重复技能（如 `flashcard-generator`, `frontend-design` 等）已通过比对确认为重复，并清理了 `skills/` 中的冗余副本。

---

## 🔍 重复技能对比清单

以下技能在两个目录中重复存在，需要深度对比和合并：

| # | 技能名称 | skills 版本 | tx_skills 版本 | 对比状态 | 合并决策 | 负责人 | 完成日期 |
|---|---------|------------|---------------|---------|---------|--------|---------|
| 1 | douyin-extractor | `/skills/douyin-extractor/` | `/tx_skills/douyin-extractor/` | 未开始 | 待定 | - | - |
| 2 | mp-article-exporter | `/skills/mp-article-exporter/` | `/tx_skills/mp-article-exporter/` | 未开始 | 待定 | - | - |
| 3 | invest-master | `/skills/invest-master/` | `/tx_skills/invest-master/` | 未开始 | 待定 | - | - |
| 4 | frontend-design | `/skills/frontend-design/` | `/tx_skills/frontend-design/` | 未开始 | 待定 | - | - |
| 5 | multi-agent | `/skills/multi-agent/` | `/tx_skills/multi-agent/` | 未开始 | 待定 | - | - |
| 6 | proactive-agent-1-2-4 | `/skills/proactive-agent-1-2-4/` | `/tx_skills/proactive-agent-1-2-4/` | 未开始 | 待定 | - | - |
| 7 | self-improving-agent | `/skills/self-improving-agent/` | `/tx_skills/self-improving-agent/` | 未开始 | 待定 | - | - |
| 8 | technical-analysis | 待确认位置 | `/tx_skills/technical-analysis/` | 未开始 | 待定 | - | - |
| 9 | a-stock-test-framework | `/skills/a-stock-test-framework/` | `/tx_skills/a-stock-test-framework/` | 未开始 | 待定 | - | - |

---

## 📝 使用说明

### 字段说明

- **技能名称**: 技能的文件夹名称
- **来源目录**: 技能所在的原始目录 (skills/ 或 tx_skills/)
- **功能描述**: 技能的主要功能
- **依赖**: 运行该技能需要的外部依赖
- **版本**: 当前版本号
- **评分**: 根据评价体系计算的分数 (0-100)
- **等级**: S/A/B/C/D
- **状态**: 待评估/评估中/已合并/已迁移/已废弃
- **备注**: 其他说明信息

### 更新指南

1. 评估技能时，填写评分和等级
2. 发现重复技能时，在重复技能对比清单中记录
3. 完成合并后，更新状态字段
4. 在备注中记录重要信息

---

*创建时间：2026-03-06*
*最后更新：2026-03-08*
