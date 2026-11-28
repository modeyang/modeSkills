# 微信公众号文章图片 OCR 提取工作流

## 问题
微信公众号文章（如"大猫每日信息"）的投研内容往往以图片形式呈现，文字内容极少。需要逐张OCR提取图片中的投资信息。

## 工作流

### Step 1: 获取文章内容和图片列表
```python
# 用 browser 打开文章
browser_navigate(url="https://mp.weixin.qq.com/s/xxx")

# 获取文字内容（通常很少）
browser_console(expression="const paras=document.querySelectorAll('#js_content p'); let text=''; paras.forEach(p=>{if(p.innerText.trim()) text+=p.innerText.trim()+'\\n\\n'}); text;")

# 获取所有图片URL
browser_get_images()
```

### Step 2: 过滤内容图片
从 `browser_get_images()` 返回的图片列表中：
- 排除：头像（alt="作者头像"）、二维码（alt="跳转二维码"）、微信系统图标（alt="划线引导图"等）
- 保留：alt="图片" 或 alt="" 且 width > 400 的内容图
- 通常有 5-15 张内容图

### Step 3: 下载图片到本地
**关键**：`vision_analyze` 无法直接识别微信图片URL（mmbiz.qpic.cn），必须先下载到本地。

```bash
mkdir -p /tmp/wechat_images
curl -sL -o /tmp/wechat_images/img0.png "<微信图片URL>"
```

### Step 4: 逐张 OCR
```python
vision_analyze(
    image_url="/tmp/wechat_images/img0.png",
    question="请完整OCR提取这张图片中的所有文字内容，包括标题、正文、数据、表格、公司名称、股票代码等所有信息。用中文输出。"
)
```

**注意**：`vision_analyze` 最多支持 4 张并行调用。

### Step 5: 整合入库
按 investrag-workflow 标准流程：
1. 原始转写 → `01_sources/raw/transcripts/`
2. 抽取笔记 → `01_sources/extracted/`
3. 公司卡/主题卡 → `02_knowledge/`
4. Signal → `03_memory/signals/`（B+及以上）
5. 更新日志

## 典型文章结构
- **快讯合集**：多条独立投资线索，每张图是一条快讯
- **产业链分析**：一张长图包含完整分析
- **调研纪要**：多张截图拼接

## 注意事项
- 微信图片URL有时效性，建议立即下载
- 图片可能有水印覆盖文字，OCR结果需要人工校验
- 同一文章的图片可能涉及多个不相关主题，入库时需拆分
