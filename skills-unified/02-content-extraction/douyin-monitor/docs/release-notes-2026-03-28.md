# Douyin Monitor Release Notes (2026-03-28)

发布日期：2026-03-28  
覆盖范围：`phase-design` + `phase-0` ~ `phase-7`

## 概览

本次迭代将 `douyin-monitor` 从单文件脚本演进为可维护的模块化 CLI，补齐了数据一致性、并发安全、损坏文件自恢复、兼容迁移和运维收口能力。

主入口已明确为：

```bash
python scripts/main.py
```

## 分阶段成果

### phase-design

- 形成重构设计与落地计划文档，明确分阶段交付与验证策略。

### phase-0

- 清理历史敏感文件和运行时杂项。
- 建立 `user-data/` 运行时边界与基础忽略规则。

### phase-1

- 引入模块化实现：配置、注册表、状态存储、客户端、服务层、CLI。
- 建立测试基线。

### phase-2

- 文档与工作流切换到 `scripts/main.py`。
- 保留 `douyin_monitor.py` 兼容入口，降低迁移风险。

### phase-3

- 增强 import/export 和状态迁移能力。
- 增加 fixture 驱动测试覆盖。

### phase-4

- 引入文件锁与原子写，提升并发安全性。
- 新增导入失败 pending 队列。
- 接入 CI 基础校验流程。

### phase-5

- 增加 `task.md` / `progress.md` 作为磁盘化上下文与交接记录。

### phase-6

- 增加损坏 JSON 自动恢复机制：
  - 损坏文件自动备份为 `*.corrupt.*`
  - 原子重建安全默认文件
- 增强并发场景与恢复路径测试。

### phase-7

- 对 `douyin_monitor.py` 增加 `stderr` 弃用提醒（不污染 `stdout` JSON）。
- 给出时间线和迁移映射，保障平滑升级。

## 兼容策略

- 保持 `douyin_monitor.py` 兼容入口短期可用，但已进入弃用期。
- 保留 `--simple` / `--json` 兼容窗口，建议尽快迁移。
- 已公布迁移时间线：
  - `2026-03-28`：开始弃用提示
  - `2026-06-30`：`--simple` / `--json` 计划移除时间点
  - `2026-09-30`：`douyin_monitor.py` 兼容入口计划下线

## 已知限制

- 依赖有效 Douyin Cookie；Cookie 过期会导致批量失败。
- 部分短链可能长期不可解析，需通过 pending 队列人工干预。
- 当前仅实现本地文件锁场景，不覆盖跨主机共享存储并发。
- 本 Skill 专注抓取与 JSON 输出，通知/告警由外部工作流负责。

## 升级建议

1. 变更前先备份 `user-data/`。
2. 统一迁移到 `scripts/main.py`，从调用链移除旧参数依赖。
3. 执行一次状态整理：
```bash
python scripts/main.py state migrate --apply
python scripts/main.py state normalize-keys --apply
```
4. 执行基础验证：
```bash
uv run pytest tests -q
python3 -m py_compile scripts/*.py tests/*.py douyin_monitor.py
```
5. 对 cron 场景，优先按运维手册配置错峰与日志落盘。

## 相关文档

- 设计文档：`docs/superpowers/specs/2026-03-28-douyin-monitor-redesign-design.md`
- 实施计划：`docs/superpowers/plans/2026-03-28-douyin-monitor-redesign.md`
- 运维手册：`docs/operator-runbook.md`

