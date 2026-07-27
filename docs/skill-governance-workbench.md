# 技能治理工作台（一期）

本地工作台将受控技能的控制平面与运行态事件汇总为一个计划审批门户。它默认仅监听 `127.0.0.1`；所有新增、编辑、软删除、分发和回滚都先形成带基线哈希的计划，批准后才会执行。

## 启动

macOS 用户可直接双击 `scripts/start_skill_governance_workbench.command`；它会在本机启动工作台、检查端口冲突并打开浏览器。终端中也可运行：

```bash
./scripts/start_skill_governance_workbench.command
```

可选择端口或只启动不打开浏览器：

```bash
./scripts/start_skill_governance_workbench.command --port 8788 --no-browser
```

底层命令仍可直接使用：

```bash
python3 scripts/skill_harness.py workbench serve
```

打开 `http://127.0.0.1:8787`。可使用 `--port` 指定其他本机端口；一期拒绝绑定非回环地址。

## 生命周期操作

```bash
# 只读发现：外部目录不会被复制、启用或写入受控登记册
python3 scripts/skill_harness.py external scan --source /path/to/skills

# 合规与可运行性评估（来源、登记、锁定漂移、密钥字面量、Profile/目标兼容性）
python3 scripts/skill_harness.py evaluate run --profile project/modeskills

# 生成受控技能状态变更计划；先审阅生成的 JSON
python3 scripts/skill_harness.py governance plan --action status --skill mode/mx-findata --status deprecated --output /tmp/status-plan.json

# 只有显式执行才会原子写入控制平面；部署目标仍不会在此命令中变更
python3 scripts/skill_harness.py governance apply --plan /tmp/status-plan.json --execute
```

`governance apply` 会校验计划哈希与控制平面快照；任一文件在计划生成后改变都会拒绝执行。外部候选必须保持隔离，不能通过一期工作台直接进入 Profile 或分发目标。

## 资产、调用审计与测试方案

```bash
# 查看带介绍、状态、分组和调用摘要的治理技能资产
python3 scripts/skill_harness.py asset list

# 记录一次显式调用事件；成功/失败事件需要关联此前的 started 事件
python3 scripts/skill_harness.py telemetry record --event /tmp/started.json

# 为某个受控技能生成治理、同类组和技能专属三层测试方案
python3 scripts/skill_harness.py test-plan generate mode/mx-findata

# 查看任务效果、稳定性、效率成本、安全合规、使用价值和可维护性画像
python3 scripts/skill_harness.py asset capability mode/mx-findata
```

六维画像始终展示数据来源与样本量。没有评测、调用或成本数据时，工作台显示“待采集”，不会将缺失数据误判为低分。测试方案只生成和导出；外部 CI 或人工完成后再导入结果。

运行态审计、评估、发现和治理回执保存在忽略的 `.skill-harness/` 目录；版本化规则和登记册仍位于 `control-plane/`。
