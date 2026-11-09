# 博主管理功能交接

## 已完成

Dashboard 已增加「博主管理」视图，面向 FinAgent List **已观测且已入库**的作者，提供：

- 历史内容主题聚类
- 可解释的投资专业度与样本可信度
- 内容结构、处理链路覆盖与查漏补缺排查建议
- 近期推文及 X 原帖链接

实现与完整变更见提交 [`e1711f1d`](https://github.com/modeyang/agent_knb/commit/e1711f1d771667da2aa38b76afad51fd1b5fc714)。主要入口：

- `dashboard/blogger_profiles.py`
- `dashboard/app.py` 的 `/api/bloggers`、`/api/blogger/<username>`
- `dashboard/templates/index.html` 与 `dashboard/static/dashboard.js`

## 验证

- Dashboard 测试：41 项通过
- V3 管线测试：44 项通过
- JavaScript 语法、Python 编译与差异格式检查通过
- 真实库：88 位已观测 List 博主；冷总览约 2.5 秒，缓存命中接近即时

## 重要边界

当前“查漏补缺”仅依据本地已入库历史，不能断言某条 X 推文漏抓。作者时间线回补已实现：重点账号每轮重扫 72 小时，本地已观测的 List 博主按最久未成功同步优先轮转，并把状态写入 `author_timeline_sync_state`。精确的 List 成员覆盖审计仍需要 List-members 快照，因为当前 X 客户端没有该读取能力。

## 后续建议

1. 建立 List membership snapshot，补齐刚加入但尚未被本地观测的博主。
2. 为专业度评分增加人工反馈/回测校准。
3. 需要扩大历史时，优先通过 `x-authors` 对具体作者回填。

## Suggested skills

- `finagent-monitor`：采集、评分与 Dashboard 后续迭代。
- `code-review`：调整评分权重或审计逻辑前的回归审查。
- `handoff`：下一次交接时更新本文件。
