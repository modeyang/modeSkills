---
disable-model-invocation: true
name: browser-cookie-helper
description: Get and cache cookies from the user's local browser. Use only when an authorized workflow needs an authenticated session for a website or API; supports Chrome, Firefox, Safari, and Edge.
---

# 🍪 Browser Cookie Helper

从本地浏览器提取 Cookie，**按需请求 + 自动缓存**，零侵入集成。

---

## 核心特性

- 🍪 **按需获取** - A Skill 需要时再请求，不预先生成
- 💾 **自动缓存** - 获取后自动保存到文件
- 🔄 **过期刷新** - 检查文件时间和过期时间，自动刷新
- 🔐 **安全隔离** - 文件权限 600，不进入版本控制

---

## 安装

```bash
pip install browser-cookie3
```

---

## 快速开始（A Skill 参考）

### Step 1: 添加路径 + 导入

```python
import sys
import os

sys.path.insert(0, os.path.expanduser('~/.agents/skills/browser-cookie-helper'))

from browser_cookie_helper import get_cookies, CookieError
```

### Step 2: 获取 Cookie（自动缓存 + 过期检测）

```python
try:
    # 自动检查缓存，过期自动刷新
    cookies = get_cookies('bilibili.com')
    
    # 使用 Cookie 访问 API
    import requests
    response = requests.get('https://api.bilibili.com/xxx', cookies=cookies)
    
except CookieError as e:
    # Cookie 获取失败，降级处理
    print(f"警告：{e}")
```

### Step 3: 或使用 Session（更简洁）

```python
from browser_cookie_helper import get_session

# 获取带 Cookie 的 Session
session = get_session('github.com')

# 直接使用
response = session.get('https://api.github.com/user/repos')
```

---

## API 参考

### `get_cookies(domain, browser='chrome', cookie_dir=None, force_refresh=False)`

获取 Cookie（自动缓存 + 过期检测）

**参数**:
- `domain` (str): 域名（如 'bilibili.com'）
- `browser` (str): 浏览器名称（chrome/firefox/safari/edge）
- `cookie_dir` (str): Cookie 缓存目录（默认：~/.agents/skills/browser-cookie-helper/cookies）
- `force_refresh` (bool): 是否强制刷新（默认：False）

**返回**: Cookie 字典

**示例**:
```python
# 自动检查缓存
cookies = get_cookies('bilibili.com')

# 强制刷新
cookies = get_cookies('bilibili.com', force_refresh=True)
```

### `get_session(domain, browser='chrome', ...)`

获取带 Cookie 的 requests Session

**返回**: `requests.Session` 对象

---

## 完整集成示例

### bilibili-parser

```python
import sys
sys.path.insert(0, os.path.expanduser('~/.agents/skills/browser-cookie-helper'))

from browser_cookie_helper import get_cookies, CookieError

def get_user_favorites():
    """获取用户收藏夹"""
    try:
        cookies = get_cookies('bilibili.com')
        response = requests.get(
            'https://api.bilibili.com/x/v3/fav/folder/created/list-all',
            cookies=cookies
        )
        return response.json()
    except CookieError:
        return None  # 降级为无认证访问
```

### douyin-parser

```python
from browser_cookie_helper import get_session

def get_user_following():
    """获取用户关注列表"""
    session = get_session('douyin.com')
    response = session.get('https://www.douyin.com/aweme/v1/web/user/following/list/')
    return response.json()
```

---

## 缓存策略

| 场景 | 行为 | 耗时 |
|------|------|------|
| 首次请求 | 从浏览器提取 → 保存 → 返回 | ~1 秒 |
| 缓存有效 | 直接读取文件 → 返回 | <10 毫秒 |
| 缓存过期 | 从浏览器提取 → 更新 → 返回 | ~1 秒 |
| 强制刷新 | 忽略缓存 → 从浏览器提取 → 更新 → 返回 | ~1 秒 |

**默认过期时间**: 2 小时

---

## 错误处理

```python
from browser_cookie_helper import get_cookies, CookieError

try:
    cookies = get_cookies('github.com')
except CookieError as e:
    # Cookie 获取失败，降级处理
    print(f"警告：{e}")
```

### 常见错误

| 错误 | 原因 | 解决方案 |
|------|------|---------|
| 无法从浏览器获取 Cookie | 浏览器未安装或未登录 | 检查浏览器，确保已登录 |
| Permission denied (macOS) | 缺少磁盘访问权限 | 系统设置 → 隐私 → 完全磁盘访问权限 → 添加 Terminal |

---

## 安全注意事项

1. **Cookie 文件不提交** - 已添加到 .gitignore
2. **文件权限保护** - 自动设置为 600
3. **Cookie 会过期** - API 自动检测并刷新
4. **尊重 ToS** - 遵守网站服务条款

---

## 支持的浏览器和平台

### 浏览器
- Chrome ✅
- Firefox ✅
- Safari ✅ (macOS)
- Edge ✅

### 常见平台
- bilibili.com
- douyin.com
- xiaohongshu.com
- twitter.com
- github.com
- google.com
- eastmoney.com

---

## 完整文档

- **按需集成方案**: `TECHNOLOGY/OpenClaw/browser-cookie-helper-on-demand.md`
- **能力同步通知**: `SHARED/browser-cookie-helper-sync.md`
- **能力注册表**: `SHARED/capability-registry.json`

---

_创建时间：2026-03-08_  
_集成方案：按需请求 + 自动缓存_
