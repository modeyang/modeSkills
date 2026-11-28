# 抖音转写失败 CLI 恢复流程（2026-05-28 实测）

## 触发条件

`investrag-source-ingest` 或 `douyin-to-investrag-pipeline` 转写失败，返回：
- `'NoneType' object has no attribute 'task_id'`（后台服务挂了）
- 兜底 `web_search_fallback` 元数据提取返回 `mentioned_tickers: []` + 空 content（视频URL解析成功但内容为空）

**本session案例**：3个抖音视频（算电协同/InP扩产卡点/美伊备忘录）web_search_fallback 均返回空 raw transcript。

## 恢复流程

### 第一步：确认 raw transcript 为空

```bash
wc -c /Users/yanggenxing/INVESTRAG/01_sources/raw/transcripts/douyin_7644434704149830513_久韭究财_算电协同.md
# 如果 <100 bytes，说明 transcript 为空
```

### 第二步：用 douyin-skill CLI 直接转写

```bash
# 获取视频分享链接（从 new_videos.json 或用户提供的URL）
VIDEO_URL="https://www.iesdouyin.com/share/video/7644434704149830513/"

# 用 uv run douyin-skill 转写（120s timeout，防止卡死）
timeout 120 uv run douyin-skill --input "$VIDEO_URL" --mode auto 2>&1 | tail -5
# 成功标志：exit 0 + 1行输出（转写成功）
```

### 第三步：验证转写结果

```bash
# 检查转写文件大小（成功时应 >500 bytes for 1-3min video）
sleep 3  # 转写异步完成，需等待
wc -c ~/INVESTRAG/01_sources/raw/transcripts/douyin_7644434704149830513_*.md

# 成功样例（2026-05-28）：
# - 久韭究财_算电协同.md: 4398 bytes → B+级
# - AI涛哥_InP扩产卡点.md: 1159 bytes → B+级（短但内容精）  
# - 久韭究财_美伊备忘录.md: 5505 bytes → B级（无A股标的）
```

## ⚠️ 关键陷阱：transcribe failed 不一定是视频问题

| 错误模式 | 根因 | 恢复成功率 |
|---------|------|-----------|
| `NoneType.task_id` | 后台转写服务临时故障 | ✅ 高（服务恢复快）|
| `list index out of range` + "未发现视频直链" | 视频URL提取失败 | ⚠️ 中（需浏览器抓取）|
| web_search_fallback 空 | 元数据解析失败 | ✅ CLI douyin-skill 绕过 |

**注意**：web_search_fallback 返回空不一定是真的空——可能是 metadata 提取阶段失败，actual 视频内容仍可通过 CLI 转写获取。

## 短内容 ≠ C级判别法（2026-05-28）

抖音视频时长差异极大，**视频短不代表内容质量低**。判断标准是信息密度和投资逻辑：

| 内容类型 | 时长 | 评级 | 关键指标 |
|---------|------|------|---------|
| 纯情绪/无数据 | 30秒-2分钟 | C级 | 无公司名、无数据 |
| **技术细节（扩产卡点/瓶颈分析）** | 1-3分钟 | **B+级** | 有具体供应链数据+可验证逻辑 |
| 地缘政治，无A股 | 3-5分钟 | B级 | 有逻辑但无标的映射 |
| 产业链深度分析 | 5-10分钟 | A-级 | 跨公司数据+完整逻辑链 |

**本session案例**：
- `AI涛哥_InP扩产卡点`：转写仅1159字节，但内容是**磷化铟扩产卡点——老师傅是核心瓶颈**，具体供应链细节+英伟达40亿锁定InP背景 → B+ Signal ✅
- `久韭究财_美伊备忘录`：转写5505字节，但内容是**地缘政治三组矛盾分析，无A股直接映射** → B级 Signal（pushed: false）

**判断原则**：先判内容是否含具体公司/数据/逻辑，再评估A股标的映射。时间长短只作辅助。

## 文件验证清单

CLI 转写成功后，必须验证：

```
✅ raw transcript 大小 >500 bytes
✅ extracted 抽取笔记已创建（命名：douyin_{id}_{作者}_{标题}_extracted.md）
✅ Signal 文件已创建（如评级 B+ 且有A股标的）
✅ 公司卡/主题卡已更新（用 grep -ri 验证）
✅ log.md 已 prepend 新记录
```

## 参考：本session创建文件

| 视频 | raw (bytes) | extracted (bytes) | Signal tier |
|------|------------|-------------------|-------------|
| 算电协同 | 4398 | 2733 | B+ → Signal ✅ |
| InP扩产卡点 | 1159 | 1537 | B+ → Signal ✅ |
| 美伊备忘录 | 5505 | 2370 | B → Signal（无A股，pushed:false）|

**InP扩产卡点涉及标的**：
- 天孚通信(300394)：InP外延片产能瓶颈
- 中际旭创(300308)：InP光芯片外延片
- 新易盛(300502)：光芯片材料

详见：`investrag-workflow/references/douyin-batch-20260528-ingest-log.md`