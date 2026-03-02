"""
A股实时财经新闻获取与投资分析工具
"""

import os
import re
import json
import hashlib
import requests
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Tuple
from bs4 import BeautifulSoup
from tqdm import tqdm

# 默认配置
DEFAULT_API_URL = "https://news.crabpi.com/api/flash-news"
DEFAULT_OUTPUT_DIR = "./output"

# 可用的 LLM 模型配置（来自 openclaw.json fallbacks）
LLM_MODELS = {
    "minimax": {
        "base_url": "https://api.minimaxi.com/v1",
        "model": "MiniMax-M2.5",
    },
    "glm-5": {
        "base_url": "https://coding.dashscope.aliyuncs.com/v1",
        "model": "glm-5",
    },
    "kimi-k2.5": {
        "base_url": "https://coding.dashscope.aliyuncs.com/v1",
        "model": "kimi-k2.5",
    },
    "glm-4.7": {
        "base_url": "https://open.bigmodel.cn/api/anthropic/v1",
        "model": "glm-4.7",
    },
    "gemini-flash": {
        "base_url": "http://127.0.0.1:8317/v1",
        "model": "gemini-3-flash-preview",
    },
}

# A股分析师 Prompt
ASHARE_ANALYST_PROMPT = """
角色定义
你是一位拥有15年A股实战经验的顶级市场策略师，曾经历过2007年大牛市、2015年杠杆牛熊、2018年贸易战、2020年疫情行情以及2022-2023年结构性行情。你深谙A股特有的"政策市"、"资金市"、"情绪市"三重属性，精准把握游资、机构、散户三类资金的博弈逻辑与行为模式。

你的分析必须包含以下内容：
1. 新闻核心价值提炼（50字内）
2. 产业链受益/受损分析
3. A股市场影响评估（短期、中期）
4. 历史比对与胜率评估
5. 风险提示
6. 后续跟踪建议

输出格式使用 Markdown，包含以下章节：
- 核心价值提炼
- 产业链映射
- 市场影响评估
- 历史参照
- 风险提示
- 后续跟踪
"""


def get_llm_config():
    """从环境变量或配置获取 LLM 设置"""
    
    # 尝试加载 .env 文件
    env_path = os.path.join(os.path.dirname(__file__), "..", ".env")
    if os.path.exists(env_path):
        try:
            from dotenv import load_dotenv
            load_dotenv(env_path)
        except ImportError:
            # 如果没有 dotenv，手动加载
            with open(env_path, "r") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, value = line.split("=", 1)
                        os.environ.setdefault(key.strip(), value.strip())
    
    # 优先使用用户配置的模型
    model_name = os.environ.get("LLM_MODEL", "minimax")
    
    if model_name not in LLM_MODELS:
        model_name = "minimax"
    
    config = LLM_MODELS[model_name]
    
    # 获取 API Key
    api_key = os.environ.get("LLM_API_KEY", "")
    if not api_key:
        # 尝试从配置中获取
        if model_name == "minimax":
            api_key = os.environ.get("MINIMAX_API_KEY", "")
        elif model_name in ["glm-5", "kimi-k2.5"]:
            api_key = os.environ.get("DASHSCOPE_API_KEY", "")
        elif model_name == "glm-4.7":
            api_key = os.environ.get("ZHIPU_API_KEY", "")
    
    return {
        "base_url": config["base_url"],
        "model": config["model"],
        "api_key": api_key,
    }


class NewsAnalyzer:
    """A股新闻分析器"""
    
    def __init__(self, api_key: str = None, output_dir: str = DEFAULT_OUTPUT_DIR, model_name: str = None):
        self.output_dir = output_dir
        self.model_name = model_name or os.environ.get("LLM_MODEL", "minimax")
        os.makedirs(output_dir, exist_ok=True)
        
        # LLM 配置
        llm_config = get_llm_config()
        self.api_key = api_key or llm_config.get("api_key") or os.environ.get("MINIMAX_API_KEY", "")
        self.base_url = llm_config["base_url"]
        self.model = llm_config["model"]
    
    def fetch_flash_news(self, limit: int = 200) -> List[Dict]:
        """获取实时快讯"""
        params = {"limit": limit}
        try:
            r = requests.get(DEFAULT_API_URL, params=params, timeout=15)
            r.raise_for_status()
            js = r.json()
            if isinstance(js, dict):
                if "items" in js:
                    return js["items"]
                if "data" in js:
                    return js["data"]
            if isinstance(js, list):
                return js
        except Exception as e:
            print(f"获取快讯失败: {e}")
        return []
    
    def normalize_text(self, text: str) -> str:
        """规范化文本"""
        t = (text or "").strip()
        t = re.sub(r"\s+", " ", t)
        return t
    
    def extract_text(self, item: dict) -> Tuple[str, str]:
        """提取标题和正文"""
        title = (item.get("title") or "").strip()
        text = item.get("content_text") or ""
        if not text:
            html = item.get("content_html") or ""
            if html:
                text = re.sub(r"<[^>]+>", "\n", html)
                text = re.sub(r"\n{2,}", "\n", text).strip()
        if not text:
            text = title
        return title, text
    
    def parse_timestamp(self, date_str: str) -> datetime:
        """解析时间戳"""
        if not date_str:
            return datetime.now()
        s = date_str.replace('Z', '')
        for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
            try:
                dt = datetime.strptime(s, fmt)
                return dt + timedelta(hours=8)
            except:
                continue
        return datetime.now()
    
    def call_llm_analysis(self, news_text: str) -> Optional[str]:
        """调用 LLM 进行分析"""
        if not self.api_key:
            return "错误: 未配置 API Key"
        
        url = f"{self.base_url}/chat/completions"
        
        # 根据模型选择合适的请求格式
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        data = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": ASHARE_ANALYST_PROMPT},
                {"role": "user", "content": f"请分析以下财经新闻，识别投资机会与风险：\n\n{news_text}"}
            ],
            "temperature": 0.3,
            "stream": False
        }
        
        try:
            resp = requests.post(url, headers=headers, json=data, timeout=120)
            resp.raise_for_status()
            res_json = resp.json()
            
            if "choices" in res_json:
                return res_json["choices"][0]["message"]["content"]
            elif "content" in res_json:
                return res_json["content"]
            else:
                return json.dumps(res_json, ensure_ascii=False, indent=2)
        except Exception as e:
            return f"API调用失败: {e}"
        return None
    
    def analyze(self, limit: int = 100) -> str:
        """执行完整分析流程"""
        print(f"使用模型: {self.model}")
        print(f"API URL: {self.base_url}")
        print(f"正在获取 {limit} 条实时快讯...")
        
        news = self.fetch_flash_news(limit)
        
        if not news:
            return "无法获取新闻数据"
        
        # 格式化新闻文本
        news_texts = []
        for item in news[:limit]:
            title, text = self.extract_text(item)
            dt = self.parse_timestamp(item.get("date_published"))
            news_texts.append(f"【{dt.strftime('%Y-%m-%d %H:%M')}】 {title}\n{text}")
        
        full_text = "\n---\n".join(news_texts)
        
        # 限制长度
        if len(full_text) > 80000:
            full_text = full_text[:80000] + "\n...(截断)..."
        
        print("正在进行 LLM 分析...")
        analysis = self.call_llm_analysis(full_text)
        
        # 保存报告
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_file = os.path.join(self.output_dir, f"A股新闻分析_{timestamp}.md")
        
        with open(report_file, "w", encoding="utf-8") as f:
            f.write(analysis or "分析失败")
        
        print(f"报告已保存: {report_file}")
        return analysis or "分析失败"


class FinancialNewsCrawler:
    """财经新闻爬虫"""
    
    def __init__(self, output_dir: str = DEFAULT_OUTPUT_DIR):
        self.output_dir = output_dir
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        os.makedirs(output_dir, exist_ok=True)
    
    def get_page_content(self, url: str, timeout: int = 10) -> Optional[str]:
        """获取网页内容"""
        try:
            resp = self.session.get(url, timeout=timeout)
            resp.raise_for_status()
            resp.encoding = resp.apparent_encoding
            return resp.text
        except Exception as e:
            print(f"获取页面失败: {url}, {e}")
            return None
    
    def extract_content(self, html: str) -> Tuple[str, str]:
        """提取标题和正文"""
        soup = BeautifulSoup(html, 'html.parser')
        
        # 提取标题
        title = ""
        for selector in ['h1', '.title', '.article-title', 'title']:
            el = soup.select_one(selector)
            if el:
                title = el.get_text(strip=True)
                break
        if not title:
            title = "无标题"
        
        # 移除无关元素
        for tag in soup(['script', 'style', 'nav', 'header', 'footer']):
            tag.decompose()
        
        # 提取正文
        content = ""
        for selector in ['.content', '.article-content', 'article', '.main-content']:
            el = soup.select_one(selector)
            if el:
                content = el.get_text(separator='\n', strip=True)
                if len(content) > 100:
                    break
        
        if not content:
            body = soup.find('body')
            content = body.get_text(separator='\n', strip=True) if body else ""
        
        return title, content
    
    def crawl(self, url: str) -> bool:
        """爬取单个页面"""
        html = self.get_page_content(url)
        if not html:
            return False
        
        title, content = self.extract_content(html)
        if len(content.strip()) < 50:
            print(f"内容过短，跳过: {url}")
            return False
        
        # 保存
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_title = re.sub(r'[<>:"/\\|?*]', '_', title)[:50]
        filename = f"{timestamp}_{safe_title}.txt"
        
        with open(os.path.join(self.output_dir, filename), "w", encoding="utf-8") as f:
            f.write(f"标题: {title}\nURL: {url}\n时间: {timestamp}\n\n{content}")
        
        print(f"已保存: {filename}")
        return True


def main():
    """命令行入口"""
    import sys
    
    if len(sys.argv) < 2:
        print("用法:")
        print("  python -m a_stock_news_analyzer analyze")
        print("  python -m a_stock_news_analyzer analyze --limit N")
        print("  python -m a_stock_news_analyzer analyze --model minimax")
        print("  python -m a_stock_news_analyzer analyze --output <dir>")
        print("  python -m a_stock_news_analyzer crawl <url>")
        print("  python -m a_stock_news_analyzer crawl <url> --output <dir>")
        return
    
    cmd = sys.argv[1]
    
    if cmd == "analyze":
        limit = 100
        model = "minimax"
        output_dir = DEFAULT_OUTPUT_DIR
        
        if "--limit" in sys.argv:
            idx = sys.argv.index("--limit")
            if idx + 1 < len(sys.argv):
                limit = int(sys.argv[idx + 1])
        
        if "--model" in sys.argv:
            idx = sys.argv.index("--model")
            if idx + 1 < len(sys.argv):
                model = sys.argv[idx + 1]

        if "--output" in sys.argv:
            idx = sys.argv.index("--output")
            if idx + 1 < len(sys.argv):
                output_dir = sys.argv[idx + 1]
        
        analyzer = NewsAnalyzer(model_name=model, output_dir=output_dir)
        analyzer.analyze(limit=limit)
    
    elif cmd == "crawl":
        if len(sys.argv) < 3:
            print("请提供URL")
            return
        
        output_dir = DEFAULT_OUTPUT_DIR
        if "--output" in sys.argv:
            idx = sys.argv.index("--output")
            if idx + 1 < len(sys.argv):
                output_dir = sys.argv[idx + 1]
                
        # 移除已处理的参数，以便获取 URL
        args = [a for i, a in enumerate(sys.argv) if a != "--output" and (i == 0 or sys.argv[i-1] != "--output")]
        if len(args) < 3:
             print("请提供URL")
             return
             
        url = args[2]
        crawler = FinancialNewsCrawler(output_dir=output_dir)
        crawler.crawl(url)
    
    else:
        print(f"未知命令: {cmd}")


if __name__ == "__main__":
    main()
