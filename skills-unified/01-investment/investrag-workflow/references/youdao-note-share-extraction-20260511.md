# 有道云笔记共享链接提取技法 | 2026-05-11

## 问题

有道云笔记共享链接（`share.note.youdao.com`）内容嵌在 iframe 里，常规提取返回"AI摘要"而不返回正文。

## 已知限制

- 未登录状态：只能提取外层 AI 摘要（约24000字符），无法访问正文 iframe
- 正文内容需要网易邮箱/有道云账号登录

## 登录状态提取技法（2026-05-11 验证）

当用户已登录（页面显示"退出当前账号"而非"登录/注册"）：

```bash
# 1. 打开共享链接
opencli browser open "https://share.note.youdao.com/ynoteshare/index.html?id=<ID>&type=note"

# 2. 等待加载后查看页面状态，找到"查看完整摘要"按钮的 ref
opencli browser state
# 找到 [28]<span>查看完整摘要</span>

# 3. 点击该元素（ref=28，数字可能变化，以实际为准）
opencli browser click 28

# 4. 等待展开后重新提取
sleep 2
opencli browser extract --chunk-size 80000
```

## 验证标准

点击成功后，extract 返回的 `total_chars` 从 ~24884 增加到 ~25443，说明展开生效。如果字符数未增加，说明点击未生效，需重试。

> ⚠️ **必须用 `total_chars` 字段验证**：`browser extract` 的 JSON 输出中 `total_chars` 字段比 content 字段更可靠——content 里的 base64 图片数据可能干扰纯文本计数判断。

## 展开后的内容结构

展开后的 AI 摘要包含：
- 核心结论（主题级判断）
- 技术路径对比（如电解质支撑/金属支撑/阳极支撑）
- 成本结构分析
- 供应链动态
- 产能规划

## 适用场景

本技法适用于用户**已登录**有道云笔记的情况。如果用户未登录，只能提取外层摘要，需请用户登录后重新提取，或请用户复制粘贴完整内容。

## 其他尝试（失败路径，记录以免重蹈）

- 直接提取 iframe URL（`share-newEditorV1/bulb.html?disable-cache-tag=...`）：返回空内容
- `--wait` / `--chunk-size` 参数对 iframe 无效
- `browser click` 带 `--ref` 参数：unknown option
- CSS selector `[aria-label='查看完整摘要']`：`selector_not_found`（文字在子元素里）
- 正确方式：用 `browser state` 找到 ref，再用 `browser click <ref>` 点击
