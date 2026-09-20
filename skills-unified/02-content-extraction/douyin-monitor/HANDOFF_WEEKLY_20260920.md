# 周度交接文档 · douyin-monitor（2026-09-14 ~ 2026-09-20）

> 面向下一位接手 Agent。**本文只记录「本周发生的变化 + 教训 + 未决风险」，不重复已有产物**：
> 反爬修复的技术细节见 `CHANGELOG.md`（2026-09-20 节）、看板改造见 `HANDOFF_DOUYIN_DASHBOARD.md`、
> 运行规则见 `.workbuddy/memory/MEMORY.md`、逐小时流水见 `.workbuddy/memory/2026-09-*.md`。
> 本文敏感信息已脱敏（无 cookie / token / 密钥）。

---

## 1. 本周一句话

抖音侧启用 Argus 请求签名校验，导致**取数通道自 09-15 起间歇性、09-20 全天连续失效**；本周完成
根因定位并落地「浏览器捕获签名 + HTTP 原样回放」通道，**09-20 19:00 首轮全量恢复（19/20 成功、新增 18 条）**。
同期交付看板综述能力（09-18）与 INVESTRAG 批量入库规范化（09-20）。

---

## 2. 本周提交（modeSkills 仓库，`main` + `codex/skill-governance-workbench` 双推）

| commit | 日期 | 内容 |
|---|---|---|
| `5a8f672` | 09-18 | 内容综述与导出能力；修复综述刷新与静态资源缓存 |
| `ad2d494` | 09-20 | 新增 bsk 浏览器签名通道绕过 Argus 反爬，同步恢复（19/20） |

配套：INVESTRAG 仓库 `8c333436e`（09-20 抖音入库 13 条，88 文件）。

---

## 3. 核心事件：Argus 反爬（最重要，务必先读）

**症状极具误导性**：所有博主统一返回 `auth_invalid`，看起来像 Cookie 失效——**但 Cookie 始终有效**
（同一 Cookie 请求 `/user/profile/other/` 正常 200），失效的只是**请求层签名**。

**结论要点**（细节见 `CHANGELOG.md` 2026-09-20 节，此处不复制）：
- 必需签名参数：`a_bogus` / `msToken` / `uifid` / `webid` / `timestamp` / `fp` / `x-secsdk-web-signature`。
- `a_bogus` 由浏览器内 `webmssdk` 计算，纯 HTTP 无法复现；页面暴露的 `frontierSign` 只产旧 `X-Bogus`，不满足该端点。
- **换 Cookie / 换号 / 换 UA 均无效**（UA 120·138·152 三档等价，已多组对照验证）。
- 方案：`scripts/douyin_browser.py` 的 `BskBrowserChannel` 用 `bsk` 驱动用户已登录 Chrome 取出页面自身发出的
  已签名 URL，再 HTTP 原样回放。`fetch_mode=auto`（默认）先试 HTTP，命中拦截后本 run 内粘滞切浏览器通道。

---

## 4. 故障时间线与数据缺口（本周新增核查）

**时间线**（依据每日日志）

| 时间 | 状态 |
|---|---|
| 09-15 16:09 | 首次出现 `auth_invalid`（部分博主） |
| 09-16 ~ 09-17 | 普遍失败，09-17 全天 20/20 失败 |
| 09-18 ~ 09-19 | **间歇性**：部分整点成功（09-18 曾补抓 72 / 33 条），部分整点全失败 |
| 09-20 全天 | 8 个整点连续 20/20 失败 |
| 09-20 19:00 | 修复后首轮 **19/20 成功、新增 18 条**（8 分 39 秒） |

**数据缺口风险（未验证，建议安排一次补抓）**

故障窗口（09-15 16:09 ~ 09-20 18:56）内各博主条数合计 179 条，其中 **2 位超过单博主单次 50 条上限**：

- `子辉先生❤️起床炒股` — 66 条
- `口罩哥研报60秒` — 59 条

`monitor latest` 每位博主只取最新一页（`max_videos_per_blogger=50`），因此这 2 位**可能存在翻页缺口**，
即窗口内较早的作品可能已永久跳过。建议用 `monitor range` 对 09-15~09-20 做一次性补抓核对：

```bash
./.venv/bin/python scripts/main.py monitor range --blogger "子辉先生❤️起床炒股" --start 2026-09-15 --end 2026-09-21
```

> `--end` 为**排他边界**，故写 09-21 才能覆盖到 09-20。可用 `--ref <sec_user_id>` 绕过注册表直接抓取。

> 注：3 天时效规则会跳过超期作品的**解析入库**，所以补抓需尽快做；否则即便补回元数据也不会进 INVESTRAG。

---

## 5. 经验与教训

### 5.1 反爬 / 取数层

1. **`auth_invalid` ≠ Cookie 失效**。项目把 401/403 一律归类为 `auth_invalid`，是本轮排查最大的误导源。
   遇到「全部博主同时失败」时，先做单次接口探测看响应体（本轮实际是纯文本 `Blocked by ArgusSecurityPlugin`）。
2. **签名数据（a_bogus）不可自行复现**，也不要试图反混淆——浏览器取数是唯一稳定解。
3. **回放签名 URL 必须带 `Referer`**：不带时返回 200 + `status_code=0` 但 `aweme_list` 为空，极易误判为「账号无作品」。
4. **必须破缓存**：抖音 PC 端缓存主页信息流，重复导航同一 URL 不再发 `aweme/post`。需加 `?_ts=<ts>`，
   且每轮先跳 `about:blank` 丢弃 SPA 内存态。
5. **必须用 `--since` 增量读网络缓冲**：主页在 post 请求后仍持续加载图片/JS，「最近 200 条」窗口会把签名请求挤掉。
   该请求在 `domcontentloaded` 后约 10~12 秒才发出 → 首屏等待窗口设 20 秒。
6. **`--max-text-chars` 必须提到 4096**：签名 URL 约 1800 字符，默认 1000 会截断致签名失效。
7. **子进程采集不要用 `capture_output=True`**：`navigate` 超时后 bsk 派生的孙进程仍持有管道，
   `communicate()` 永久阻塞使 timeout 失效（实测卡死 8 分钟）。改为重定向到临时文件。
8. **「回放成功但 `aweme_list` 为空」要区分于「回放失败」**：已修 `_fetch_blogger_videos_via_browser`
   增加 `replayed` 计数——有空列表即视为合法空结果（账号作品数为 0），只有**全部**回放失败才抛错。
   实例：`AI涛哥-薛定谔团队` 主页显示「作品 0」，若按失败处理会每小时误报且永久占用重试配额。

### 5.2 工程环境（本周反复踩）

1. **PATH 决定成败**：运行 CLI 需 PATH 同时含
   - `/opt/homebrew/bin`（提供 `uv`，提取链路经 `uv` 调 douyin-parser）
   - `~/.local/bin`（提供 `bsk`）

   **PATH 缺 `uv` 时提取会在 2 秒内整批 error**（`No such file or directory: 'uv'`），并**白烧一轮失败计数**。
   推荐固定写法：`env -u PYTHONPATH -u PYTHONSTARTUP ... ./.venv/bin/python scripts/main.py ...`
2. **重启 dashboard 必须用干净环境**（清代理 + 清 `PYTHONPATH`）：终端自带的 `HTTP_PROXY` 指向失效 broker 会让
   LLM 全报 ProxyError；`PYTHONPATH` 指向 WorkBuddy shim 会触发 `sitecustomize.py` 的删除守卫使 `_prune_digests()` 抛 SystemExit。
   `scripts/start_dashboard.command` 已内置 unset。
3. **沙箱限制**：沙箱内 dashboard 无法常驻（进程被回收），需非沙箱或 `setsid` 独立会话；
   pytest 需 `--basetemp=./.pytest-tmp`，跑完删除。
4. **既有失败请勿误修**：`test_cli_initial_sync_new_blogger_window_and_save`（日期硬编码过期）、
   `test_user_docs_enforce_their_individual_contracts`（要求 SKILL.md 含 `version: 3.0.0`）。
   本周全量测试基线：**202 passed / 2 failed / 1 skipped**。

### 5.3 流程与仓库纪律

1. **GitHub 提交禁止 `git add -A`**：INVESTRAG 工作树长期有上千项既有变更（本周实测 1942 项）。
   本周改为**按 `{日期}_*` 路径精确暂存**（88 文件），并先扫密钥再提交。
2. **陈旧 `index.lock`**：0 字节、无 `lsof` 持有者、无运行中 git → 确认后可 `rm -f`（本周遇到一次）。
3. **KB 卡片 patch 纪律**：同文件多处改动必须**串行 Edit**（并行 Edit 曾报成功但未落盘）；
   `updated:` 不得插进 `evidence_refs` 列表中间；改完必须跑 `yaml.safe_load` + evidence 路径存在性校验。
4. **历史 frontmatter 损坏是常态**：本周修了 3 张卡（`theme_金刚石散热技术`、`300179_四方达`、`300274_阳光电源`），
   两类缺陷——`evidence_refs` 内游离的 `OCR`/说明行、序列项缩进不统一（部分顶格部分缩进）。二者都会让 YAML 解析失败。
5. **批量入库用一次性脚本生成三件套**：本周 13 条 → 39 文件用 `/tmp/gen_intake.py` 一次生成，
   比逐文件手写快且格式统一，之后统一校验。
6. **飞书发送不必依赖 connector**：`lark-cli` 可用（bot 身份），目标群 `modeClub`。
   速报须纯文本、禁用 emoji/表格/反引号，并一律落盘 `user-data/feishu速报-YYYYMMDDHHMM.txt`。

---

## 6. 待办与未决风险

| 优先级 | 事项 | 说明 |
|---|---|---|
| 高 | **2 位高频博主补抓** | `子辉先生❤️起床炒股`（66 条）、`口罩哥研报60秒`（59 条）超过 50 条单次上限，怀疑存在翻页缺口；且受 3 天时效约束，越早越好 |
| 中 | 2 条解析失败视频 | `7687557123496120165`（蛇口费雪·光纤行业看法）、`7687359153651617067`（李爱琳Irene·美联储）各已失败 2 次，再失败即停重试；错误为解析 Exit 1 + transcribe `list index out of range` |
| 中 | 图文笔记通道 | 3 条图文笔记失败，提示需 `parse_image_note`；目前被正确标为不可重试，但内容等于丢失 |
| 低 | dangling evidence | `300179_四方达.md` 指向已不存在的 `asset_20260426_...png.md` |
| 低 | 博主口径 | 09-20 19:28 用户指示暂停 `AI涛哥-薛定谔团队`（休眠账号，作品数 0）→ 启用博主 **20 → 19**，MEMORY.md §1 已更新 |
| 观察 | 恢复稳定性 | 浏览器通道依赖用户 Chrome 常开 + bsk 扩展连接；Chrome 关闭时报 `browser_unavailable`（不静默降级）。需观察连续多轮整点是否稳定 |

---

## 7. 建议下一 Agent 调用的 Skills

按任务类型选择，**不要一次全调**：

| 场景 | Skill |
|---|---|
| 把抖音视频入库 INVESTRAG（评级 / Derive / KB patch / Signal / log） | `investrag-workflow` |
| 需要转写 / OCR / 抓取新来源时 | `investrag-source-ingest`（由上面那个技能委托） |
| 浏览器自动化取数 / 复核页面实际渲染 | `agent-browser`（本项目另有 `~/.local/bin/bsk` 直连通道） |
| 排查取数、缓存、看板接口问题 | 先读 `docs/operator-runbook.md` + `HANDOFF_DOUYIN_DASHBOARD.md`，再动手 |
| 需要行情/财务数据佐证入库标的 | `westock-data` / `hithink-finance-*` |
| 生成本文档这类交接材料 | `handoff` |

---

## 8. 参考产物索引（不重复内容，按需查阅）

- 反爬修复技术与验证：`CHANGELOG.md`（2026-09-20 `argus-signature-browser-fallback`）
- 看板改造（09-18）：`HANDOFF_DOUYIN_DASHBOARD.md`
- 长期运行规则：`.workbuddy/memory/MEMORY.md`
- 逐小时流水：`.workbuddy/memory/2026-09-14.md` ~ `2026-09-20.md`
- 自动化任务记忆：`.workbuddy/memory/automations/automation-1787158493944/memory.md`
- 代码：`scripts/douyin_browser.py`（新增）、`scripts/douyin_client.py`（fetch_mode）、`scripts/config.py`、`scripts/cli.py`、`web/server.py`
- 测试：`tests/test_douyin_browser.py`（26 例，全部离线桩化）
- 运行手册：`docs/operator-runbook.md`、`README.md`

---

*本报告仅供研究参考，不构成个人投资建议。*
*生成时间：2026-09-20 19:45*
