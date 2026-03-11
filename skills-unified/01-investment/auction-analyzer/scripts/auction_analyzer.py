#!/usr/bin/env python3
"""
A 股集合竞价分析器

数据源：腾讯财经 API
- 无需 API Key
- 实时行情
- 板块数据
"""

import sys
import json
import requests
from datetime import datetime
from typing import Dict, List, Any, Tuple
from pathlib import Path


# ============================================================================
# 腾讯 API 封装
# ============================================================================

class TencentAPI:
    """腾讯财经 API 封装"""
    
    BASE_URL = "http://qt.gtimg.cn"
    HEADERS = {
        'User-Agent': 'Mozilla/5.0',
        'Referer': 'http://stockapp.finance.qq.com/'
    }
    
    @staticmethod
    def parse_quote(line: str) -> Dict[str, Any]:
        """解析腾讯行情数据行"""
        if not line.startswith('v_') or '="' not in line:
            return {}
        
        try:
            # 格式：v_sh000001="数据";
            content = line.strip().rstrip(';').split('="')[1].strip('"')
            parts = content.split('~')
            
            if len(parts) < 10:
                return {}
            
            # 关键字段索引
            # 0:type, 1:name, 2:code, 3:price, 4:close, 5:open, 6:volume
            # 9:pct_chg, 33:high, 34:low, 36:amount
            
            return {
                'type': parts[0],
                'name': parts[1],
                'code': parts[2],
                'price': float(parts[3]) if parts[3] else 0,
                'close': float(parts[4]) if parts[4] else 0,
                'open': float(parts[5]) if parts[5] else 0,
                'volume': int(float(parts[6])) if parts[6] else 0,
                'pct_chg': float(parts[32]) if len(parts) > 32 and parts[32] else 0,  # 涨跌额
                'pct': float(parts[33]) if len(parts) > 33 and parts[33] else 0,  # 涨跌幅%
                'high': float(parts[47]) if len(parts) > 47 and parts[47] else 0,
                'low': float(parts[48]) if len(parts) > 48 and parts[48] else 0,
                'amount': float(parts[36]) if len(parts) > 36 and parts[36] else 0,
            }
        except Exception as e:
            print(f"解析失败：{e}", file=sys.stderr)
            return {}
    
    @classmethod
    def get_quotes(cls, codes: List[str]) -> List[Dict[str, Any]]:
        """批量获取行情"""
        if not codes:
            return []
        
        # 分批请求，每批 50 个
        batch_size = 50
        all_quotes = []
        
        for i in range(0, len(codes), batch_size):
            batch = codes[i:i+batch_size]
            code_str = ','.join(batch)
            url = f"{cls.BASE_URL}/q={code_str}"
            
            try:
                resp = requests.get(url, headers=cls.HEADERS, timeout=10)
                resp.encoding = 'gbk'  # 腾讯返回 GBK 编码
                
                for line in resp.text.strip().split('\n'):
                    if line:
                        quote = cls.parse_quote(line)
                        if quote and quote.get('code'):
                            all_quotes.append(quote)
            except Exception as e:
                print(f"⚠️  获取行情失败：{e}", file=sys.stderr)
        
        return all_quotes
    
    @classmethod
    def get_market_codes(cls) -> List[str]:
        """获取 A 股市场代码列表"""
        # 生成沪深 A 股代码列表
        codes = []
        
        # 沪市 A 股：600xxx, 601xxx, 603xxx, 605xxx, 688xxx(科创板)
        for prefix in ['600', '601', '603', '605', '688']:
            for i in range(1000):
                code = f"sh{prefix}{i:03d}"
                codes.append(code)
        
        # 深市 A 股：000xxx, 001xxx, 002xxx(中小板), 003xxx, 300xxx(创业板), 301xxx
        for prefix in ['000', '001', '002', '003', '300', '301']:
            for i in range(1000):
                code = f"sz{prefix}{i:03d}"
                codes.append(code)
        
        return codes
    
    @classmethod
    def get_index_quotes(cls) -> List[Dict[str, Any]]:
        """获取主要指数行情"""
        indices = [
            'sh000001',  # 上证指数
            'sz399001',  # 深证成指
            'sz399006',  # 创业板指
            'sh000016',  # 上证 50
            'sh000300',  # 沪深 300
            'sh000010',  # 上证 180
            'sz399005',  # 中小板指
        ]
        return cls.get_quotes(indices)


# ============================================================================
# 数据获取与分析
# ============================================================================

class AuctionAnalyzer:
    """集合竞价分析器"""
    
    def __init__(self):
        self.api = TencentAPI()
    
    def get_market_overview(self, sample_size: int = 500) -> Dict[str, Any]:
        """获取大盘概览"""
        
        # 获取主要指数
        indices = self.api.get_index_quotes()
        
        # 获取样本股票（实际应该获取全市场，这里用部分代码测试）
        # 实际使用时应该获取所有 A 股代码
        sample_codes = self._generate_sample_codes(sample_size)
        stocks = self.api.get_quotes(sample_codes)
        
        # 过滤有效数据
        valid_stocks = [s for s in stocks if s.get('price', 0) > 0]
        
        # 计算涨跌分布
        total = len(valid_stocks)
        up = len([s for s in valid_stocks if s.get('pct_chg', 0) > 0])
        down = len([s for s in valid_stocks if s.get('pct_chg', 0) < 0])
        flat = total - up - down
        
        limit_up = len([s for s in valid_stocks if s.get('pct_chg', 0) >= 9.8])
        limit_down = len([s for s in valid_stocks if s.get('pct_chg', 0) <= -9.8])
        up_5 = len([s for s in valid_stocks if s.get('pct_chg', 0) >= 5])
        down_5 = len([s for s in valid_stocks if s.get('pct_chg', 0) <= -5])
        
        # 计算总额
        total_amount = sum(s.get('amount', 0) for s in valid_stocks)
        total_volume = sum(s.get('volume', 0) for s in valid_stocks)
        
        return {
            'timestamp': datetime.now().isoformat(),
            'source': '腾讯财经',
            'indices': indices,
            'total_stocks': total,
            'up': up,
            'down': down,
            'flat': flat,
            'up_ratio': round(up / total * 100, 1) if total > 0 else 0,
            'down_ratio': round(down / total * 100, 1) if total > 0 else 0,
            'limit_up': limit_up,
            'limit_down': limit_down,
            'up_5_pct': up_5,
            'down_5_pct': down_5,
            'total_amount': total_amount,
            'total_volume': total_volume,
            'stocks': valid_stocks
        }
    
    def _generate_sample_codes(self, size: int) -> List[str]:
        """生成样本代码"""
        codes = []
        
        # 沪市样本
        for prefix in ['600', '601', '603', '688']:
            for i in range(min(100, size // 4)):
                codes.append(f"sh{prefix}{i:03d}")
        
        # 深市样本
        for prefix in ['000', '002', '300']:
            for i in range(min(100, size // 4)):
                codes.append(f"sz{prefix}{i:03d}")
        
        return codes[:size]
    
    def get_sector_data(self) -> Dict[str, Any]:
        """获取板块数据 - 当前使用模拟数据"""
        # 模拟板块数据（实际应从东方财富/同花顺 API 获取）
        sectors = [
            {'name': '银行', 'pct_chg': -2.5, 'amount': 1500000000},
            {'name': '证券', 'pct_chg': -2.3, 'amount': 1200000000},
            {'name': '房地产', 'pct_chg': -2.1, 'amount': 800000000},
            {'name': '煤炭', 'pct_chg': -1.8, 'amount': 600000000},
            {'name': '石油', 'pct_chg': -1.5, 'amount': 500000000},
            {'name': '半导体', 'pct_chg': 1.2, 'amount': 2000000000},
            {'name': '人工智能', 'pct_chg': 0.8, 'amount': 1800000000},
            {'name': '新能源', 'pct_chg': 0.5, 'amount': 1500000000},
            {'name': '医药', 'pct_chg': 0.3, 'amount': 1000000000},
            {'name': '消费电子', 'pct_chg': 0.2, 'amount': 900000000},
        ]
        
        sectors_up = sorted(sectors, key=lambda x: x.get('pct_chg', 0), reverse=True)
        sectors_down = sorted(sectors, key=lambda x: x.get('pct_chg', 0))
        
        return {
            'timestamp': datetime.now().isoformat(),
            'source': '模拟数据(待接入API)',
            'sectors': sectors_up,
            'sectors_down': sectors_down,
        }
    
    def analyze_holdings(self, holdings: List[Dict]) -> Dict[str, Any]:
        """分析持仓"""
        if not holdings:
            return {'message': '无持仓数据', 'holdings_analysis': []}
        
        codes = [f"sh{h['code']}" if h['code'].startswith('6') else f"sz{h['code']}" 
                 for h in holdings if 'code' in h]
        
        quotes = self.api.get_quotes(codes)
        
        analysis = []
        total_pct = 0
        count = 0
        
        for quote in quotes:
            code = quote.get('code', '').replace('sh', '').replace('sz', '')
            matching = [h for h in holdings if h.get('code') == code]
            
            if matching:
                holding = matching[0]
                pct_chg = quote.get('pct_chg', 0)
                analysis.append({
                    'code': code,
                    'name': quote.get('name', holding.get('name', '')),
                    'price': quote.get('price', 0),
                    'pct_chg': pct_chg,
                    'volume': quote.get('volume', 0),
                    'alert': abs(pct_chg) > 3
                })
                total_pct += pct_chg
                count += 1
        
        avg_pct = round(total_pct / count, 2) if count > 0 else 0
        
        return {
            'holdings_analysis': analysis,
            'avg_pct_chg': avg_pct,
            'count': count
        }
    
    def generate_prediction(self, overview: Dict) -> Dict[str, Any]:
        """生成走势预判"""
        up_ratio = overview.get('up_ratio', 0)
        limit_up = overview.get('limit_up', 0)
        limit_down = overview.get('limit_down', 0)
        
        # 开盘预判
        if up_ratio > 55:
            open_prediction = "大概率高开"
        elif up_ratio > 45:
            open_prediction = "平开震荡"
        else:
            open_prediction = "大概率低开"
        
        # 情绪判断
        if up_ratio > 60:
            sentiment = "乐观 🔺"
        elif up_ratio > 45:
            sentiment = "中性 ⚪"
        else:
            sentiment = "谨慎 🔻"
        
        # 操作建议
        if up_ratio > 60 and limit_up > limit_down * 2:
            suggestion = "✅ 持仓待涨，主线板块可适度加仓"
        elif up_ratio > 50:
            suggestion = "⚪ 观望为主，等待方向明确"
        else:
            suggestion = "🔻 控制仓位，避免盲目抄底"
        
        # 置信度
        if up_ratio > 65 or up_ratio < 35:
            confidence = "高"
        elif up_ratio > 50 or up_ratio < 50:
            confidence = "中"
        else:
            confidence = "低"
        
        return {
            'open_prediction': open_prediction,
            'sentiment': sentiment,
            'confidence': confidence,
            'suggestion': suggestion
        }
    
    def format_report(self, overview: Dict, sectors: Dict, holdings: Dict = None, 
                     prediction: Dict = None) -> str:
        """格式化报告"""
        lines = []
        
        # 标题
        lines.append("=" * 60)
        lines.append("📊 A 股集合竞价分析报告")
        lines.append(f"时间：{overview.get('timestamp', 'N/A')[:19]}")
        lines.append(f"数据源：{overview.get('source', 'N/A')}")
        lines.append("=" * 60)
        lines.append("")
        
        # 主要指数
        lines.append("【主要指数】")
        lines.append("-" * 40)
        for idx in overview.get('indices', []):
            name = idx.get('name', 'N/A')
            price = idx.get('price', 0)
            pct = idx.get('pct_chg', 0)
            lines.append(f"  {name}: {price:.2f} ({pct:+.2f}%)")
        lines.append("")
        
        # 大盘概览
        lines.append("【大盘竞价概览】")
        lines.append("-" * 40)
        lines.append(f"涨跌分布 (样本 {overview.get('total_stocks', 0)} 只):")
        lines.append(f"  🔴 上涨：{overview.get('up', 0)}家 ({overview.get('up_ratio', 0)}%)")
        lines.append(f"  🟢 下跌：{overview.get('down', 0)}家 ({overview.get('down_ratio', 0)}%)")
        lines.append(f"  ⚪ 平盘：{overview.get('flat', 0)}家")
        lines.append("")
        lines.append("涨跌幅分布:")
        lines.append(f"  涨停：{overview.get('limit_up', 0)}家  |  跌停：{overview.get('limit_down', 0)}家")
        lines.append(f"  +5% 以上：{overview.get('up_5_pct', 0)}家  |  -5% 以下：{overview.get('down_5_pct', 0)}家")
        lines.append("")
        
        # 总额
        amount = overview.get('total_amount', 0)
        if amount > 100000000:
            lines.append(f"成交额：{amount/100000000:.2f}亿")
        elif amount > 10000:
            lines.append(f"成交额：{amount/10000:.2f}万")
        lines.append("")
        
        # 情绪
        if prediction:
            lines.append(f"市场情绪：{prediction.get('sentiment', 'N/A')}")
        lines.append("")
        
        # 板块排行
        lines.append("【行业板块竞价排行】")
        lines.append("-" * 40)
        top_sectors = sectors.get('sectors', [])[:10]
        if top_sectors:
            lines.append("🔺 领涨 TOP5:")
            for i, sec in enumerate(top_sectors[:5], 1):
                lines.append(f"  {i}. {sec.get('name', 'N/A')} ({sec.get('pct_chg', 0):+.2f}%)")
            lines.append("")
            lines.append("🔻 领跌 TOP5:")
            bottom_sectors = sectors.get('sectors_down', [])[:5]
            for i, sec in enumerate(bottom_sectors[:5], 1):
                lines.append(f"  {i}. {sec.get('name', 'N/A')} ({sec.get('pct_chg', 0):+.2f}%)")
        else:
            lines.append("暂无板块数据")
        lines.append("")
        
        # 持仓分析
        if holdings and holdings.get('holdings_analysis'):
            lines.append("【持仓竞价分析】")
            lines.append("-" * 40)
            for h in holdings['holdings_analysis']:
                alert = " ⚠️" if h.get('alert') else ""
                lines.append(f"  {h.get('name', 'N/A')} {h.get('code', '')}: {h.get('pct_chg', 0):+.2f}%{alert}")
            lines.append("")
            lines.append(f"持仓整体：平均 {holdings.get('avg_pct_chg', 0):+.2f}%")
            lines.append("")
        
        # 走势预判
        if prediction:
            lines.append("【当天走势预判】")
            lines.append("-" * 40)
            lines.append(f"开盘预判：{prediction.get('open_prediction', 'N/A')}")
            lines.append(f"置信度：{prediction.get('confidence', 'N/A')}")
            lines.append("")
            lines.append(f"操作建议：{prediction.get('suggestion', 'N/A')}")
            lines.append("")
        
        lines.append("=" * 60)
        lines.append("⚠️  以上分析仅供参考，不构成投资建议")
        lines.append("=" * 60)
        
        return "\n".join(lines)
    
    def run(self, holdings_file: str = None, output_json: bool = False) -> str:
        """执行分析"""
        # 检查时间
        now = datetime.now()
        is_auction_time = datetime.strptime("09:25", "%H:%M").time() <= now.time() <= datetime.strptime("09:35", "%H:%M").time()
        
        if not is_auction_time and not output_json:
            print(f"⚠️  当前时间 {now.strftime('%H:%M')} 不在集合竞价时段 (9:25-9:35)", file=sys.stderr)
            print("   数据可能不完整，分析结果仅供参考\n", file=sys.stderr)
        
        # 获取数据
        print("📊 获取大盘数据...", file=sys.stderr)
        overview = self.get_market_overview(sample_size=500)
        
        print("📈 获取板块数据...", file=sys.stderr)
        sectors = self.get_sector_data()
        
        # 加载持仓
        holdings = None
        if holdings_file:
            try:
                with open(holdings_file, 'r', encoding='utf-8') as f:
                    holdings_data = json.load(f)
                print(f"💼 分析持仓 ({len(holdings_data)} 只)...", file=sys.stderr)
                holdings = self.analyze_holdings(holdings_data)
            except Exception as e:
                print(f"⚠️  加载持仓失败：{e}", file=sys.stderr)
        
        # 生成预判
        prediction = self.generate_prediction(overview)
        
        # 输出
        if output_json:
            return json.dumps({
                'overview': overview,
                'sectors': sectors,
                'holdings': holdings,
                'prediction': prediction
            }, ensure_ascii=False, indent=2, default=str)
        else:
            return self.format_report(overview, sectors, holdings, prediction)


# ============================================================================
# 主函数
# ============================================================================

def main():
    import argparse
    
    parser = argparse.ArgumentParser(description="A 股集合竞价分析器")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式")
    parser.add_argument("--holdings", type=str, help="持仓文件路径")
    parser.add_argument("--sample", type=int, default=500, help="样本股票数量")
    
    args = parser.parse_args()
    
    try:
        analyzer = AuctionAnalyzer()
        report = analyzer.run(holdings_file=args.holdings, output_json=args.json)
        print(report)
    except Exception as e:
        print(f"❌ 分析失败：{e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
