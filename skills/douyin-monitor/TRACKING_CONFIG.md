# 抖音博主追踪配置

> 博主：https://v.douyin.com/4WnCI9C1vJw/

---

## 博主信息

| 项目 | 内容 |
|------|------|
| **博主 ID** | `MS4wLjABAAAAnKeRN8QUgooS1pPRqOf_N_jnuztzUyocl0_vUndQFJs` |
| **分享链接** | https://v.douyin.com/4WnCI9C1vJw/ |
| **监控状态** | ✅ 已激活 |
| **最新视频** | 北边邻居 LNG 船的更多细节出来了 |
| **视频 ID** | 7613454421650165439 |
| **发布时间** | 2026-03-05 01:31:36 |

---

## 监控设置

### 监控频率
- **间隔**：30 分钟
- **避免风控**：不低于 30 分钟/次

### 通知方式
- **飞书通知**：待配置（可选）
- **日志记录**：已启用

### 状态文件
- **位置**：`~/.agents/skills/douyin-monitor/state.json`
- **内容**：记录最新视频 ID，避免重复通知

---

## 使用方式

### 手动检查

```bash
cd ~/.agents/skills/douyin-monitor
python3 douyin_monitor.py "https://v.douyin.com/4WnCI9C1vJw/"
```

### 自动监控

#### 方式 1：cron 定时任务

```bash
# 编辑 crontab
crontab -e

# 添加任务（每 30 分钟检查一次）
*/30 * * * * cd /Users/yanggenxing/agent_tech/.agents/skills/douyin-monitor && python3 douyin_monitor.py "MS4wLjABAAAAnKeRN8QUgooS1pPRqOf_N_jnuztzUyocl0_vUndQFJs" >> monitor.log 2>&1
```

#### 方式 2：后台脚本

```bash
# 运行自动监控脚本
./auto_monitor.sh
```

---

## 监控历史

| 时间 | 操作 | 结果 |
|------|------|------|
| 2026-03-05 01:53 | 首次监控 | ✅ 发现视频 7613454421650165439 |
| 2026-03-05 01:54 | 再次检查 | ℹ️ 无新视频 |

---

## 通知配置（可选）

### 飞书机器人

1. 打开飞书群 → 右上角设置
2. 添加机器人 → 创建自定义机器人
3. 获取 webhook URL
4. 编辑 `config.json`：

```json
{
  "webhook": "https://open.feishu.cn/open-apis/bot/v2/hook/xxx"
}
```

### 测试通知

```bash
python3 douyin_monitor.py "MS4wLjABAAAAnKeRN8QUgooS1pPRqOf_N_jnuztzUyocl0_vUndQFJs" --webhook "你的 webhook"
```

---

## 日志查看

```bash
# 实时查看日志
tail -f monitor.log

# 查看最近 10 条
tail -10 monitor.log
```

---

## 状态查看

```bash
# 查看监控状态
python3 douyin_monitor.py --status

# 查看特定博主
python3 douyin_monitor.py --status "MS4wLjABAAAAnKeRN8QUgooS1pPRqOf_N_jnuztzUyocl0_vUndQFJs"
```

---

## 清除历史

```bash
# 清除特定博主
python3 douyin_monitor.py --clear "MS4wLjABAAAAnKeRN8QUgooS1pPRqOf_N_jnuztzUyocl0_vUndQFJs"

# 清除所有
python3 douyin_monitor.py --clear
```

---

**创建时间**：2026-03-05 01:54  
**状态**：✅ 监控中
