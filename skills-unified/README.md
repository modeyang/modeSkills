# Unified Skills Repository

本仓库包含了按领域分类的各种 Agent Skills。所有 Skills 均统一管理，并可通过 `deploy_skills.py` 脚本部署到全局环境。

## 📂 目录结构

### 01-investment

| Skill 名称 | 描述 |
| :--- | :--- |
| [MarketSentimentSkill](./01-investment/MarketSentimentSkill) | 暂无描述 |
| [MarketTimingAnalyzer](./01-investment/MarketTimingAnalyzer) | 分析A股投资择时能力的专业技能。评估买卖点选择的准确性，计算买入/卖出择时准确率，识别择时模式，提供改进策略。当用户询问"择时能力"、"买卖点选择"、"买入时机"、"卖出时机"等相关主题时使用此技能。 |
| [PortfolioOptimizationSkill](./01-investment/PortfolioOptimizationSkill) | 暂无描述 |
| [RiskManagementSkill](./01-investment/RiskManagementSkill) | 暂无描述 |
| [TechnicalAnalysisSkill](./01-investment/TechnicalAnalysisSkill) | 暂无描述 |
| [TradePatternAnalysisSkill](./01-investment/TradePatternAnalysisSkill) | 暂无描述 |
| [a-share-stock-dossier](./01-investment/a-share-stock-dossier) | Analyze A-share stocks and portfolios with analyst-grade, evidence-first reports. Use when the user asks for 个股分析、持仓复盘、逻辑是否还在、行业龙头、盘前/盘后策略、情绪+技术综合判断, especially when they want deep web verification and full process transparency (检索过程摘要 + 证据逐条分析) via web_search/web_fetch/browser plus Eastmoney/Tencent quote data. |
| [a-stock-news-analyzer](./01-investment/a-stock-news-analyzer) | A股实时财经新闻获取与投资分析一体化工具。自动抓取市场快讯、财经新闻，通过LLM分析识别投资机会与风险，输出结构化分析报告。 |
| [a-stock-test-framework](./01-investment/a-stock-test-framework) | 暂无描述 |
| [a-stock-trading-assistant](./01-investment/a-stock-trading-assistant) | A股股票智能交易助手，专服务中国大陆股票市场。当用户询问A股股票行情、个股分析、大盘情绪、热点板块、交易策略、价格预警、涨跌幅、成交量、技术面或基本面分析时触发。只处理沪深A股（代码以6/00/30/68开头），自动忽略港股和美股。所有数据实时从东方财富、新浪财经、同花顺、雪球抓取。Use when: user asks about Chinese A-share stocks, 股票行情, 个股分析, 大盘分析, 板块热点, 买卖点, 止盈止损, 仓位建议, or any A-share trading-related query. |
| [adata](./01-investment/adata) | 基于 adata 开源库的 A 股数据获取技能，适用于 macOS/Linux 环境作为 xtdata 的替代方案。 |
| [analyze](./01-investment/analyze) | 个股深度分析。当用户说"分析XX"、"看看XX怎么样"、"XX值得买吗"、"研究一下XX"时使用此skill。 |
| [china-stock-analysis](./01-investment/china-stock-analysis) | A股价值投资分析工具，提供股票筛选、个股深度分析、行业对比和估值计算功能。基于价值投资理论，使用akshare获取公开财务数据，适合低频交易的普通投资者。 |
| [committee](./01-investment/committee) | 多模型投资委员会。当用户说"开会"、"投资委员会"、"多模型分析"、"让三个模型一起看看"时使用此skill。 |
| [hhxg-market](./01-investment/hhxg-market) | A 股量化数据助手 — 日报快照、A股日历、融资融券、实时快讯，零配置无需安装任何依赖。 |
| [huagong-price](./01-investment/huagong-price) | 获取化工产品价格数据，支持电子布、分散染料、铜纤、甲醇、生物制冷等品种 |
| [invest-master](./01-investment/invest-master) | The ultimate investment infrastructure skill. Combines real-time market data, semantic stock selection, historical analysis, and automated trading execution into a unified system. |
| [jvquant](./01-investment/jvquant) | jvQuant 量化交易接口技能，提供 A 股/美股/港股的实时行情 (Level 1/2/10)、历史数据查询及智能语义搜索功能。 |
| [pywencai-skill](./01-investment/pywencai-skill) | 暂无描述 |
| [quant-stock-selection](./01-investment/quant-stock-selection) | 可复用A股量化选股管线：固定股票池与时间锚，执行可替换的技术形态策略，再叠加财报、行业和消息复核。Use when用户要求量化选股、按图形扫描全市场、固化选股条件、比较选股策略，或需要把候选股转成可验证的研究排序。 |
| [review](./01-investment/review) | 周期性复盘分析。当用户说"复盘"、"回顾"、"验证"、"总结"、"这周怎么样"时使用此skill。 |
| [scan](./01-investment/scan) | 市场扫描与标的推荐。当用户说"有什么机会"、"推荐"、"扫描市场"、"找标的"、"看看AI/半导体/新能源"时使用此skill。 |
| [sector-hotness-analysis](./01-investment/sector-hotness-analysis) | 暂无描述 |
| [stock-analyst](./01-investment/stock-analyst) | 股票技术分析专家 - 提供专业的 K 线形态和技术指标分析，给出投资建议 |
| [stock-finance-analyze](./01-investment/stock-finance-analyze) | 输入A股公司名称，自动生成包含营收、利润、毛利率、费用率、净利率等多维度财务数据及可视化图表 |
| [stock-txapi](./01-investment/stock-txapi) | 腾讯股票API封装 - 提供实时行情、K线、资金流向、龙虎榜等数据 |
| [stock_analysis_skill](./01-investment/stock_analysis_skill) | 暂无描述 |
| [technical-analysis](./01-investment/technical-analysis) | Calculates technical indicators (MACD, RSI, Bollinger Bands, etc.) from market data. Invoke when user wants to analyze price trends, find trading signals, or perform technical analysis on stock data. |
| [to-ontology](./01-investment/to-ontology/README.md) | 产业链本体图谱：构建、扩展、审核本体并生成离线图谱；静态结构，不含行情或投资建议。 |
| [trade](./01-investment/trade) | 记录交易操作。当用户说"买了"、"卖了"、"加仓"、"减仓"、"清仓"、"今天没操作"、"记录交易"时使用此skill。 |
| [xtdata](./01-investment/xtdata) | 专门用于 XtQuant 平台行情数据获取、历史数据下载和基础信息查询的技能。 |
| [xtquant](./01-investment/xtquant) | 迅投 XtQuant Python SDK 交易技能，用于 A 股/期货的程序化交易、资产查询与订单管理。 |
| [xueqiu-extractor](./01-investment/xueqiu-extractor) | 暂无描述 |


### 02-content-extraction

| Skill 名称 | 描述 |
| :--- | :--- |
| [bibigpt-skill](./02-content-extraction/bibigpt-skill) | 暂无描述 |
| [bilibili-parser](./02-content-extraction/bilibili-parser) | B站（哔哩哔哩）视频解析工具。解析B站视频获取封面、标题、描述、标签等信息，支持获取视频下载地址。使用 you-get 或 B站官方API进行解析。 |
| [douyin](./02-content-extraction/douyin) | Download Douyin (抖音) videos. Use when user wants to: (1) download Douyin videos, (2) get video info (title, author, stats). Supports short links (v.douyin.com) and full URLs. |
| [douyin-extractor](./02-content-extraction/douyin-extractor) | 暂无描述 |
| [douyin-monitor](./02-content-extraction/douyin-monitor) | 抖音博主视频监控技能。监听指定抖音博主的最新视频发布，自动检测新视频并发送通知。 |
| [douyin-parser](./02-content-extraction/douyin-parser) | 抖音链接解析与语音识别工具。解析抖音分享链接获取无水印视频或图文资源，或提取视频中的语音文字内容。使用时需要 DASHSCOPE_API_KEY 环境变量已配置。 |
| [mp-article-exporter](./02-content-extraction/mp-article-exporter) | Export WeChat MP (公众号) articles via mptext.top API. Use when user needs to: (1) Search WeChat official accounts by keyword, (2) Get account info from article URL, (3) Fetch article lists from accounts, (4) Download articles in HTML/Markdown/Text/JSON formats, (5) Query account author info. Requires API key from https://down.mptext.top |
| [ocr-document-processor](./02-content-extraction/ocr-document-processor) | Extract text from images and scanned PDFs using OCR. Supports 100+ languages, table detection, structured output (markdown/JSON), and batch processing. |
| [video-generation](./02-content-extraction/video-generation) | Implement AI-powered video generation capabilities using the z-ai-web-dev-sdk. Use this skill when the user needs to generate videos from text prompts or images, create video content programmatically, or build applications that produce video outputs. Supports asynchronous task management with status polling and result retrieval. |
| [video-parser-universal](./02-content-extraction/video-parser-universal) | 视频解析路由器。自动识别链接平台并调用对应的解析器，统一输出格式。支持抖音、小红书、B站、YouTube等平台，一站式完成视频解析。 |
| [wanyi-watermark](./02-content-extraction/wanyi-watermark) | 暂无描述 |
| [wechat-article-extractor](./02-content-extraction/wechat-article-extractor) | Extract metadata and content from WeChat Official Account articles. Use when user needs to parse WeChat article URLs (mp.weixin.qq.com), extract article info (title, author, content, publish time, cover image), or convert WeChat articles to structured data. Supports various article types including posts, videos, images, voice messages, and reposts. |
| [wechat-article-fetcher](./02-content-extraction/wechat-article-fetcher) | 抓取微信公众号文章，支持全文提取、图文混排、图片本地化下载及概要生成。在需要访问微信公众号链接并转化为 Markdown 时调用。 |
| [weixin-article](./02-content-extraction/weixin-article) | Manage and export WeChat Official Account articles. Use this skill when users need to search WeChat accounts, retrieve article lists, download article content (HTML/Markdown/Text), or query account information. Integrates with the WeChat article export API at https://down.mptext.top. |
| [xiaohongshu-parser](./02-content-extraction/xiaohongshu-parser) | 小红书链接解析工具。解析小红书分享链接获取无水印视频或图文内容，支持提取笔记文案和图片。使用时需要 DASHSCOPE_API_KEY 环境变量已配置。 |
| [youtube-ai-digest](./02-content-extraction/youtube-ai-digest) | Browses AI-related YouTube videos from subscribed channels, fetches transcripts, generates summaries, and creates Markdown reports. Use when the user mentions YouTube AI videos, video summaries, channel subscriptions, or asks about recent AI content from YouTube creators. |
| [youtube-parser](./02-content-extraction/youtube-parser) | YouTube视频解析工具。解析YouTube视频获取标题、描述、标签、封面等信息，支持获取视频下载地址。使用 yt-dlp 进行解析。 |


### 03-agent-framework

| Skill 名称 | 描述 |
| :--- | :--- |
| [agent-browser](./03-agent-framework/agent-browser) | Browser automation CLI for AI agents. Use when the user needs to interact with websites, including navigating pages, filling forms, clicking buttons, taking screenshots, extracting data, testing web apps, or automating any browser task. Triggers include requests to "open a website", "fill out a form", "click a button", "take a screenshot", "scrape data from a page", "test this web app", "login to a site", "automate browser actions", or any task requiring programmatic web interaction. |
| [handoff-compact](./03-agent-framework/handoff-compact) | 上下文压缩前强制记忆检查点门禁：先落盘带显式「非原始记录」标记的固定五段交接文件到 `~/.orca/bots/<bot>/memory/handoff-<YYYYMMDD>.md` 并校验完整后回复 `HANDOFF_READY <path>`，再触发上下文压缩（通用 4 步流程，附带校验门禁的 Pi 扩展副本与单测）。 |
| [oss-eval](./03-agent-framework/oss-eval) | 评估开源项目并生成可执行测试案例的 5 阶段工作流：宣称验证 → 8 步评估 → 按类型（CLI/库/MCP/Skill/桌面工具）生成测试案例 → 授权后隔离试装 → 四维评分报告。默认只出方案与测试案例，不自动安装。 |
| [planning-with-files](./03-agent-framework/planning-with-files) | Implements Manus-style file-based planning to organize and track progress on complex tasks. Creates task_plan.md, findings.md, and progress.md. Use when asked to plan out, break down, or organize a multi-step project, research task, or any work requiring >5 tool calls. Supports automatic session recovery after /clear. |
| [proactive-agent](./03-agent-framework/proactive-agent) | Transform AI agents from task-followers into proactive partners that anticipate needs and continuously improve. Includes memory architecture with pre-compaction flush (so context survives when the window fills), reverse prompting (surfaces ideas you didn't know to ask for), security hardening, self-healing patterns (diagnoses and fixes its own issues), and alignment systems (stays on mission, remembers who it serves). Battle-tested patterns for agents that learn from every interaction and create value without being asked. |
| [self-improving-agent](./03-agent-framework/self-improving-agent) | Captures learnings, errors, and corrections to enable continuous improvement. Use when: (1) A command or operation fails unexpectedly, (2) User corrects Claude ('No, that's wrong...', 'Actually...'), (3) User requests a capability that doesn't exist, (4) An external API or tool fails, (5) Claude realizes its knowledge is outdated or incorrect, (6) A better approach is discovered for a recurring task. Also review learnings before major tasks. |


### 04-content-creation

| Skill 名称 | 描述 |
| :--- | :--- |
| [ASR](./04-content-creation/ASR) | Implement speech-to-text (ASR/automatic speech recognition) capabilities using the z-ai-web-dev-sdk. Use this skill when the user needs to transcribe audio files, convert speech to text, build voice input features, or process audio recordings. Supports base64 encoded audio files and returns accurate text transcriptions. |
| [TTS](./04-content-creation/TTS) | Implement text-to-speech (TTS) capabilities using the z-ai-web-dev-sdk. Use this skill when the user needs to convert text into natural-sounding speech, create audio content, build voice-enabled applications, or generate spoken audio files. Supports multiple voices, adjustable speed, and various audio formats. |
| [canvas-design](./04-content-creation/canvas-design) | Create beautiful visual art in .png and .pdf documents using design philosophy. You should use this skill when the user asks to create a poster, piece of art, design, or other static piece. Create original visual designs, never copying existing artists' work to avoid copyright violations. |
| [flow-agent-video](./04-content-creation/flow-agent-video) | 用 ego-browser 在 Google Flow（flow.google.com）把分镜做成多镜头成片；标准模式只列分镜或单镜头，完整成片须用户当次明确同意。 |
| [flashcard-generator](./04-content-creation/flashcard-generator) | 能够根据用户输入的主题（如语言、历史、概念等）生成符合认知心理学的闪卡，并输出为交互式网页。当用户输入生成闪卡、记忆卡、知识卡、单词卡、学习卡、记忆卡query时触发此技能。 |
| [frontend-design](./04-content-creation/frontend-design) | Transform UI style requirements into production-ready frontend code with systematic design tokens, accessibility compliance, and creative execution. Use when building websites, web applications, React/Vue components, dashboards, landing pages, or any web UI requiring both design consistency and aesthetic quality. |
| [geo-article-writer](./04-content-creation/geo-article-writer) | 基于 Google E-E-A-T 标准和生成式引擎优化（GEO）框架撰写高质量文章；提升传统搜索排名和 AI 搜索引擎可见度；支持多种主题和领域；自动生成符合 SGE 快照抓取要求的结构化内容 |
| [huashu-wechat-creation](./04-content-creation/huashu-wechat-creation) | 为花叔公众号提供内容创作辅助，支持个人文章创作、素材管理。包含风格指导、选题讨论、审校优化等功能，帮助创作符合花叔风格的优质内容。 |
| [humanizer](./04-content-creation/humanizer) | \| |
| [image-generation](./04-content-creation/image-generation) | Implement AI image generation capabilities using the z-ai-web-dev-sdk. Use this skill when the user needs to create images from text descriptions, generate visual content, create artwork, design assets, or build applications with AI-powered image creation. Supports multiple image sizes and returns base64 encoded images. Also includes CLI tool for quick image generation. |
| [markdown-to-wechat](./04-content-creation/markdown-to-wechat) | 将Markdown转换为适合微信公众号发布的HTML格式，并自动根据内容生成配图。使用免费AI图片生成服务（Pollinations AI），智能识别段落主题并生成相关图片。当用户需要将Markdown文章转换为公众号格式或需要为文章自动生成配图时使用此技能。 |
| [md2wechat](./04-content-creation/md2wechat) | Convert Markdown articles to WeChat Official Account formatted HTML with styled CSS and optionally upload to draft box. Supports API mode and AI mode with themes. Use when user wants to convert markdown to WeChat article, publish to WeChat, or format articles for WeChat Official Account. Also use when creating galleries, callouts, dialogue bubbles, or long images. |
| [seedance-prompt](./04-content-creation/seedance-prompt) | This skill should be used when the user asks to "generate video prompts", "create Seedance prompts", "write video descriptions", mentions "Seedance", "seedance", "即梦", "即梦平台", "视频提示词", "视频生成", "AI视频", "短剧", "广告视频", "视频延长", or discusses video prompt engineering, AI video generation, or Seedance 2.0 workflows. |
| [x-article-publisher](./04-content-creation/x-article-publisher) | Publish Markdown articles to X (Twitter) Articles editor with proper formatting. Use when user wants to publish a Markdown file/URL to X Articles, or mentions "publish to X", "post article to Twitter", "X article", or wants help with X Premium article publishing. Handles cover image upload and converts Markdown to rich text automatically. |


### 05-mcp-tools

| Skill 名称 | 描述 |
| :--- | :--- |
| [mcp-add](./05-mcp-tools/mcp-add) | 暂无描述 |
| [mcp-del](./05-mcp-tools/mcp-del) | 暂无描述 |


### 06-utilities

| Skill 名称 | 描述 |
| :--- | :--- |
| [LLM](./06-utilities/LLM) | Implement large language model (LLM) chat completions using the z-ai-web-dev-sdk. Use this skill when the user needs to build conversational AI applications, chatbots, AI assistants, or any text generation features. Supports multi-turn conversations, system prompts, and context management. |
| [VLM](./06-utilities/VLM) | Implement vision-based AI chat capabilities using the z-ai-web-dev-sdk. Use this skill when the user needs to analyze images, describe visual content, or create applications that combine image understanding with conversational AI. Supports image URLs and base64 encoded images for multimodal interactions. |
| [bird-cli](./06-utilities/bird-cli) | This skill should be used when working with X/Twitter (formerly Twitter) for automated posting, reading, or monitoring. Use when the user needs to tweet, reply, search tweets, manage bookmarks, analyze engagement, monitor mentions, or build social media automation workflows. Particularly valuable for AI agents that need to interact with X/Twitter programmatically. |
| [browser-cookie-helper](./06-utilities/browser-cookie-helper) | 暂无描述 |
| [deep-reading](./06-utilities/deep-reading) | 长文深度解读综合框架，运用10+思维模型（SCQA、5W2H、批判性思维、逆向思维、心智模型、第一性原理、系统思维、六顶思考帽）深度分析文章、论文和长篇内容。适用场景：(1) 深入理解复杂文章/内容，(2) 分析论证并识别逻辑漏洞，(3) 从阅读材料中提取可操作的洞见，(4) 创建学习笔记或总结，(5) 对比多个信息源，(6) 将知识转化为实践应用，(7) 应用特定思维框架。触发词：'分析这篇文章'、'帮我理解'、'深入研究'、'从中提取洞见'、'使用[框架名]'，或当用户提供URL/长文内容进行分析时触发。 |
| [evomap](./06-utilities/evomap) | 暂无描述 |
| [find-skills](./06-utilities/find-skills) | Helps users discover and install agent skills when they ask questions like "how do I do X", "find a skill for X", "is there a skill that can...", or express interest in extending capabilities. This skill should be used when the user is looking for functionality that might exist as an installable skill. |
| [gemini](./06-utilities/gemini) | Execute Gemini CLI for AI-powered code analysis and generation. Use when you need to leverage Google's Gemini models for complex reasoning tasks. |
| [getnote](./06-utilities/getnote) | 智能搜索和分析 Get 笔记知识库，支持 AI 增强检索、深度思考和跨笔记关联分析 |
| [jina-reader](./06-utilities/jina-reader) | 使用 jina.ai Reader API 获取网页内容，特别适合提取 Tweet/X 文章。自动从 .env 文件加载 API Key。 |
| [json-canvas](./06-utilities/json-canvas) | Create and edit JSON Canvas files (.canvas) with nodes, edges, groups, and connections. Use when working with .canvas files, creating visual canvases, mind maps, flowcharts, or when the user mentions Canvas files in Obsidian. |
| [manus](./06-utilities/manus) | This skill enables integration with Manus API for long-running AI tasks, document analysis, and multi-step workflows. Use this skill when working with asynchronous AI processing, file management, or complex agent workflows that require state tracking and progress monitoring. |
| [markdown-convert](./06-utilities/markdown-convert) | Fetch any URL as clean, token-efficient Markdown for AI agents using the StripFeed API. Use when fetching web pages, articles, documentation, or any URL to get clean Markdown output with token savings. Replaces raw web_fetch/curl for AI workflows. Supports single URL fetch, batch fetch (up to 10 URLs), CSS selectors, multiple output formats, and cache control. |
| [mcp-builder](./06-utilities/mcp-builder) | Guide for creating high-quality MCP (Model Context Protocol) servers that enable LLMs to interact with external services through well-designed tools. Use when building MCP servers to integrate external APIs or services, whether in Python (FastMCP) or Node/TypeScript (MCP SDK). |
| [notebooklm](./06-utilities/notebooklm) | Use this skill to query your Google NotebookLM notebooks directly from Claude Code for source-grounded, citation-backed answers from Gemini. Browser automation, library management, persistent auth. Drastically reduced hallucinations through document-only responses. |
| [obsidian-bases](./06-utilities/obsidian-bases) | Create and edit Obsidian Bases (.base files) with views, filters, formulas, and summaries. Use when working with .base files, creating database-like views of notes, or when the user mentions Bases, table views, card views, filters, or formulas in Obsidian. |
| [obsidian-manager](./06-utilities/obsidian-manager) | Manage Obsidian vault operations including note creation, organization, and maintenance. Use when working with the Obsidian vault at /Users/yanggenxing/Documents/Obsidian Vault. |
| [obsidian-markdown](./06-utilities/obsidian-markdown) | Create and edit Obsidian Flavored Markdown with wikilinks, embeds, callouts, properties, and other Obsidian-specific syntax. Use when working with .md files in Obsidian, or when the user mentions wikilinks, callouts, frontmatter, tags, embeds, or Obsidian notes. |
| [qmd](./06-utilities/qmd) | Local hybrid search for markdown notes and docs. Use when searching notes, finding related content, or retrieving documents from indexed collections. |
| [setup-glab-env](./06-utilities/setup-glab-env) | 为 GitLab 项目配置 Issue、MR、标签与工程规范。 |
| [skill-add](./06-utilities/skill-add) | 暂无描述 |
| [skill-creator](./06-utilities/skill-creator) | Guide for creating effective skills. This skill should be used when users want to create a new skill (or update an existing skill) that extends Claude's capabilities with specialized knowledge, workflows, or tool integrations. |
| [skill-manager](./06-utilities/skill-manager) | A Claude Code skill that allows you to search, browse, and install skills from a database of 31,767+ community skills with intelligent folder-level downloads. Supports SVN export, Git sparse checkout, and HTTP fallback methods for complete skill folder installation. |
| [skill-vetter](./06-utilities/skill-vetter) | Security-first skill vetting for AI agents. Use before installing any skill from ClawdHub, GitHub, or other sources. Checks for red flags, permission scope, and suspicious patterns. |
| [skills-updater](./06-utilities/skills-updater) | Check and update installed Claude Code skills from multiple sources (Claude plugins and npx skills). Scans for available updates, supports batch or individual updates with intelligent local change merging, and recommends popular skills from skillsmp.com and skills.sh marketplaces. Use when users want to update skills, check for new versions, discover trending skills, or manage their skill collection. |
| [tavily-search](./06-utilities/tavily-search) | AI-optimized web search via Tavily API. Returns concise, relevant results for AI agents. |
| [tikhub-api](./06-utilities/tikhub-api) | 暂无描述 |
| [union-search-skill](./06-utilities/union-search-skill) | 当用户需要跨多个平台搜索内容时使用此技能，包括 GitHub（仓库、代码、问题）、Reddit（帖子、子版块、用户）、小红书、抖音、Bilibili、YouTube、Twitter、Google、Tavily、秘塔搜索、火山引擎，以及通用搜索引擎（DuckDuckGo、Brave、Yahoo、Bing、Wikipedia、Anna's Archive），或从 18 个图片平台（百度、Bing、Google、Pixabay、Unsplash、火山引擎等）下载图片。提供统一的搜索接口，支持结构化输出格式、结果过滤、排序、自动响应归档和批量图片下载（保留元数据）。 |
| [web-reader](./06-utilities/web-reader) | Implement web page content extraction capabilities using the z-ai-web-dev-sdk. Use this skill when the user needs to scrape web pages, extract article content, retrieve page metadata, or build applications that process web content. Supports automatic content extraction with title, HTML, and publication time retrieval. |
| [web-search](./06-utilities/web-search) | Implement web search capabilities using the z-ai-web-dev-sdk. Use this skill when the user needs to search the web, retrieve current information, find relevant content, or build applications with real-time web search functionality. Returns structured search results with URLs, snippets, and metadata. |
| [wechat-local-export](./06-utilities/wechat-local-export) | macOS 上导出微信本地聊天记录与图片原图；目标 app 为官方签名（hardened runtime、无 get-task-allow）时取钥必败，改用 GUI 采集：CGEvent 像素滚动 scrollpix、逐屏截图、剪贴板取全分辨率原图并按 shasum 去重。触发词：导出微信聊天、微信记录、存微信图片、wechat export。 |
| [zlibrary-to-notebooklm](./06-utilities/zlibrary-to-notebooklm) | 自动从 Z-Library 下载书籍并上传到 Google NotebookLM。支持 PDF/EPUB 格式，自动转换，一键创建知识库。 |


### 07-security

| Skill 名称 | 描述 |
| :--- | :--- |
| [clawsec](./07-security/clawsec) | 暂无描述 |


## 🚀 部署方法

运行根目录下的部署脚本，将所有 Skill 软链接到 `~/.agents/skills`：

```bash
python3 ../deploy_skills.py
```
