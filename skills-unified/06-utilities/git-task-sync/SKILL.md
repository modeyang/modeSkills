---
name: git-task-sync
description: >
  面向多 Agent 协同与开发者环境的任务产物精确 Git 同步技能（Manifest-Driven Git Sync）。
  当 Agent 完成任务产出明确的文件交付清单、或用户要求提交/同步特定文件而不污染工作区其他未提交草稿、
  实验代码和本地私有配置时触发。支持显式文件白名单暂存、提交校验与安全推送。
  Use this skill whenever an agent finishes a task with an explicit deliverable file manifest,
  or when asked to safely commit/push specific files without touching other dirty/untracked files
  in the workspace.
version: 1.0.0
author: TechAlpha
license: MIT
metadata:
  hermes:
    tags: [git, sync, manifest, safe-staging, delivery, agent-workflow]
    related_skills: [wiki-ingestor, technology-wiki-maintainer]
---

# git-task-sync

> 基于显式清单（Manifest-Driven）的任务产物安全 Git 同步技能。

在多 Agent 协同或存在本地未提交草稿（如 `.obsidian/`、临时 spec、实验代码）的环境中，严格仅对显式声明的文件列表执行暂存、提交与推送，防止任何形式的 `git add .` 导致代码库污染。

---

## When to Use (触发时机)

满足以下任一场景时触发本技能：
1. **任务交付收尾**：Agent 完成知识库录入（如 `wiki-ingestor`）、文档修订或代码开发任务，明确知晓本次交付的文件清单。
2. **多 Agent 共享环境精准交付**：工作区中存在其他 Agent 或人类开发者的脏文件、草稿或未跟踪文件，需要只提交当前任务改动。
3. **安全提交审查**：需要先通过 `--dry-run` 预览拟提交的文件列表与 message，确保无多余变更进入 Git 历史。
4. **离线提交或手动推送重试**：网络不通时本地提交（`--no-push`），或先前推送失败后显式授权重试推送（`--retry-push FULL_HEAD_SHA`）。
5. **独立分支交付并创建 PR**：非主干分支任务交付时，开启 `--pr`（或配置 `git-task-sync.autoPr=true`）自动创建 GitHub Pull Request，让管理员在看板可见并跟进评审，避免任务被遗忘在本地或孤立远端分支。

---

## 正常任务提交前更新 CHANGELOG.md

通过本技能为一个新任务创建实际提交前，先在当前选定的 worktree 根目录维护 `CHANGELOG.md`：不存在时创建，然后在「未发布」段追加任务摘要和本次交付文件路径，并记录需求、实现、验证、限制及 Issue/PR 链接。不要记录秘密或私有配置内容。把 `CHANGELOG.md` 加入最终显式 `--files` 清单，并在该 worktree 中运行 `--decide`、dry-run 和实际同步时使用一致的清单。

只做预览而不会继续提交时不写日志。`--retry-push` 与 `--retry-pr` 不追加新条目；严格复用原提交的完整路径清单（仅当原提交已包含 `CHANGELOG.md` 时才将它列入重试清单），以满足重试校验。追加前审查 `CHANGELOG.md` 的现有 diff；若文件中混有其他任务的未提交修改，先隔离或协调，不要把它们一并提交。旧 `CHANGELOGS.md` 不再作为写入目标；仅在其独有内容已合并后删除，绝不静默覆盖。

这项写入由本技能的 Agent 工作流完成；`scripts/sync.py` 仍只处理显式清单。直接调用 CLI 的用户必须自行更新并列出 `CHANGELOG.md`。

## 先做一次轻量判定 (--decide)

动手前先跑只读判定，决定直接在当前工作区同步，还是另开 worktree：

```bash
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py --decide --files <本次清单>
```

- `[DECIDE] direct`：清单外已无需要隔离的脏改动（命中噪声路径的除外），可直接同步。
- `[DECIDE] worktree`：存在无关改动或已有暂存，建议用独立 worktree 隔离。
- 输出只读取本地 `git status`/index，不联网、不改 index、不建提交，耗时约 0.4s。
- **环境噪声路径**：仓库可用 `git config --add git-task-sync.noisePath <路径>` 声明长期存在的环境脏文件目录（如 `.obsidian`）。路径按仓库根相对解释，前导 `/` 与 `./` 会被归一化，目录边界严格（`.obsidian` 不匹配 `.obsidian-backup`）。命中的清单外脏改动（无论已跟踪还是未跟踪）不触发 worktree 判定，判定输出会列出被忽略的噪声文件供核对。
- 清单内已跟踪脏文件会被逐个点名，提示核对 `git diff`，防范同一文件混合改动。
- 已知盲区：无法拆分同一文件内混入的其他任务改动，判定后仍须 `git diff` 目视检查。

## 核心命令与调用入口

技能核心脚本位于 `scripts/sync.py`。支持通过直接脚本路径调用，或在技能目录下作为 Python 模块运行：

### 1. 仓库根目录直接运行 (Direct Path)

```bash
# 1.1 预览执行计划（Dry-run；若将继续提交，先准备 CHANGELOG.md 并列入清单）
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py \
  --files Wiki/concepts/sample.md Wiki/log.md CHANGELOG.md \
  --message "docs(wiki): add sample concept" \
  --dry-run

# 1.2 仅本地提交，跳过远端推送（--no-push）
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py \
  --files Wiki/concepts/sample.md Wiki/log.md CHANGELOG.md \
  --message "docs(wiki): add sample concept" \
  --no-push

# 1.3 完整同步：暂存、提交并推送到远端分支（默认行为）
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py \
  --files Wiki/concepts/sample.md Wiki/log.md CHANGELOG.md \
  --message "docs(wiki): add sample concept"

# 1.4 使用 UTF-8 文件传递提交说明
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py \
  --files Wiki/concepts/sample.md CHANGELOG.md \
  --message-file /tmp/commit_msg.txt

# 1.5 推送失败后的显式授权重试（原提交不含 CHANGELOG.md 时保持原清单）
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py \
  --files Wiki/concepts/sample.md \
  --message "docs(wiki): add sample concept" \
  --retry-push 4eeafcf2a1234567890abcdef1234567890abcde

# 1.6 推送独立分支并自动创建 GitHub Pull Request（--pr）
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py \
  --files Wiki/concepts/sample.md CHANGELOG.md \
  --message "feat(wiki): add sample concept" \
  --pr
```

### 2. 技能目录下作为模块运行 (Module Execution)

在技能根目录（`skills-unified/06-utilities/git-task-sync`）下运行：

```bash
cd skills-unified/06-utilities/git-task-sync

# 模块方式预览
python3 -m scripts.sync \
  --files README.md \
  --message "docs: update readme" \
  --dry-run
```

---

## 参数 Schema 详解

| 参数名称 | 简写 | 必选/可选 | 参数值说明 |
| --- | --- | --- | --- |
| `--decide` | - | 可选 | 只读路由判定：输出 `[DECIDE] direct` 或 `[DECIDE] worktree`，不修改任何状态，只读取本地 `git status`/index/config。仅能与 `--files` 一起使用，其他操作参数会报错。判定会剔除命中 `git config --get-all git-task-sync.noisePath` 的噪声路径，并逐个点名清单内的已跟踪脏文件。 |
| `--files` | `-f` | **必选**（`--decide` 时可省略） | 显式文件清单，支持传入一个或多个文件路径（空格分隔）。若未传入或包含空路径则立即退出（退出码 1）。 |
| `--message` | `-m` | 互斥必选 | 提交信息文本。严禁为空或仅包含空白字符。与 `--message-file` 二选一。 |
| `--message-file` | - | 互斥必选 | UTF-8 编码的提交信息文件路径。与 `--message` 二选一。 |
| `--push / --no-push` | - | 可选 | 是否推送到远程分支。**默认开启 `--push`**。离线提交或只做本地 commit 请显式指定 `--no-push`。 |
| `--pr / --no-pr` | - | 可选 | 推送非主干分支后是否自动通过 `gh` CLI 创建 Pull Request。默认开启；设置 `git config git-task-sync.autoPr false` 关闭；显式参数优先。默认自动 PR 在主干跳过；显式 `--pr` 禁止主干目标。 |
| `--online-plan` | - | 可选 | 联系实际 push 目标，只读检查分支、默认分支、主干保护及有效 PR 意图；不修改 index、HEAD、工作树或远端。 |
| `--allow-primary` | - | 可选 | 仅与 `--no-pr` 同用，一次性允许不同名分支推受保护主干；明确 `--pr` 不可覆盖。 |
| `--retry-pr COMMIT` | - | 可选 | 对已推送的完整 HEAD SHA 仅重试 PR；要求单父提交及相对远端 base 的完整 PR 差异均精确匹配清单，远端分支等于该提交；不暂存、提交或推送。 |
| `--dry-run` | - | 可选 | 预览模式。输出拟暂存文件与提交信息，不执行 `git add`、不生成 commit、不连接网络。 |
| `--retry-push COMMIT` | - | 可选 | 显式推送重试。需提供完整的 40 位 HEAD SHA。用于处理先前提交已成功但推送因网络异常失败后的补推场景。 |

---

## 核心机制：调用授权与默认行为

1. **显式调用授权（Invocation Authorization）**：
   - 本技能不是后台常驻进程，也无任何自动文件系统监听器。
   - 所有 Git 写入行为必须由上层 Agent 或开发者在交付时明确提供文件清单与提交信息后显式触发。
2. **推送默认开启（Push Default: True）**：
   - 默认模式下，技能在完成 `git commit` 后会自动执行 `git push` 推送到当前分支对应的 upstream（或 `origin/<current_branch>`）。
   - 若需在本地审查提交或处于无网/弱网环境，**必须显式添加 `--no-push`** 参数。
3. **推送失败安全停机与重试授权**：
   - 若远程推送被拒绝或网络超时，技能返回退出码 2，**完整保留本地 commit，不回滚也不丢弃任何工作**。
   - 重试推送时，必须传入 `--retry-push FULL_HEAD_SHA`，要求调用者显式提供审核过的完整 HEAD SHA；清单须与该单父提交的变更路径完全一致，包含删除及重命名的两个路径。已有目标的 tip 须等于父提交或 HEAD；目标仍不存在时，父提交须等于实际推送仓库的某个分支 tip。
4. **独立分支 PR 协同闭环（Pull Request Workflow）**：
   - 用户明确要求：推送到非主干分支（如 `feat/*`、`work/*`）的任务产物，**严禁只 push 分支却不建 PR 导致任务在本地被遗忘**。
   - 开启 `--pr`（默认开启；`--no-pr` 或配置 `git-task-sync.autoPr=false` 可关闭）后，在 `[PUSHED]` 成功后会自动调用 `gh pr create`，输出 `[PR] <url>` 让管理员在 GitHub 上可见并可评审。
   - 只复用实际推送仓库中相同 head/base 的开放 PR；缺少 `gh`、认证失败或创建失败返回 3，并输出 `[PR-INCOMPLETE]`、已推送分支和提交。使用 `--retry-pr FULL_HEAD_SHA` 只重试 PR。

---


## 目标保护、在线预检与 PR 恢复

`--dry-run` 始终离线；`--online-plan` 会联系实际 push destination，展示当前分支、远端别名、目标、受保护状态、默认分支、PR 意图及例外，不显示 URL。远端不可用或无法确定其默认分支时失败。实际执行会重新检查；并发远端更新由普通非强推保护。

受保护分支包括 `main`、`master` 和实际推送仓库的默认分支。不同名的当前分支默认不能推向受保护分支（包括 main → master）；确需非 PR 推送时显式使用 `--no-pr --allow-primary`。显式 `--pr` 始终拒绝主干目标；当前分支本身为主干时，默认自动 PR 跳过。

推送成功后 PR 未完成返回 **3**，`[PUSHED]` 和 `[PR-INCOMPLETE]` 保留已推送的分支及 SHA。检查原因后，对同一清单和提交说明使用 `--retry-pr FULL_HEAD_SHA`；它要求当前 HEAD 和实际远端目标相等、单父提交路径及相对远端默认 base 的完整 PR 差异均精确匹配清单；base 提交须已在本地且有唯一共同祖先，否则停止；缺少 base 时先自行 fetch。它不重新暂存、提交或推送，仅复用开放 PR 或创建 PR。PR 只针对可识别的 github.com 实际推送仓库及其默认 base；不可识别或 gh 不可用时报告部分成功。`gh --repo` 显式绑定 github.com/OWNER/REPO，返回的 PR 地址须属于该仓库；PR 意图在任何 Git 写入前冻结，hook 修改配置不改变本次意图。PR 创建仅意味着待审，不意味着已合入。

sparse-checkout 在暂存前用 Git 规则检查所有清单路径，支持 cone 和 non-cone；范围外或 Git 不支持规则检查时停止，并在当前 worktree 调整稀疏规则后重试，不自动扩展范围。

```bash
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py --files Wiki/example.md --message 'docs: update' --online-plan
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py --files Wiki/example.md --message 'docs: update' --retry-pr FULL_HEAD_SHA
```

## 关键安全边界与防呆说明 (No False Promises)

使用本技能时必须清楚理解以下安全防呆机制与确定性边界：

1. **清单无法隔离同一文件内的混合修改（Manifest cannot isolate same-file edits）**：
   - 文件清单以“文件”为最小粒度。若某个列出的文件内同时包含本次任务与其它任务/未提交草稿的修改，`git add` 会暂存该文件内的**所有当前改动**。
   - **调用者责任**：调用方在触发同步前**必须自行审查 diff**（`git diff <file>`）。若存在同一文件混合修改，应先拆分改动或在独立的 Git worktree 中执行任务。
2. **绝无后台监听器（No background listener）**：
   - 技能不监听 IDE/编辑器事件，不拦截任何写盘操作，零常驻开销。
3. **预先拒绝脏暂存区（Upfront index refusal）**：
   - 执行前首先检测 Git 暂存区。若已存在暂存变更（包括通过 `git add -N` 建立的 intent-to-add），技能立即拒绝并退出（退出码 1），防止带入不相关的历史暂存。
4. **校验实际推送目标，支持受限的首次推送**：
   - 使用 `remote get-url --push --all` 解析实际推送地址，只接受单一地址；多个 push URL 会在暂存前被拒绝。预检与最终推送固定使用同一地址，最终发送已校验的完整提交 SHA，避免 hook 修改 pushurl 后改变目的地。
   - 已有目标分支的 tip 必须等于提交前的本地 HEAD。目标不存在时，只有本地 HEAD 等于该实际推送仓库的某个分支 tip 才允许普通推送创建新分支。
   - 空远端、含未发布本地祖先的基点、仅由本地 tracking refs 证明的基点均被拒绝（退出码 1）。不 fetch 或搜索远端完整历史；已在远端历史中但不再是分支 tip 的旧基点也保守拒绝。传输/认证失败返回 2。
5. **绝不自动拉取/衍合/强推（No automatic pull/rebase/force）**：
   - 当远端有新提交（ahead）或本地与远端分叉（diverged）时，技能立即拒绝推送并返回错误，**绝不自动执行 `git pull`、`git rebase` 或 `git push --force`**，确保历史线索绝对可控。
6. **严格校验输入路径**：
   - 拒绝目录（仅支持具体文件路径）；
   - 拒绝符号链接（Symlinks）及其上级目录别名；
   - 拒绝 `.git`、Git 实际 git-dir/common-dir 元数据路径及越界路径（如 `../outside`），包括位于 worktree 内的普通名称元数据目录；
   - 拒绝 Git pathspec 魔术匹配语法（如 `:(glob)`）；
   - 拒绝已被 `.gitignore` 忽略的文件；
   - 支持已跟踪文件的删除同步；当前 HEAD 刚删除的路径也可用于幂等重跑和显式补推。重命名按删除与新增两个字面路径处理，只列目标不会自动带入来源路径。
7. **幂等性保障**：
   - 若清单中的所有文件当前均无脏改动，技能输出 `[SKIPPED]` 并返回退出码 0，不生成多余提交，也不触发网络推送。
8. **进行中的 Git 操作与 hooks**：
   - 要求已有 HEAD；merge、cherry-pick、revert、rebase 或 sequencer 尚未结束时，在暂存前拒绝，避免引入私有合并祖先。
   - 不绕过用户 hooks。暂存后记录完整预期 tree；提交后校验 tree 完全一致且唯一父提交等于预检 HEAD。hook 额外暂存、遗漏清单文件、改写内容或祖先都会返回 2，输出 `[LOCAL-COMMIT]` 并明确本地提交保留、未推送，须人工检查修正。
   - commit 失败保留当时暂存状态（可能包含 hook 修改），不自动 reset；解决暂存状态后再运行。
9. **并发与诊断边界**：
   - 检查不提供索引锁或沙箱，不承诺保全并发写者的暂存状态；请协调写者或使用独立 worktree。hook 的本地副作用不会自动撤销，检测到提交不匹配时只阻止后续推送。
   - 不回显 Git stderr 或推送 URL；Git 执行/启动失败只输出安全的阶段错误并返回 2。路径和提交信息仍是用户文本，不应放入秘密。

---

## 退出状态码与输出规范

### 退出状态码 (Exit Codes)

| 退出码 | 含义 | 典型场景 |
| --- | --- | --- |
| `0` | 成功 / 幂等跳过 | 成功提交推送；`--dry-run` 预览完成；目标文件无修改（`[SKIPPED]`）。 |
| `1` | 业务或防呆校验拦截 | 参数为空；已有暂存；游离 HEAD；进行中的 Git 操作；非法路径；历史分叉或新分支基点不在实际远端分支 tip。 |
| `3` | 推送成功但 PR 未完成 | gh 不可用、认证或创建失败；使用 `--retry-pr`。 |
| `2` | Git 执行/环境异常或提交校验失败 | 非 Git 仓库；Git 缺失；add/commit/网络失败；hook 导致提交 tree/父提交不匹配（本地提交保留、未推送）。 |

### 输出标记 (Stdout Protocol)

- `[DRY-RUN] Files: [...]; message: '...'`：预览拟暂存的文件列表及提交信息。
- `[STAGED] <relative_path>`：文件已成功加入 Git 暂存区。
- `[COMMITTED] <full_sha> - <message>`：本地提交已通过完整 tree 和唯一父提交校验。
- `[LOCAL-COMMIT] <full_sha>`：提交后校验不匹配，本地提交保留待检查，未推送；退出码 2。
- `[PUSHED] <remote>/<branch>`：提交成功推送到指定远端分支。若推送目标与当前分支名不同（如交付分支 upstream 指向 main），行内会显式标注 `(current branch X -> pushed to Y)`。推送后本地 remote-tracking ref 同步更新为该提交；该更新失败时只输出一行提示，不改变已成功推送的退出码。
- `[PR] <url>`：Pull Request 成功创建，输出 GitHub 评审链接。
- `[PR-EXISTS] <url>`：该分支已存在开放的 PR，输出已有链接。
- `[SKIPPED] <reason>`：操作幂等跳过（如文件无变更或指定了 `--no-push`）。

---

## 验证与测试套件

本技能拥有自包含的黑盒单元测试套件，在独立的临时 Git 仓库与本地 bare remote 中验证所有边界行为：

```bash
# 从仓库根目录执行完整回归测试
python3 -m unittest discover -s skills-unified/06-utilities/git-task-sync/tests -v
```

> **运行依赖**：测试清理逻辑使用系统安装的 `trash` CLI 替代危险的递归硬删除，执行前需确保 `trash` 可用。

普通提交、`--retry-push` 和 `--retry-pr` 如需创建或复用 PR，均在写入前读取**实际推送仓库**的默认分支，并要求相对唯一 merge base 的完整 PR 变更路径与授权清单完全一致（删除和重命名的两端分别计入）。普通提交会预判待暂存内容；提交后再次核对实际 PR diff，不一致则保留本地提交并停止推送。base 不在本地或无法确定时保守拒绝。显式 `--pr --no-push` 参数互斥，执行前拒绝；默认自动 PR 在 `--no-push` 时仍跳过。远端 base 可能在检查后变化，预检不构成远端锁。

安全相关的状态和路径比较显式计入子模块 gitlink 指针变更，即使配置了 `diff.ignoreSubmodules=all` 或子模块忽略选项；已有暂存的 gitlink 变更也会阻止同步。清单仍只接受具体文件，已检出子模块目录不能作为清单项。
