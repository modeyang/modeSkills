# 技能验证报告

**验证时间**: 2026-03-06  
**验证范围**: skills-unified/ 所有技能  
**验证目的**: 检查技能完整性和可用性

---

## 验证标准

### 必需文件
- [ ] SKILL.md - 技能主文档
- [ ] 至少 1 个代码文件 (.py/.js/.sh)

### 推荐文件
- [ ] README.md - 使用说明
- [ ] requirements.txt / package.json - 依赖文件
- [ ] examples/ - 示例代码
- [ ] tests/ - 测试代码

### 文档质量
- [ ] SKILL.md 包含功能描述
- [ ] SKILL.md 包含安装依赖
- [ ] SKILL.md 包含使用方法
- [ ] README.md (如有) 内容完整

---

## 验证结果

### 01-investment

| 技能名称 | SKILL.md | README.md | 代码文件 | 依赖文件 | 状态 |
|---------|---------|----------|---------|---------|------|
| adata | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| analyze | ✅ | ✅ | ✅ | ❌ | ✅ 正常 |
| a-stock-news-analyzer | ✅ | ❌ | ✅ | ✅ | ✅ 正常 |
| a-stock-test-framework | ✅ | ❌ | ✅ | ✅ | ✅ 正常 |
| brief | ✅ | ✅ | ❌ | ❌ | ⚠️ 警告 |
| china-stock-analysis | ✅ | ✅ | ✅ | ❌ | ✅ 正常 |
| committee | ✅ | ✅ | ❌ | ❌ | ⚠️ 警告 |
| huagong-price | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| invest-master | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| jvquant | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| MarketSentimentSkill | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| MarketTimingAnalyzer | ✅ | ❌ | ✅ | ✅ | ✅ 正常 |
| PortfolioOptimizationSkill | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| pywencai-skill | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| review | ✅ | ✅ | ❌ | ❌ | ⚠️ 警告 |
| RiskManagementSkill | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| scan | ✅ | ✅ | ❌ | ❌ | ⚠️ 警告 |
| sector-hotness-analysis | ✅ | ❌ | ✅ | ❌ | ✅ 正常 |
| stock_analysis_skill | ❌ | ❌ | ✅ | ❌ | ⚠️ 警告 |
| stock-analyst | ✅ | ✅ | ❌ | ❌ | ⚠️ 警告 |
| stock-finance-analyze | ✅ | ❌ | ✅ | ❌ | ✅ 正常 |
| stock-txapi | ✅ | ❌ | ✅ | ❌ | ✅ 正常 |
| technical-analysis | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| TechnicalAnalysisSkill | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| trade | ✅ | ✅ | ❌ | ❌ | ⚠️ 警告 |
| TradePatternAnalysisSkill | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| xtdata | ✅ | ✅ | ✅ | ❌ | ✅ 正常 |
| xtquant | ✅ | ✅ | ✅ | ❌ | ✅ 正常 |
| xueqiu-extractor | ✅ | ✅ | ✅ | ❌ | ✅ 正常 |

### 02-content-extraction

| 技能名称 | SKILL.md | README.md | 代码文件 | 依赖文件 | 状态 |
|---------|---------|----------|---------|---------|------|
| bilibili-parser | ✅ | ❌ | ✅ | ✅ | ✅ 正常 |
| douyin | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| douyin-extractor | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| douyin-monitor | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| douyin-parser | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| mp-article-exporter | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| ocr-document-processor | ✅ | ✅ | ✅ | ❌ | ✅ 正常 |
| video-generation | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| video-parser-universal | ✅ | ❌ | ✅ | ❌ | ✅ 正常 |
| wanyi-watermark | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| wechat-article-extractor | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| wechat-article-fetcher | ✅ | ❌ | ✅ | ❌ | ✅ 正常 |
| xiaohongshu-parser | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| youtube-ai-digest | ✅ | ✅ | ✅ | ❌ | ✅ 正常 |
| youtube-parser | ✅ | ❌ | ✅ | ❌ | ✅ 正常 |

### 03-agent-framework

| 技能名称 | SKILL.md | README.md | 代码文件 | 依赖文件 | 状态 |
|---------|---------|----------|---------|---------|------|
| agent-browser | ✅ | ❌ | ✅ | ❌ | ✅ 正常 |
| multi-agent | ✅ | ✅ | ❌ | ❌ | ⚠️ 警告 |
| planning-with-files | ✅ | ✅ | ✅ | ❌ | ✅ 正常 |
| proactive-agent-1-2-4 | ✅ | ✅ | ✅ | ❌ | ✅ 正常 |
| self-improving-agent | ✅ | ✅ | ✅ | ❌ | ✅ 正常 |

### 04-content-creation

| 技能名称 | SKILL.md | README.md | 代码文件 | 依赖文件 | 状态 |
|---------|---------|----------|---------|---------|------|
| ASR | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| canvas-design | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| flashcard-generator | ✅ | ❌ | ✅ | ✅ | ✅ 正常 |
| frontend-design | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| geo-article-writer | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| huashu-wechat-creation | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| image-generation | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| markdown-to-wechat | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| md2wechat | ✅ | ❌ | ✅ | ❌ | ✅ 正常 |
| TTS | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| x-article-publisher | ✅ | ❌ | ✅ | ❌ | ✅ 正常 |

### 05-mcp-tools

| 技能名称 | SKILL.md | README.md | 代码文件 | 依赖文件 | 状态 |
|---------|---------|----------|---------|---------|------|
| mcp-add | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| mcp-builder | ✅ | ❌ | ✅ | ✅ | ✅ 正常 |
| mcp-del | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |

### 06-utilities

| 技能名称 | SKILL.md | README.md | 代码文件 | 依赖文件 | 状态 |
|---------|---------|----------|---------|---------|------|
| bird-cli | ✅ | ❌ | ✅ | ✅ | ✅ 正常 |
| deep-reading | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| evomap | ✅ | ❌ | ✅ | ❌ | ✅ 正常 |
| find-skills | ✅ | ✅ | ❌ | ❌ | ⚠️ 警告 |
| gemini | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| getnote-knowledge-base | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| jina-reader | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| json-canvas | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| LLM | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| notebooklm | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |
| obsidian-bases | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| obsidian-manager | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| obsidian-markdown | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| qmd | ✅ | ✅ | ❌ | ❌ | ⚠️ 警告 |
| skill-add | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| skill-creator | ✅ | ❌ | ✅ | ❌ | ✅ 正常 |
| skill-manager | ✅ | ✅ | ✅ | ❌ | ✅ 正常 |
| skills-updater | ✅ | ✅ | ✅ | ❌ | ✅ 正常 |
| skill-vetter | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| tavily-search | ✅ | ✅ | ❌ | ❌ | ⚠️ 警告 |
| tikhub-api | ✅ | ✅ | ✅ | ❌ | ✅ 正常 |
| web-reader | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| web-search | ✅ | ❌ | ❌ | ❌ | ⚠️ 警告 |
| zlibrary-to-notebooklm | ✅ | ✅ | ✅ | ✅ | ✅ 正常 |

### 07-other

| 技能名称 | SKILL.md | README.md | 代码文件 | 依赖文件 | 状态 |
|---------|---------|----------|---------|---------|------|
| weixin-article | ✅ | ❌ | ✅ | ❌ | ✅ 正常 |


## 统计摘要

| 指标 | 数量 | 百分比 |
|------|------|--------|
| 总技能数 | 88 | 100% |
| 验证通过 | 50 | 56.8% |
| 警告 | 38 | 43.1% |
| 错误 | 0 | 0% |

## 问题技能列表

### 需要关注的技能

- **01-investment/a-stock-news-analyzer**
  - ❌ 缺少 README.md
- **01-investment/a-stock-test-framework**
  - ❌ 缺少 README.md
- **01-investment/huagong-price**
  - ❌ 缺少 README.md
- **01-investment/MarketSentimentSkill**
  - ❌ 缺少 README.md
- **01-investment/MarketTimingAnalyzer**
  - ❌ 缺少 README.md
- **01-investment/PortfolioOptimizationSkill**
  - ❌ 缺少 README.md
- **01-investment/RiskManagementSkill**
  - ❌ 缺少 README.md
- **01-investment/sector-hotness-analysis**
  - ❌ 缺少 README.md
- **01-investment/stock_analysis_skill**
  - ❌ 缺少 SKILL.md
  - ❌ 缺少 README.md
- **01-investment/stock-finance-analyze**
  - ❌ 缺少 README.md
- **01-investment/stock-txapi**
  - ❌ 缺少 README.md
- **01-investment/TechnicalAnalysisSkill**
  - ❌ 缺少 README.md
- **01-investment/TradePatternAnalysisSkill**
  - ❌ 缺少 README.md
- **02-content-extraction/bilibili-parser**
  - ❌ 缺少 README.md
- **02-content-extraction/douyin-parser**
  - ❌ 缺少 README.md
- **02-content-extraction/video-generation**
  - ❌ 缺少 README.md
- **02-content-extraction/video-parser-universal**
  - ❌ 缺少 README.md
- **02-content-extraction/wechat-article-fetcher**
  - ❌ 缺少 README.md
- **02-content-extraction/xiaohongshu-parser**
  - ❌ 缺少 README.md
- **02-content-extraction/youtube-parser**
  - ❌ 缺少 README.md
- **03-agent-framework/agent-browser**
  - ❌ 缺少 README.md
- **04-content-creation/ASR**
  - ❌ 缺少 README.md
- **04-content-creation/canvas-design**
  - ❌ 缺少 README.md
- **04-content-creation/flashcard-generator**
  - ❌ 缺少 README.md
- **04-content-creation/geo-article-writer**
  - ❌ 缺少 README.md
- **04-content-creation/huashu-wechat-creation**
  - ❌ 缺少 README.md
- **04-content-creation/image-generation**
  - ❌ 缺少 README.md
- **04-content-creation/md2wechat**
  - ❌ 缺少 README.md
- **04-content-creation/TTS**
  - ❌ 缺少 README.md
- **04-content-creation/x-article-publisher**
  - ❌ 缺少 README.md
- **05-mcp-tools/mcp-add**
  - ❌ 缺少 README.md
- **05-mcp-tools/mcp-builder**
  - ❌ 缺少 README.md
- **05-mcp-tools/mcp-del**
  - ❌ 缺少 README.md
- **06-utilities/bird-cli**
  - ❌ 缺少 README.md
- **06-utilities/deep-reading**
  - ❌ 缺少 README.md
- **06-utilities/evomap**
  - ❌ 缺少 README.md
- **06-utilities/json-canvas**
  - ❌ 缺少 README.md
- **06-utilities/LLM**
  - ❌ 缺少 README.md
- **06-utilities/obsidian-bases**
  - ❌ 缺少 README.md
- **06-utilities/obsidian-manager**
  - ❌ 缺少 README.md
- **06-utilities/obsidian-markdown**
  - ❌ 缺少 README.md
- **06-utilities/skill-add**
  - ❌ 缺少 README.md
- **06-utilities/skill-creator**
  - ❌ 缺少 README.md
- **06-utilities/skill-vetter**
  - ❌ 缺少 README.md
- **06-utilities/web-reader**
  - ❌ 缺少 README.md
- **06-utilities/web-search**
  - ❌ 缺少 README.md
- **07-other/weixin-article**
  - ❌ 缺少 README.md

---
*报告生成时间：2026-03-06 15:30:46*
