# 图片风格参考

本文件定义了支持的图片生成风格及其特点。

## 预设风格

### modern
现代简约风格，适合大多数文章类型。

**特点**：
- 干净的线条和构图
- 适度的色彩饱和度
- 专业、现代感

**适用场景**：
- 科技文章
- 商业内容
- 教程文档

**关键词**: modern, clean, minimalist, professional, sleek

### colorful
色彩丰富的风格，适合需要视觉冲击力的内容。

**特点**：
- 高饱和度色彩
- 动态、活力感
- 吸引眼球

**适用场景**：
- 创意类文章
- 生活方式内容
- 轻松读物

**关键词**: vibrant colors, colorful, dynamic, bold, energetic

### minimal
极简主义风格，以简洁为主。

**特点**：
- 黑白或单色调
- 大量留白
- 抽象表现

**适用场景**：
- 高端商务
- 哲学思考
- 极简设计相关

**关键词**: minimalist, simple, clean lines, monochrome, abstract

### illustration
插画风格，手绘感。

**特点**：
- 手绘质感
- 艺术感强
- 温暖、亲切

**适用场景**：
- 儿童内容
- 文学作品
- 情感类文章

**关键词**: digital illustration, artistic, hand-drawn style, warm, creative

### photography
摄影风格，写实逼真。

**特点**：
- 照片级真实感
- 专业摄影构图
- 高分辨率

**适用场景**：
- 产品介绍
- 旅游文章
- 美食内容

**关键词**: photorealistic, professional photography, high detail, realistic

### abstract
抽象艺术风格。

**特点**：
- 创意构图
- 概念化表现
- 艺术性强

**适用场景**：
- 概念解释
- 技术文章
- 创新内容

**关键词**: abstract art, creative, artistic, conceptual, unique

## 自定义风格

你可以组合关键词创建自定义风格：

```json
{
  "style": "modern, blue theme, technology"
}
```

### 色彩主题

- `blue theme`: 蓝色系
- `warm colors`: 暖色调（橙、红、黄）
- `cool colors`: 冷色调（蓝、绿、紫）
- `pastel`: 柔和色调
- `high contrast`: 高对比度
- `black and white`: 黑白

### 艺术风格

- `watercolor`: 水彩画风格
- `oil painting`: 油画风格
- `pencil sketch`: 铅笔素描
- `digital art`: 数字艺术
- `3D render`: 3D 渲染

### 构图风格

- `centered`: 居中构图
- `rule of thirds`: 三分法构图
- `symmetrical`: 对称构图
- `asymmetric`: 非对称构图
- `minimalist composition`: 极简构图

## 风格组合建议

根据文章类型选择合适的风格组合：

| 文章类型 | 推荐风格 | 理由 |
|---------|---------|------|
| 技术教程 | modern, blue theme | 专业、清晰 |
| 商业分析 | minimal, professional | 简洁、严肃 |
| 创意写作 | colorful, artistic | 活力、创意 |
| 产品介绍 | photography, high detail | 真实、可信 |
| 情感故事 | illustration, warm | 温暖、亲切 |
| 新闻资讯 | modern, clean | 现代、清晰 |

## 提示词增强

为了获得更好的效果，可以在风格关键词后添加增强词：

```
# 基础
modern

# 增强
modern, high quality, detailed, professional

# 高级
modern, high quality, detailed, professional, 4K, trending on artstation
```

## 示例

### 科技文章
```
style: modern, blue theme, technology, futuristic
效果: 蓝色调的现代科技感图片，适合AI、编程等主题
```

### 健康生活
```
style: colorful, fresh, vibrant, natural
效果: 色彩鲜艳、充满活力的图片，适合健康、运动主题
```

### 商业分析
```
style: minimal, professional, clean, corporate
效果: 简洁专业的图片，适合商业、金融主题
```
