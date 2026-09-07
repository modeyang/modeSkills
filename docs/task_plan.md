# Task Plan: WeChat Skill Environment Setup and Capability Analysis

## Goal
完成 `mp-article-exporter`、`weixin-article`、`wechat-article-search`、`wechat-article-fetcher`、`wechat-article-extractor` 5 个技能的环境核验与可用性分析，明确它们在微信公众号文章获取与下载、微信热搜查询、关键词搜索公众号文章列表、公众号更新追踪等目标下的最佳选型与组合。

## Current Phase
Phase 5

## Phases

### Phase 1: Requirements & Discovery
- [x] Understand user intent
- [x] Identify constraints and requirements
- [x] Document findings in findings.md
- **Status:** complete

### Phase 2: Environment & Dependency Verification
- [x] Inspect runtime entrypoints and dependency declarations
- [x] Verify local tools: `uv`, `node`, `npm`
- [x] Identify missing tools, services, and API keys
- **Status:** complete

### Phase 3: Configuration & Validation
- [x] Install or bootstrap runnable environments where applicable
- [x] Run sanity checks for each skill
- [x] Record blockers and missing credentials
- **Status:** complete

### Phase 4: Capability Analysis
- [x] Map each skill to target use cases
- [x] Compare strengths, gaps, and maintenance signals
- [x] Decide best-fit skill or skill combinations
- **Status:** complete

### Phase 5: Delivery
- [x] Review outputs and notes
- [x] Summarize setup status and blockers
- [x] Deliver recommendation to user
- **Status:** complete

## Key Questions
1. 这 5 个技能各自的运行方式、依赖和外部 API 是什么？
2. 哪些技能能直接覆盖文章下载、文章搜索、公众号检索、公众号追踪？
3. “微信热搜查询”在这 5 个技能里是否有直接支持，还是需要判定为空缺能力？
4. 哪个技能最适合作为主技能，哪些应作为补充或淘汰？

## Decisions Made
| Decision | Rationale |
|----------|-----------|
| 使用 `planning-with-files` 记录过程 | 这是多目录、多工具、多结论任务，避免上下文遗失 |
| 先做静态盘点再做环境配置 | 先明确入口和依赖，避免盲装或误判 |
| 对 Python 技能补 `pyproject.toml` | 统一纳入 `uv run` / `uv sync` 工作流 |
| 对明显失效的环境层脚本做最小修复 | 用户要求先完成环境配置，再做技能可用性分析 |

## Errors Encountered
| Error | Attempt | Resolution |
|-------|---------|------------|
|       | 1       |            |
| `mp-article-exporter/scripts/download_article.sh` 初始调用 `curl` 失败 | 1 | 改为 `curl --http1.1 --fail --silent --show-error` 后恢复正常 |
| `weixin-article` 示例脚本使用过期硬编码 key | 1 | 改为优先读取环境变量与 `~/.claude/.weixin_api_key` |
| `weixin-article` 示例脚本按旧接口结构解析列表 | 1 | 增加对新版 `articles` 返回结构的兼容 |
| `mp-article-exporter/scripts/fetch_new_articles.sh` 写死 `/root/clawd` | 1 | 改为使用 `MP_DATA_DIR` / `MP_STATE_FILE` 可配置路径 |
| `project.scripts` 已声明但 `uv` 未安装 CLI 入口 | 1 | 为 `weixin-article` 补充 `build-system` 和 `setuptools` 包发现配置 |

## Notes
- 重点关注实际可运行性，而不是只看 `SKILL.md` 文案。
- 用户要求先配置环境，再做分析；因此会补齐可本地完成的依赖，并明确无法代配的密钥项。
