# Findings & Decisions

## Requirements
- 分析 5 个微信公众号相关技能：`mp-article-exporter`、`weixin-article`、`wechat-article-search`、`wechat-article-fetcher`、`wechat-article-extractor`
- 分析前先完成每个技能的工作环境配置
- 统一使用 `uv` 作为 Python 依赖和运行工具
- 明确缺少的工具、密钥和外部服务
- 围绕 4 类目标给出可用性分析：
- 微信公众号文章获取和下载
- 微信热搜查询
- 根据关键词搜索相关公众号文章列表
- 微信公众号博主更新追踪

## Research Findings
- 初步文件盘点显示：
- `mp-article-exporter` 有 `pyproject.toml`
- `wechat-article-fetcher` 有 Python 入口 `bin/main.py`
- `wechat-article-search`、`wechat-article-extractor` 是 Node 项目，存在 `package.json`
- `weixin-article` 目前仅看到 `SKILL.md`，尚未看到实现代码或依赖声明
- 第二轮代码阅读显示能力分层很明显：
- `mp-article-exporter` 基于 `https://down.mptext.top` API，覆盖账号搜索、按文章 URL 反查账号、文章列表、文章下载、作者/主体信息，且带 `fetch_new_articles.sh`，天然最接近“账号追踪”
- `weixin-article` 也是 `down.mptext.top` API 客户端，Python 实现更清晰，包含 `check_recent_articles.py`、`get_jingbei_articles.py` 等追踪导向脚本，但没有 `pyproject.toml`
- `wechat-article-fetcher` 完全走本地抓取，输入必须是具体 `mp.weixin.qq.com` 文章 URL，擅长把单篇文章转成 Markdown 并本地化图片，不具备账号搜索和文章列表能力
- `wechat-article-extractor` 是 Node 解析器，定位是“从单篇 URL 或 HTML 提取结构化元数据和正文 HTML”，不是下载器也不是检索器
- `wechat-article-search` 是 Node 搜索脚本，定位是“按关键词搜索公众号文章列表”，输出标题、摘要、时间、来源和链接，最贴近“关键词搜索相关文章列表”
- 这 5 个技能里没有一个明确实现“微信热搜查询”；`wechat-article-search` 只能搜关键词相关文章，不能等同于热搜榜
- “公众号博主更新追踪”只有 `mp-article-exporter` 和 `weixin-article` 具备可扩展基础，因为它们能拿到账号 `fakeid` 和历史文章列表
- 本机环境核验结果：
- `uv 0.6.13`、`python 3.14.2`、`node v23.6.0`、`npm 10.9.2`、`jq`、`curl` 均可用
- `MPTEXT_API_KEY` 初始缺失，后用户提供有效 key；`~/.claude/.weixin_api_key` 已按技能约定保存
- 已执行安装：
- `mp-article-exporter`: `uv sync`
- `weixin-article`: 新增 `pyproject.toml` 后 `uv sync`
- `wechat-article-fetcher`: 新增 `pyproject.toml` 后 `uv sync`
- `wechat-article-search`: `npm install`
- `wechat-article-extractor`: `npm install`
- 在线可用性验证结果：
- `wechat-article-search` 可真实返回公众号文章列表，并可在本次环境中成功解析 1 条真实 `mp.weixin.qq.com` 链接
- `wechat-article-extractor` 对 `mp.weixin.qq.com` 直链提取成功；对 `weixin.sogou.com/link?...` 中转链接直接提取失败
- `wechat-article-fetcher` 可成功抓取单篇文章并转 Markdown，同时下载图片到本地 `images/`
- `mp-article-exporter` 在提供 key 后可成功搜索账号、拉取文章列表；修复 curl 参数后可成功下载单篇文章；修复路径后 `fetch_new_articles.sh` 可运行并输出摘要文件
- `weixin-article` 在提供 key 后客户端可成功搜索账号和下载文章，但其自带示例脚本存在过期密钥和旧接口结构问题，已做本地修复后恢复基本可用
- `weixin-article` 的 `get_article_list()` 返回真实结构是 `{\"base_resp\": ..., \"articles\": [...]}`，与其 `SKILL.md` / `api_docs.md` 中宣称的 `data/list` 结构不一致
- `mp-article-exporter` 的 README 存在环境变量命名不一致问题：脚本实际使用 `MPTEXT_API_KEY`，README 却写了 `MP_API_KEY`
- `mp-article-exporter` 原始监控脚本把数据目录写死到 `/root/clawd`，在当前 macOS 环境直接失败
- Node 依赖安全性：
- `wechat-article-search` 依赖树中有 1 个高危漏洞，来自间接依赖 `undici`
- `wechat-article-extractor` 有 7 个漏洞（4 moderate / 1 high / 2 critical），核心风险来自已废弃的 `request-promise` / `request` / `form-data`
- 已完成整合重构：
- `weixin-article` 现在提供统一的 Python 子命令 CLI
- 可直接使用 `uv run weixin-article <subcommand>`
- 新增核心模块：
- `weixin-article/scripts/client.py`
- `weixin-article/scripts/service.py`
- `weixin-article/scripts/state.py`
- `weixin-article/scripts/output.py`
- `weixin-article/scripts/cli.py`
- `mp-article-exporter` 的 Bash 入口已删除，目录现仅保留迁移说明
- 已验证的 CLI 子命令：
- `search-account`
- `list-articles`
- `download`
- `author-info`
- `monitor`
- `search-account-by-url` 仍受上游 `/accountbyurl` 接口稳定性影响，当前测试样例返回 `HTTP 500`

## Technical Decisions
| Decision | Rationale |
|----------|-----------|
| 先逐个读取 `SKILL.md` 与依赖文件，再决定是否安装 | 能区分“可运行技能”和“仅说明文档/半成品技能” |
| 把“能力声明”和“代码实际能力”分开评估 | 避免被 `SKILL.md` 文案误导 |
| 推荐按“主技能 + 补充技能”而不是单一技能选型 | 目标场景覆盖面分散在检索、下载、追踪、单篇解析四类能力上 |
| 用 `weixin-article` 吸收 `mp-article-exporter` 能力 | Python 分层实现比 Bash 脚本更适合长期维护 |

## Issues Encountered
| Issue | Resolution |
|-------|------------|
| 初次 `rg --files` 输出的 `pwd` 指向 `.openclaw` 映射路径 | 后续统一使用环境给定的实际工作目录绝对路径 |
| `weixin-article` 没有依赖声明文件 | 后续单独检查脚本 import，判断最小 `uv` 依赖集合 |
| `weixin-article` 文档与真实 API 返回结构不一致 | 通过直接打印原始响应确认应读取 `articles` 字段 |
| `mp-article-exporter` 下载脚本在默认 curl 参数下偶发失败 | 使用 `--http1.1` 后稳定 |
| `search-account-by-url` 在测试样例上返回 `HTTP 500` | 作为已知上游接口问题保留，CLI 输出结构化错误 |

## Resources
- `/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/mp-article-exporter/SKILL.md`
- `/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/mp-article-exporter/pyproject.toml`
- `/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/weixin-article/SKILL.md`
- `/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/weixin-article/scripts/weixin_api_client.py`
- `/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/wechat-article-search/SKILL.md`
- `/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/wechat-article-search/package.json`
- `/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/wechat-article-fetcher/SKILL.md`
- `/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/wechat-article-fetcher/bin/main.py`
- `/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/wechat-article-extractor/SKILL.md`
- `/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/wechat-article-extractor/scripts/extract.js`
- `/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/mp-article-exporter/scripts/fetch_new_articles.sh`
- `/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/mp-article-exporter/scripts/download_article.sh`
- `/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/weixin-article/scripts/check_recent_articles.py`
- `/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/weixin-article/scripts/get_jingbei_articles.py`

## Visual/Browser Findings
- 暂无
