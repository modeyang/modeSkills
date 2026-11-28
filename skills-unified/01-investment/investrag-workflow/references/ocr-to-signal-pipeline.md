# OCR → Signal Pipeline（2026-06-19）

## 背景
每日图片 OCR 提取任务（cron job）最初是 `no_agent` 模式，脚本硬编码「不创建 Signal」。
用户明确要求：B+ 及以上评级内容必须创建 Signal。

## 架构模式：Script + Agent 两阶段

当 no_agent 脚本需要后续 LLM 推理（如 Signal 创建）时，采用两阶段模式：

```
Stage 1 (Script): 数据采集 + 初步分类 → 标记 signal_candidate
Stage 2 (Agent): 读取候选 → 执行完整 investrag-workflow Signal 创建
```

### 脚本改造要点
1. LLM prompt 移除「不要新建Signal」，改为要求评级 + 标注 signal_candidate
2. frontmatter 新增 `signal_candidate: true/false` 字段
3. 报告中标记「🎯 Signal候选」

### Cron Job 配置
- `no_agent: false`（必须是 agent 模式）
- `skills: ["investrag-workflow"]`
- prompt 三步：运行脚本 → 识别候选 → 创建 Signal

## 踩坑：no_agent 标志不可原地更新
cronjob update 工具无法将 `no_agent: true` 改为 `false`。
**必须先 remove 再 create**，不能只 update。

```bash
# ❌ 不可行：update 不支持切换 no_agent
cronjob(action='update', job_id='xxx', no_agent=false)

# ✅ 正确：删除重建
cronjob(action='remove', job_id='xxx')
cronjob(action='create', ..., no_agent=false)  # 默认就是 false
```

## Signal 文件规范
B+ Signal 文件路径：`03_memory/signals/YYYY-MM-DD_<主题>_<核心信号>_<grade>.md`

Frontmatter 必须包含：
```yaml
signal_targets: [...]
trigger_conditions: [...]
risk_flags: [...]
evidence_refs: [...]
pushed: false
```

## 适用范围
此模式适用于所有「脚本采集 + agent 推理」场景：
- 图片 OCR → Signal（当前）
- 新闻抓取 → 投资信号
- 数据监控 → 异常分析 → 行动建议
