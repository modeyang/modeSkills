# git-task-sync

> 面向多 Agent 协同与开发者环境的任务产物精确 Git 同步技能（Manifest-Driven Git Sync）。

在多 Agent 协同、包含未提交草稿或本地编辑配置（如 `.obsidian/`、临时 spec）的工作区中，防止任何形式的 `git add .` 导致盲目全量暂存污染代码库，严格按显式文件白名单清单安全交付指定产物。

---

## 快速上手与 CLI 调用入口

本技能提供直接脚本路径调用与基于技能目录的 Python 模块调用两种方式。

### 1. 仓库根目录直接运行（Direct Path）

```bash
# 预览拟同步内容（Dry-run；继续提交时先准备 CHANGELOG.md 并加入清单）
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py \
  --files Wiki/example.md 'notes with spaces.md' \
  --message "docs: update task deliverables" \
  --dry-run

# 仅本地提交，不推送远端
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py \
  --files Wiki/example.md CHANGELOG.md \
  --message "docs: update task deliverables" \
  --no-push

# 完整暂存、提交并推送到远端分支
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py \
  --files Wiki/example.md CHANGELOG.md \
  --message "docs: update task deliverables"

# 推送独立分支并自动创建 Pull Request（--pr）
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py \
  --files Wiki/example.md CHANGELOG.md \
  --message "feat: new task deliverables" \
  --pr
```

### 2. 技能目录下作为模块运行（Module Execution）

```bash
cd skills-unified/06-utilities/git-task-sync

# 模块方式运行
python3 -m scripts.sync \
  --files README.md \
  --message "docs: update skill documentation" \
  --dry-run
```

---

## 任务变更日志

通过 Skill 完成新任务的实际提交前，在仓库根目录维护 `CHANGELOG.md`：在「未发布」段记录任务摘要、需求、实现、验证、限制与交付路径，并将它加入显式 `--files` 清单。预览-only 不写日志；`--retry-push` 和 `--retry-pr` 不追加，使用原提交的精确路径清单。`sync.py` 本身不会生成日志，直接调用 CLI 时由调用方维护。旧 `CHANGELOGS.md` 不再作为写入目标；仅在独有内容已合并后删除。

## 轻量判定：direct 还是 worktree

```bash
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py --decide --files Wiki/log.md
```

只读判定，输出 `[DECIDE] direct`（清单外无需要隔离的改动，可直接同步）或 `[DECIDE] worktree`（存在无关改动或已有暂存，建议隔离工作区）。不联网、不改 index，只读取本地 `git status`/index/config。仅支持与 `--files` 同用，其他操作参数会报错。仓库可用 `git config --add git-task-sync.noisePath <路径>` 声明环境噪声目录（如 `.obsidian`），路径按仓库根相对解释、目录边界严格，命中噪声的无关脏改动不触发 worktree。同一文件内的混合改动无法识别，判定会逐个点名清单内的已跟踪脏文件，仍需人工看 diff。

## 参数说明 (CLI Flags)

| 参数 | 缩写 | 必选/可选 | 说明 |
| --- | --- | --- | --- |
| `--files` | `-f` | 必选 | 显式文件清单，支持多个文件路径（空格分隔）。严禁为空。 |
| `--message` | `-m` | 互斥必选 | 提交说明文本。与 `--message-file` 二选一。 |
| `--message-file` | - | 互斥必选 | UTF-8 编码的提交说明文件路径。与 `--message` 二选一。 |
| `--push / --no-push` | - | 可选 | 是否推送到远程分支。**当前默认开启 `--push`**；离线提交或仅本地提交时需显式指定 `--no-push`。 |
| `--pr / --no-pr` | - | 可选 | 推送非主干分支后是否自动通过 `gh` CLI 创建 Pull Request。默认开启；设置 `git config git-task-sync.autoPr false` 关闭；显式参数优先。默认自动 PR 在主干跳过；显式 `--pr` 禁止主干目标。 |
| `--online-plan` | - | 可选 | 联系实际 push 目标，只读检查分支、默认分支、主干保护及有效 PR 意图；不修改 index、HEAD、工作树或远端。 |
| `--allow-primary` | - | 可选 | 仅与 `--no-pr` 同用，一次性允许不同名分支推受保护主干；明确 `--pr` 不可覆盖。 |
| `--retry-pr COMMIT` | - | 可选 | 对已推送的完整 HEAD SHA 仅重试 PR；要求单父提交及相对远端 base 的完整 PR 差异均精确匹配清单，远端分支等于该提交；不暂存、提交或推送。 |
| `--dry-run` | - | 可选 | 预览模式。仅输出拟暂存文件与提交信息，零修改 Git 状态，不连接远端。 |
| `--retry-push COMMIT`| - | 可选 | 显式推送重试。当先前推送失败保留了本地提交时，传入完整的 40 位 HEAD SHA 显式授权重试推送。 |

---

## 调用授权与默认行为

1. **显式调用授权**：本技能无任何后台常驻服务或文件监听器，必须由人类开发者或上层 Agent 在任务完成时显式调用。
2. **推送默认开启**：当前默认开启推送（`--push`），会自动推送到当前分支对应的 upstream（无配置时 fallback 到 `origin/<current_branch>`）。如需本地审查，请显式传入 `--no-push`。
3. **推送失败与重试授权**：若远端推送失败（如网络超时或对端拒绝），退出码为 2，已创建的本地 commit 保留。重试用 `--retry-push <FULL_HEAD_SHA>`，调用方须先审查该提交。清单须精确匹配单父提交的所有变更路径，含删除和重命名两端；已有远端目标须等于父提交或 HEAD，目标仍缺失时父提交须等于实际远端的某个分支 tip。普通无变更重跑只会跳过，不会补推。
4. **独立分支 PR 协同闭环**：推送到非主干分支的任务产物，默认开启 `--pr`（可通过 `--no-pr` 或 `git config git-task-sync.autoPr false` 关闭）。推送成功后自动调用 `gh pr create` 生成 PR 链接（输出 `[PR] <url>` 或 `[PR-EXISTS] <url>`），确保在 GitHub 远端可见并进入评审看板，防止任务分支遗忘在本地。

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

## 关键安全边界与防呆约束 (No False Promises)

本技能设计遵循保守安全原则，明确不作超出边界的承诺：

1. **清单无法隔离同一文件内的混合修改（Manifest cannot isolate same-file edits）**：
   - 清单仅以“文件”为隔离单位。若某个白名单文件内同时包含了其他任务未定稿的改动，`git add` 会将该文件内的所有当前修改一并暂存提交。
   - **调用方必须在同步前自行检查 diff**；若发现同一文件存在交叉修改，必须先手工拆分或使用独立的 Git worktree 隔离。
2. **无后台自动监听器（No background listener）**：
   - 技能不监听编辑器事件、文件系统变动或宿主消息，纯按需显式执行。
3. **预先拒绝脏暂存区（Upfront index refusal）**：
   - 在开始暂存前，若检测到 Git 索引已存在暂存变更（包括 intent-to-add），技能会立即报错退出（Exit Code 1），绝不盲目合并不相干的已有暂存内容。
4. **实际推送目标与安全首次推送**：
   - 解析并预检单一实际 push URL，拒绝多个 push URL；最终固定使用同一地址及已校验的完整提交 SHA，避免 fetch/push 地址差异和 hook 修改 pushurl 后偏移目标。
   - 已有目标分支的 tip 须等于提交前 HEAD。目标分支不存在时，只有本地 HEAD 等于该实际推送仓库的某个分支 tip，才允许普通推送创建新分支。
   - 空远端或未发布本地祖先会在暂存前被拒绝（退出码 1）。只检查远端当前分支 tip，不 fetch 或搜索完整历史；旧祖先即使存在于远端历史也可能被保守拒绝。传输/认证失败返回 2。
5. **绝不自动拉取/衍合/强推（No automatic pull/rebase/force）**：
   - 当检测到本地与远端分叉或远端超前时，技能拒绝推送，保留本地已提交状态，绝不自动执行 `git pull`、`git rebase` 或 `git push --force`。
6. **输入路径严格审查**：
   - 自动拒绝空参数、仓库外部路径、目录、符号链接、`.git` 及实际 git-dir/common-dir 元数据路径（包括位于 worktree 内的普通名称目录）、pathspec magic 和忽略文件。
   - 删除文件可正常提交；当前 HEAD 刚删除的路径可幂等重跑或显式补推。重命名视为删除与新增两个字面路径，未列出的来源路径不会自动带入。
7. **幂等性保障**：
   - 若白名单中的文件在工作区内没有修改（干净状态），工具输出 `[SKIPPED]` 并返回退出码 0，不产生空提交也不连接远端。
8. **进行中的操作与用户 hooks**：
   - 要求已有 HEAD；merge、cherry-pick、revert、rebase 或 sequencer 进行中时，在暂存前拒绝。
   - 用户 hooks 正常执行。提交后必须与暂存时记录的完整 tree 一致，且唯一父提交等于预检 HEAD。hook 带入额外文件、遗漏目标、改写内容或祖先时，退出 2，输出 `[LOCAL-COMMIT]`，明确本地提交保留、未推送，供人工检查修正。
   - commit 失败保留当时暂存状态（可能含 hook 修改）；不自动 reset，需先解决暂存状态再运行。
9. **并发与日志边界**：
   - 校验不提供并发索引锁或沙箱，不承诺保全并发写者的暂存；请协调写者或隔离 worktree。提交校验只能阻止检测到的问题被推送，无法撤销 hook 副作用或本地提交。
   - Git stderr 和推送 URL 不回显，Git 执行/启动失败仅报告安全阶段错误。路径、提交说明仍是调用者提供的文本，不应包含秘密。

---

## 退出状态码与结构化输出

### 退出状态码 (Exit Codes)

- `0`：执行成功（或 `--dry-run` 预览完成、或幂等跳过 `[SKIPPED]`）。
- `1`：业务/防呆校验失败（非法清单、已有暂存、游离 HEAD、进行中的 Git 操作、历史分叉或首次推送基点不安全等）。
- `3`：推送成功但 PR 未完成；使用 `--retry-pr FULL_HEAD_SHA`。
- `2`：Git 执行/环境异常（含 Git 缺失、传输/推送失败）或提交后校验失败；后者保留本地提交、停止推送。

### 输出协议标记 (Stdout Prefixes)

- `[DRY-RUN]`：预览拟处理的文件列表与提交信息。
- `[STAGED]`：成功进入 Git 暂存区的文件路径。
- `[COMMITTED]`：通过完整 tree/唯一父提交校验的本地完整 SHA 与提交说明。
- `[LOCAL-COMMIT]`：校验不匹配的本地提交 SHA；保留待检查、未推送，退出码 2。
- `[PUSHED]`：成功推送的目标远程分支信息（如 `origin/main`）；目标分支与当前分支不同时会附 `(current branch X -> pushed to Y)` 标注，并同步更新本地 tracking ref（更新失败只提示，不改变退出码）。
- `[PR]`：Pull Request 成功创建的 GitHub 访问链接。
- `[PR-EXISTS]`：该分支已存在开放的 PR 链接。
- `[SKIPPED]`：跳过操作说明（如目标文件无改动，或指定了 `--no-push`）。

---

## 测试套件

本技能使用 Python 标准库 `unittest`，通过公开 CLI 在临时 Git 仓库与本地 bare remote 中回归；shell shim 注入合成诊断和传输失败，空 PATH 检查 Git 缺失，不使用真实凭据或推送真实仓库。

```bash
# 运行全部测试套件
python3 -m unittest discover -s skills-unified/06-utilities/git-task-sync/tests -v
```

> **注意**：测试清理逻辑使用系统安装的 `trash` CLI（避免递归硬删除 `rm -rf`），运行测试前请确保环境中已具备 `trash` 命令。

普通提交、`--retry-push` 和 `--retry-pr` 如需创建或复用 PR，均在写入前读取**实际推送仓库**的默认分支，并要求相对唯一 merge base 的完整 PR 变更路径与授权清单完全一致（删除和重命名的两端分别计入）。普通提交会预判待暂存内容；提交后再次核对实际 PR diff，不一致则保留本地提交并停止推送。base 不在本地或无法确定时保守拒绝。显式 `--pr --no-push` 参数互斥，执行前拒绝；默认自动 PR 在 `--no-push` 时仍跳过。远端 base 可能在检查后变化，预检不构成远端锁。

安全相关的状态和路径比较显式计入子模块 gitlink 指针变更，即使配置了 `diff.ignoreSubmodules=all` 或子模块忽略选项；已有暂存的 gitlink 变更也会阻止同步。清单仍只接受具体文件，已检出子模块目录不能作为清单项。
