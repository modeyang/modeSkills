# Browser Cookie Helper 集成指南

## 概述

`browser-cookie-helper` 是一个通用 Cookie 获取技能，可以从本地浏览器（Chrome/Firefox/Safari/Edge）中提取 Cookie，供其他 Skills 使用。

---

## 如何在 Skill 中集成

### 方式 1：直接导入（推荐）

```python
import sys
sys.path.insert(0, '/Users/yanggenxing/opensrc/modeSkills/skills/browser-cookie-helper')

from browser_cookie_helper import get_cookies, get_session

# 获取 Cookie 字典
cookies = get_cookies('bilibili.com')

# 或获取带 Cookie 的 Session
session = get_session('bilibili.com')
response = session.get('https://api.bilibili.com/x/web-interface/nav')
```

### 方式 2：CLI 调用

```bash
# 在其他 Skill 的脚本中调用
python /Users/yanggenxing/opensrc/modeSkills/skills/browser-cookie-helper/scripts/get_cookies.py \
  --domain bilibili.com --format json > /tmp/cookies.json
```

---

## 集成到现有 Skills

### bilibili-parser 集成示例

```python
# 在 bilibili-parser 中添加 Cookie 支持
import sys
sys.path.insert(0, '/Users/yanggenxing/opensrc/modeSkills/skills/browser-cookie-helper')
from browser_cookie_helper import get_cookies, BrowserCookieError

def get_bilibili_video_info(bvid, use_browser_cookies=True):
    """获取视频信息，支持使用浏览器 Cookie"""
    import requests
    
    url = f'https://api.bilibili.com/x/web-interface/view?bvid={bvid}'
    
    if use_browser_cookies:
        try:
            cookies = get_cookies('bilibili.com')
            response = requests.get(url, cookies=cookies)
        except BrowserCookieError:
            # 降级为无 Cookie 访问
            response = requests.get(url)
    else:
        response = requests.get(url)
    
    return response.json()
```

### douyin-parser 集成示例

```python
# 在 douyin-parser 中添加 Cookie 支持
from browser_cookie_helper import get_session, BrowserCookieError

def get_douyin_user_info(sec_user_id, use_browser_cookies=True):
    """获取抖音用户信息"""
    import requests
    
    url = f'https://www.douyin.com/user/{sec_user_id}'
    
    if use_browser_cookies:
        try:
            session = get_session('douyin.com')
            response = session.get(url)
        except BrowserCookieError:
            session = requests.Session()
            response = session.get(url)
    else:
        response = requests.get(url)
    
    return response.text
```

---

## 可集成的 Skills 列表

| Skill | 域名 | 增强功能 |
|-------|------|---------|
| **bilibili-parser** | bilibili.com | 获取收藏、历史、关注列表 |
| **douyin-parser** | douyin.com | 获取点赞、关注、收藏 |
| **a-share-stock-dossier** | eastmoney.com | 获取自选股、持仓 |
| **notebooklm** | google.com | 复用 Google 登录状态 |
| **bird-cli** | twitter.com | 复用 Twitter 登录状态 |

---

## 最佳实践

### 1. 优雅降级

```python
from browser_cookie_helper import get_cookies, BrowserCookieError

def fetch_with_cookies(domain, url):
    """带优雅降级的请求"""
    import requests
    
    try:
        cookies = get_cookies(domain)
        return requests.get(url, cookies=cookies)
    except BrowserCookieError:
        # Cookie 获取失败，降级为无 Cookie 访问
        return requests.get(url)
```

### 2. Cookie 缓存

```python
import time
from browser_cookie_helper import get_cookies

class CookieCache:
    def __init__(self, ttl=3600):
        self.cache = {}
        self.ttl = ttl
    
    def get(self, domain):
        if domain in self.cache:
            cookies, timestamp = self.cache[domain]
            if time.time() - timestamp < self.ttl:
                return cookies
        
        cookies = get_cookies(domain)
        self.cache[domain] = (cookies, time.time())
        return cookies

# 使用
cache = CookieCache()
cookies = cache.get('github.com')
```

### 3. 多浏览器回退

```python
from browser_cookie_helper import get_cookies, BrowserCookieError

def get_cookies_with_fallback(domain):
    """尝试多个浏览器"""
    for browser in ['chrome', 'firefox', 'safari']:
        try:
            cookies = get_cookies(domain, browser=browser)
            if cookies:
                return cookies, browser
        except BrowserCookieError:
            continue
    
    raise BrowserCookieError(f"No cookies found for {domain}")
```

---

## 安全注意事项

1. **不要提交 Cookie** - 添加到 `.gitignore`
2. **定期刷新** - Cookie 会过期
3. **限制使用频率** - 避免被封禁
4. **尊重 ToS** - 遵守网站服务条款

---

## 更新现有 Skill 的步骤

1. **添加依赖**
   ```txt
   # requirements.txt
   browser-cookie3>=0.19.1
   ```

2. **更新 SKILL.md**
   ```markdown
   ## Cookie 支持（可选）
   
   本 Skill 支持使用浏览器 Cookie 获取已登录用户的数据。
   
   ```bash
   pip install browser-cookie3
   ```
   ```

3. **修改脚本**
   - 导入 `browser_cookie_helper`
   - 添加 `use_browser_cookies` 参数
   - 实现优雅降级

---

## 测试

```bash
# 测试 Cookie 获取
python /Users/yanggenxing/opensrc/modeSkills/skills/browser-cookie-helper/scripts/get_cookies.py \
  --domain github.com --format json
```