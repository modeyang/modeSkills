#!/usr/bin/env python3
"""
Z-Library 全自动下载并上传到 NotebookLM
使用 MCP Playwright 服务进行浏览器自动化
"""

import asyncio
import sys
import json
from pathlib import Path
from urllib.parse import urlparse

# 尝试导入 MCP SDK
try:
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client, StdioServerParameters
except ImportError:
    print("❌ MCP SDK 未安装")
    print("请运行: pip install mcp")
    sys.exit(1)


class ZLibraryMCP:
    """使用 MCP Playwright 服务的 Z-Library 下载器"""

    def __init__(self):
        self.downloads_dir = Path.home() / "Downloads"
        self.temp_dir = Path("/tmp")
        self.config_dir = Path.home() / ".zlibrary"
        self.session = None

    async def connect_mcp(self):
        """连接到 Playwright MCP 服务器"""
        print("🔗 连接到 Playwright MCP 服务器...")
        
        server_params = StdioServerParameters(
            command="npx",
            args=["-y", "playwright@latest"]
        )
        
        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                self.session = session
                
                # 初始化会话
                await session.initialize()
                print("✅ 已连接到 Playwright MCP")
                
                # 获取可用工具列表
                tools = await session.list_tools()
                print(f"📋 可用工具: {[t.name for t in tools]}")
                
                return session

    async def navigate(self, url: str) -> dict:
        """导航到页面"""
        result = await self.session.call_tool("navigate", arguments={
            "url": url,
            "wait_until": "networkidle"
        })
        
        # 解析结果
        content = result.content
        if hasattr(content, 'text'):
            text = content.text
            data = json.loads(text) if text else {}
        else:
            data = content or {}
        
        return data

    async def click(self, selector: str) -> dict:
        """点击元素"""
        result = await self.session.call_tool("click", arguments={
            "selector": selector
        })
        
        content = result.content
        if hasattr(content, 'text'):
            text = content.text
            data = json.loads(text) if text else {}
        else:
            data = content or {}
        
        return data

    async def find_download_link(self) -> str | None:
        """查找下载链接"""
        # 尝试多种选择器
        selectors = [
            'a[href*="/dl/"]',
            'a[href*="pdf"]',
            'a:has-text("PDF")',
            '[class*="download"] a'
        ]
        
        for selector in selectors:
            try:
                result = await self.session.call_tool("evaluate", arguments={
                    "expression": f"""
                        (() => {{
                            const elements = document.querySelectorAll('{selector}');
                            for (let el of elements) {{
                                const href = el.getAttribute('href');
                                const text = el.innerText || '';
                                if (href && href.includes('/dl/')) {{
                                    return {{ selector: '{selector}', href: href, text: text.trim() }};
                                }}
                            }}
                            return null;
                        }})()
                    """
                })
                
                if result and result.content:
                    text = result.content[0].text if hasattr(result.content[0], 'text') else str(result.content[0])
                    data = json.loads(text) if text else {}
                    
                    if data and data.get('href'):
                        print(f"✅ 找到下载链接: {data['href'][:60]}...")
                        return data['href']
                        
            except Exception as e:
                print(f"  尝试选择器 {selector}: {e}")
                continue
        
        return None

    async def is_logged_in(self) -> bool:
        """检查是否已登录"""
        result = await self.session.call_tool("evaluate", arguments={
            "expression": """
                (() => {
                    const content = document.body.innerText || '';
                    const hasLogout = content.includes('退出') || content.includes('Logout');
                    const hasLoginModal = !!document.querySelector('#zlibrary-modal-auth');
                    return { loggedIn: hasLogout && !hasLoginModal, hasModal: hasLoginModal };
                })()
            """
        })
        
        if result and result.content:
            text = result.content[0].text if hasattr(result.content[0], 'text') else str(result.content[0])
            data = json.loads(text) if text else {}
            return data.get('loggedIn', False)
        
        return False

    async def wait_for_download(self, timeout: int = 60) -> dict | None:
        """等待下载完成"""
        print(f"⏳ 等待下载完成 (超时: {timeout}秒)...")
        
        # 由于 MCP 不直接支持下载等待，使用轮询检查
        for i in range(timeout):
            await asyncio.sleep(1)
            
            if (i + 1) % 10 == 0:
                print(f"  已等待 {i+1} 秒...")
        
        # 检查下载目录
        pdf_files = list(self.downloads_dir.glob("*.pdf"))
        pdf_files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        
        # 获取最新的 PDF 文件（排除之前已存在的）
        existing_files = set(f.stat().st_mtime for f in pdf_files if f.stat().st_mtime < asyncio.get_event_loop().time() - 60)
        
        for f in pdf_files:
            if f.stat().st_mtime > asyncio.get_event_loop().time() - timeout:
                size_mb = f.stat().st_size / 1024 / 1024
                print(f"✅ 下载完成: {f.name} ({size_mb:.2f} MB)")
                return f
        
        print("❌ 未检测到新下载的文件")
        return None

    async def close(self):
        """关闭浏览器"""
        if self.session:
            try:
                await self.session.call_tool("close_browser", arguments={})
                print("✅ 浏览器已关闭")
            except:
                pass


async def main():
    """主函数"""
    if len(sys.argv) < 2:
        print("用法: python3 upload_mcp.py <Z-Library URL>")
        sys.exit(1)

    url = sys.argv[1]
    uploader = ZLibraryMCP()

    try:
        # 连接到 MCP 服务器
        await uploader.connect_mcp()

        # 访问书籍页面
        print(f"📖 访问: {url}")
        await uploader.navigate(url)

        # 检查登录状态
        await asyncio.sleep(3)
        is_logged = await uploader.is_logged_in()
        
        if not is_logged:
            print("⚠️  未登录，请先完成登录")
            await uploader.close()
            sys.exit(1)
        
        print("✅ 已登录")

        # 查找并点击下载链接
        download_url = await uploader.find_download_link()
        
        if download_url:
            # 导航到下载链接
            full_url = download_url if download_url.startswith('http') else f"https://zh.zlib.li{download_url}"
            print(f"📥 导航到下载页面...")
            await uploader.navigate(full_url)
            
            # 等待下载
            downloaded_file = await uploader.wait_for_download(timeout=60)
            
            if downloaded_file:
                print(f"\n✅ 下载成功!")
                print(f"📁 文件: {downloaded_file}")
                print(f"📊 大小: {downloaded_file.stat().st_size / 1024 / 1024:.2f} MB")
            else:
                print("⚠️  下载可能正在进行中，请检查下载文件夹")
        else:
            print("❌ 未找到下载链接")

    except Exception as e:
        print(f"❌ 错误: {e}")
        import traceback
        traceback.print_exc()
    finally:
        await uploader.close()


if __name__ == "__main__":
    asyncio.run(main())
