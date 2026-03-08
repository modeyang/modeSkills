# 抖音博主监控 - 轻量级 Skill

> 无需 MCP，直接运行

## 安装

```bash
# 1. 安装依赖（只有 requests）
pip install requests

# 2. 配置 Cookie
cd ~/.agents/skills/douyin-monitor
cp cookie.json.example cookie.json
# 编辑 cookie.json 填入实际 Cookie
```

## 使用

```bash
# 监控单个博主
python douyin_monitor.py <博主 ID 或链接>

# 带通知
python douyin_monitor.py <博主 ID> --webhook <飞书 webhook>

# 查看状态
python douyin_monitor.py --status

# 清除历史
python douyin_monitor.py --clear
```

## 自然语言调用

```
监控抖音博主 https://v.douyin.com/xxx/
检查博主有没有新视频
查看监控状态
清除监控历史
```

## 配置

### Cookie 配置

编辑 `cookie.json`：
```json
{
  "cookie": "sessionid=xxx;ttwid=xxx;..."
}
```

### 通知配置

编辑 `config.json`：
```json
{
  "webhook": "https://open.feishu.cn/open-apis/bot/v2/hook/xxx",
  "interval_minutes": 30
}
```

## 输出

```json
{
  "status": "success",
  "blogger_id": "MS4wLjABAAAAxxx",
  "has_new_video": true,
  "latest_video": {
    "video_id": "7613436533730708774",
    "title": "视频标题",
    "share_url": "https://..."
  }
}
```

## 依赖

- Python 3.8+
- requests（唯一依赖）

## 文件结构

```
douyin-monitor/
├── SKILL.md           # Skill 说明
├── douyin_monitor.py  # 主程序
├── cookie.json        # Cookie 配置
├── config.json        # 通知配置
├── requirements.txt   # 依赖
├── state.json         # 监控状态（运行时生成）
└── monitor.log        # 日志（运行时生成）
```
