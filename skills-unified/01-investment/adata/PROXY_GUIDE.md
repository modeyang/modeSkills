# Adata 代理配置指南

**更新日期**: 2026-02-13 23:15

---

## 📋 问题描述

`adata` 是基于公开网络接口的数据获取工具，可能会受到以下限制：
- **IP 限制**: 频繁请求可能被封禁
- **速率限制**: 单位时间内请求数量受限
- **反爬策略**: 部分网站可能有反爬机制

---

## 🔧 代理设置方法

### 基础代理设置

```python
import adata

# 设置代理（全局设置，一次生效）
adata.proxy(
    is_proxy=True, 
    ip='60.167.21.27:1133'  # 代理IP:端口
)

# 后续请求都会走代理
res_df = adata.stock.info.all_code()
print(res_df)
```

### 带认证的代理

```python
import adata

# 如果代理需要用户名密码
adata.proxy(
    is_proxy=True,
    ip='username:password@proxy_ip:port'
)
```

### 使用代理 URL

```python
import adata

# 使用代理 URL
adata.proxy(
    is_proxy=True,
    proxy_url='http://username:password@proxy_ip:port'
)
```

### 取消代理

```python
import adata

# 取消代理设置
adata.proxy(is_proxy=False)
```

---

## 🚀 推荐方案：自建代理池

### 方案 1: jhao104/proxy_pool（推荐）

**GitHub**: https://github.com/jhao104/proxy_pool

**特点**:
- ⭐ 开源免费
- ⭐ 爬取免费代理网站
- ⭐ 自动检测代理可用性
- ⭐ 提供 API 接口
- ⭐ 支持定时更新

#### 安装

```bash
# 克隆项目
git clone https://github.com/jhao104/proxy_pool.git
cd proxy_pool

# 安装依赖
pip install -r requirements.txt
```

#### 配置

```python
# setting.py

# 代理接口配置
# 类型: Dict[str, str]
# 键: 代理类型（http/https）
# 值: 对应的代理网站
PROXY_FETCHER = {
    "freeProxy01": [
        "http://www.66ip.cn/mo.php?sxb=&tqsl=100&port=&export=&ktip=&sxa=&submit=%CC%E1%C8%AF&textarea=",
        "http://www.66ip.cn/{0}.shtml",
        "http://www.89ip.cn/index_{0}.html",
    ]
}

# 数据库配置
DB_CONN = 'redis://127.0.0.1:6379'

# 代理配置
# 代理 IP
PROXY_IP = '0.0.0.0'
# 代理端口
PROXY_PORT = 5010

# 代理检测配置
# 代理检测 URL
TEST_URL = 'http://www.baidu.com'
# 代理检测超时时间
TEST_TIMEOUT = 10
```

#### 启动

```bash
# 启动调度器（爬取代理）
python proxyPool.py schedule

# 启动 API 服务
python proxyPool.py server
```

#### 与 adata 集成

```python
import adata
import requests

# 从代理池获取一个可用代理
def get_proxy_from_pool():
    response = requests.get('http://127.0.0.1:5010/get')
    if response.status_code == 200:
        proxy_info = response.json()
        return proxy_info.get('proxy')  # 返回格式: 'ip:port'
    return None

# 设置代理
proxy = get_proxy_from_pool()
if proxy:
    adata.proxy(is_proxy=True, ip=proxy)
    print(f"使用代理: {proxy}")
else:
    print("未能获取可用代理")

# 后续正常使用
df = adata.stock.info.all_code()
print(df)
```

---

### 方案 2: Time1ess/ProxyPool

**GitHub**: https://github.com/Time1ess/ProxyPool

**特点**:
- ⭐ 使用 Scrapy + Redis
- ⭐ 支持多种代理网站
- ⭐ 自动去重和验证
- ⭐ Web UI 界面

#### 安装

```bash
# 克隆项目
git clone https://github.com/Time1ess/ProxyPool.git
cd ProxyPool

# 安装依赖
pip install -r requirements.txt
```

#### 启动

```bash
# 启动 Redis（需要先安装 Redis）
redis-server

# 启动爬虫
scrapy crawl all_proxy

# 启动 Web 服务
python run.py
```

#### 与 adata 集成

```python
import adata
import requests

# 从代理池获取代理
def get_proxy():
    response = requests.get('http://127.0.0.1:5000/get')
    if response.status_code == 200:
        data = response.json()
        return data.get('data')
    return None

# 设置代理
proxy = get_proxy()
if proxy:
    adata.proxy(is_proxy=True, ip=proxy)
    print(f"使用代理: {proxy}")

# 正常使用
df = adata.stock.info.all_code()
print(df)
```

---

## 🌐 第三方代理服务

### 付费代理（推荐，稳定可靠）

| 服务商 | 网址 | 价格 | 特点 |
|--------|------|------|------|
| **快代理** | https://www.kuaidaili.com | 付费 | 国内知名，稳定 |
| **阿布云** | https://www.abuyun.com | 付费 | 高质量，API 完善 |
| **芝麻代理** | https://www.zhimaruanjian.com | 付费 | 价格适中 |
| **太阳代理** | https://www.taiyangruanjian.com | 付费 | 支持协议多 |

### 免费代理（不稳定，不推荐生产使用）

| 网站 | 网址 | 说明 |
|------|------|------|
| **66IP** | http://www.66ip.cn | 国内免费代理 |
| **89IP** | http://www.89ip.cn | 国内免费代理 |
| **IP3366** | http://www.ip3366.net | 免费代理列表 |

---

## 📝 实战案例

### 案例 1: 使用 jhao104/proxy_pool

```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Adata 代理示例 - 使用自建代理池
"""

import adata
import requests
import time
from typing import Optional

class AdataProxyManager:
    """Adata 代理管理器"""
    
    def __init__(self, proxy_pool_url: str = 'http://127.0.0.1:5010'):
        self.proxy_pool_url = proxy_pool_url
        self.current_proxy = None
        
    def get_proxy(self) -> Optional[str]:
        """从代理池获取代理"""
        try:
            response = requests.get(f'{self.proxy_pool_url}/get', timeout=5)
            if response.status_code == 200:
                data = response.json()
                proxy = data.get('proxy')
                self.current_proxy = proxy
                return proxy
        except Exception as e:
            print(f"获取代理失败: {e}")
        return None
    
    def refresh_proxy(self) -> bool:
        """刷新代理"""
        proxy = self.get_proxy()
        if proxy:
            adata.proxy(is_proxy=True, ip=proxy)
            print(f"✅ 代理已刷新: {proxy}")
            return True
        else:
            print("❌ 获取代理失败")
            return False
    
    def delete_proxy(self):
        """删除当前不可用的代理"""
        if self.current_proxy:
            try:
                requests.get(f'{self.proxy_pool_url}/delete?proxy={self.current_proxy}')
                print(f"🗑️ 已删除失效代理: {self.current_proxy}")
                self.current_proxy = None
            except Exception as e:
                print(f"删除代理失败: {e}")

# 使用示例
if __name__ == '__main__':
    # 创建代理管理器
    proxy_manager = AdataProxyManager()
    
    # 初始化代理
    proxy_manager.refresh_proxy()
    
    try:
        # 使用代理获取数据
        df = adata.stock.info.all_code()
        print(f"✅ 成功获取 {len(df)} 条股票数据")
        print(df.head(10))
        
    except Exception as e:
        print(f"❌ 请求失败: {e}")
        # 尝试刷新代理
        if proxy_manager.refresh_proxy():
            # 重试
            df = adata.stock.info.all_code()
            print(f"✅ 重试成功，获取 {len(df)} 条股票数据")
```

### 案例 2: 使用付费代理

```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Adata 代理示例 - 使用付费代理
"""

import adata

# 使用付费代理（示例：快代理）
PROXY_CONFIG = {
    'ip': 'username:password@proxy_ip:port',  # 替换为实际代理信息
    'proxy_url': 'http://username:password@proxy_ip:port'
}

# 设置代理
adata.proxy(
    is_proxy=True,
    ip=PROXY_CONFIG['ip']
)

# 正常使用
try:
    df = adata.stock.market.list_market_current(
        stock_codes=['600519.SH', '000001.SZ']
    )
    print("✅ 代理正常工作")
    print(df)
except Exception as e:
    print(f"❌ 代理请求失败: {e}")
```

---

## ⚠️ 注意事项

### 1. 代理池使用建议

- ✅ **使用自建代理池**：稳定可控，适合长期使用
- ✅ **定期更新代理**：代理可能失效，需要定时刷新
- ✅ **监控代理状态**：记录代理成功率和响应时间
- ✅ **设置超时时间**：避免代理卡住影响请求

### 2. 免费代理注意事项

- ⚠️ **不稳定**：免费代理容易失效
- ⚠️ **速度慢**：响应时间较长
- ⚠️ **不安全**：可能存在安全隐患
- ⚠️ **仅用于测试**：不建议生产环境使用

### 3. 付费代理选择建议

- ✅ **选择知名服务商**：稳定性有保障
- ✅ **按需购买**：根据实际需求选择套餐
- ✅ **先试用后购买**：测试代理质量
- ✅ **注意退款政策**：避免损失

### 4. 请求频率控制

即使使用代理，也要控制请求频率：

```python
import time

# 批量获取数据时，添加延迟
stock_codes = ['000001', '000002', '600519', '600036']

for code in stock_codes:
    df = adata.stock.market.get_market(
        stock_code=code,
        start_date='2023-01-01',
        k_type=1
    )
    print(f"获取 {code} 数据成功")
    
    # 延迟 1 秒，避免请求过快
    time.sleep(1)
```

---

## 🔗 参考链接

### 开源代理池
- [jhao104/proxy_pool](https://github.com/jhao104/proxy_pool) - 推荐
- [Time1ess/ProxyPool](https://github.com/Time1ess/ProxyPool)
- [proxypool GitHub Topics](https://github.com/topics/proxypool)

### 付费代理服务
- [快代理](https://www.kuaidaili.com)
- [阿布云](https://www.abuyun.com)
- [芝麻代理](https://www.zhimaruanjian.com)
- [太阳代理](https://www.taiyangruanjian.com)

### adata 文档
- [快速开始](https://adata.30006124.xyz/quickStart.html)
- [数据列表](https://adata.30006124.xyz/dic/dataList.html)
- [API 参考](https://adata.30006124.xyz/dic/stockInfo.html)

---

## 📚 总结

**推荐方案优先级**：

1. **自建代理池**（jhao104/proxy_pool）- 免费，稳定，适合开发测试
2. **付费代理** - 生产环境推荐，稳定可靠
3. **免费代理** - 仅用于测试，不稳定

**代理设置步骤**：

1. 部署代理池（或购买付费代理）
2. 在代码中设置 `adata.proxy()`
3. 正常使用 adata API
4. 监控代理状态，及时刷新

---

*更新时间: 2026-02-13 23:15*
