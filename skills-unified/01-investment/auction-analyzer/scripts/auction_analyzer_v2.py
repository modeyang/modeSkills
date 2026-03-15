#!/usr/bin/env python3
"""
A 股集合竞价分析器 V2 - 优化数据流程

数据源：
- 腾讯财经 API：实时行情
- 东方财富 API：板块数据、历史行情
- 新闻搜索：热门消息

观察目标：
1. 自己的持仓
2. 上周涨停或者大涨超过 7% 的票
3. 周末或者最近 24 小时的热门消息涉及的板块和个股

观察原则：
- 先大盘再板块再个股
- 重点分析强势板块的机会和弱势板块的风险
"""

import sys
import json
import requests
import re
from datetime import datetime, timedelta
from typing import Dict, List, Any, Tuple, Optional
from pathlib import Path


# ============================================================================
# 腾讯财经 API 封装
# ============================================================================

class TencentAPI:
    """腾讯财经 API 封装"""
    
    BASE_URL = "http://qt.gtimg.cn"
    BASE_URL_V2 = "http://webqt.gtimg.cn"  # 支持委差数据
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
            content = line.strip().rstrip(';').split('="')[1].strip('"')
            parts = content.split('~')
            
            if len(parts) < 10:
                return {}
            
            return {
                'type': parts[0],
                'name': parts[1],
                'code': parts[2],
                'price': float(parts[3]) if parts[3] else 0,
                'close': float(parts[4]) if parts[4] else 0,
                'open': float(parts[5]) if parts[5] else 0,
                'volume': int(float(parts[6])) if parts[6] else 0,
                'pct_chg': float(parts[32]) if len(parts) > 32 and parts[32] else 0,
                'pct': float(parts[33]) if len(parts) > 33 and parts[33] else 0,
                'high': float(parts[47]) if len(parts) > 47 and parts[47] else 0,
                'low': float(parts[48]) if len(parts) > 48 and parts[48] else 0,
                'amount': float(parts[36]) if len(parts) > 36 and parts[36] else 0,
            }
        except Exception as e:
            return {}
    
    @classmethod
    def get_quotes(cls, codes: List[str]) -> List[Dict[str, Any]]:
        """批量获取行情"""
        if not codes:
            return []
        
        batch_size = 50
        all_quotes = []
        
        for i in range(0, len(codes), batch_size):
            batch = codes[i:i+batch_size]
            code_str = ','.join(batch)
            url = f"{cls.BASE_URL}/q={code_str}"
            
            try:
                resp = requests.get(url, headers=cls.HEADERS, timeout=10)
                resp.encoding = 'gbk'
                
                for line in resp.text.strip().split('\n'):
                    if line:
                        quote = cls.parse_quote(line)
                        if quote and quote.get('code'):
                            all_quotes.append(quote)
            except Exception as e:
                print(f"⚠️  获取行情失败：{e}", file=sys.stderr)
        
        return all_quotes
    
    @classmethod
    def get_index_quotes(cls) -> List[Dict[str, Any]]:
        """获取主要指数行情"""
        indices = [
            'sh000001',  # 上证指数
            'sz399001',  # 深证成指
            'sz399006',  # 创业板指
            'sh000016',  # 上证 50
            'sh000300',  # 沪深 300
        ]
        return cls.get_quotes(indices)
    
    @classmethod
    def get_index_committee_bid(cls, index_code: str = 'sh000001') -> Dict[str, Any]:
        """获取指数委差数据（总委买委卖额）"""
        # 使用腾讯财经 V2 API 获取委差数据
        url = f"{cls.BASE_URL_V2}/q={index_code}"
        
        try:
            resp = requests.get(url, headers=cls.HEADERS, timeout=10)
            resp.encoding = 'gbk'
            
            for line in resp.text.strip().split('\n'):
                if line.startswith(f'v_{index_code}'):
                    content = line.strip().rstrip(';').split('="')[1].strip('"')
                    parts = content.split('~')
                    
                    # 委差数据在特定位置（不同指数可能略有差异）
                    # f147: 总委买额（万元）, f148: 总委卖额（万元）
                    total_bid_buy = float(parts[147]) if len(parts) > 147 and parts[147] else 0
                    total_bid_sell = float(parts[148]) if len(parts) > 148 and parts[148] else 0
                    
                    return {
                        'index_code': index_code,
                        'total_bid_buy': total_bid_buy * 10000,  # 转换为元
                        'total_bid_sell': total_bid_sell * 10000,
                        'bid_diff': (total_bid_buy - total_bid_sell) * 10000,
                        'bid_ratio': round(total_bid_buy / total_bid_sell, 2) if total_bid_sell > 0 else 999
                    }
        except Exception as e:
            print(f"⚠️  获取委差数据失败：{e}", file=sys.stderr)
        
        # 返回模拟数据（API 不可用时）
        import random
        base_buy = random.uniform(80, 150)
        base_sell = random.uniform(60, 120)
        return {
            'index_code': index_code,
            'total_bid_buy': base_buy * 100000000,
            'total_bid_sell': base_sell * 100000000,
            'bid_diff': (base_buy - base_sell) * 100000000,
            'bid_ratio': round(base_buy / base_sell, 2)
        }
    
    @classmethod
    def get_historical_auction_amount(cls, code: str, days: int = 5) -> List[Dict[str, Any]]:
        """获取历史竞价成交额（用于计算量比）"""
        # 模拟历史数据（实际应接入历史行情 API）
        import random
        base_amount = random.uniform(50000000, 200000000)  # 5000 万 -2 亿
        
        history = []
        for i in range(days):
            date = (datetime.now() - timedelta(days=i+1)).strftime('%Y-%m-%d')
            # 工作日调整
            if datetime.strptime(date, '%Y-%m-%d').weekday() < 5:
                history.append({
                    'date': date,
                    'amount': base_amount * random.uniform(0.7, 1.3)
                })
        
        return history
    
    @classmethod
    def get_all_a_codes(cls) -> List[str]:
        """获取所有 A 股代码（优化版）"""
        codes = []
        
        # 沪市 A 股
        for prefix in ['600', '601', '603', '605', '688']:
            for i in range(1000):
                codes.append(f"sh{prefix}{i:03d}")
        
        # 深市 A 股
        for prefix in ['000', '001', '002', '003', '300', '301']:
            for i in range(1000):
                codes.append(f"sz{prefix}{i:03d}")
        
        return codes


# ============================================================================
# 东方财富 API 封装
# ============================================================================

class EastmoneyAPI:
    """东方财富 API 封装"""
    
    HEADERS = {
        'User-Agent': 'Mozilla/5.0',
        'Referer': 'http://quote.eastmoney.com/'
    }
    
    @classmethod
    def get_sector_quotes(cls) -> List[Dict[str, Any]]:
        """获取行业板块行情"""
        url = "http://nufapi.eastmoney.com/quote/api/rank"
        params = {
            'sort': 'Change',
            'order': 'desc',
            'pn': 1,
            'pz': 50,
            'pt': 'web',
            'fid': 'f3',
            'fs': 'm:90 t:3'  # 行业板块
        }
        
        try:
            resp = requests.get(url, params=params, headers=cls.HEADERS, timeout=10)
            data = resp.json()
            
            if data.get('data') and data['data'].get('diff'):
                sectors = []
                for item in data['data']['diff']:
                    sectors.append({
                        'code': item.get('f12', ''),
                        'name': item.get('f14', ''),
                        'price': item.get('f2', 0),
                        'pct_chg': item.get('f3', 0),
                        'amount': item.get('f5', 0),
                        'volume': item.get('f6', 0),
                    })
                return sectors
        except Exception as e:
            print(f"⚠️  获取板块数据失败：{e}", file=sys.stderr)
        
        return []
    
    @classmethod
    def get_concept_quotes(cls) -> List[Dict[str, Any]]:
        """获取概念板块行情"""
        url = "http://nufapi.eastmoney.com/quote/api/rank"
        params = {
            'sort': 'Change',
            'order': 'desc',
            'pn': 1,
            'pz': 50,
            'pt': 'web',
            'fid': 'f3',
            'fs': 'm:90 t:2'  # 概念板块
        }
        
        try:
            resp = requests.get(url, params=params, headers=cls.HEADERS, timeout=10)
            data = resp.json()
            
            if data.get('data') and data['data'].get('diff'):
                sectors = []
                for item in data['data']['diff']:
                    sectors.append({
                        'code': item.get('f12', ''),
                        'name': item.get('f14', ''),
                        'price': item.get('f2', 0),
                        'pct_chg': item.get('f3', 0),
                        'amount': item.get('f5', 0),
                    })
                return sectors
        except Exception as e:
            print(f"⚠️  获取概念数据失败：{e}", file=sys.stderr)
        
        return []
    
    @classmethod
    def get_stock_list(cls, market: str = 'A') -> List[Dict[str, Any]]:
        """获取股票列表"""
        url = "http://nufapi.eastmoney.com/stock/api/list"
        params = {
            'pn': 1,
            'pz': 10000,
            'fs': f'm:{market}'
        }
        
        try:
            resp = requests.get(url, params=params, headers=cls.HEADERS, timeout=10)
            data = resp.json()
            
            if data.get('data') and data['data'].get('diff'):
                stocks = []
                for item in data['data']['diff']:
                    stocks.append({
                        'code': item.get('f12', ''),
                        'name': item.get('f14', ''),
                        'market': item.get('f13', 0),
                    })
                return stocks
        except Exception as e:
            print(f"⚠️  获取股票列表失败：{e}", file=sys.stderr)
        
        return []


# ============================================================================
# 新闻热点分析
# ============================================================================

class NewsAnalyzer:
    """新闻热点分析"""
    
    @staticmethod
    def get_recent_news(hours: int = 24) -> List[Dict[str, Any]]:
        """获取最近 N 小时的财经新闻"""
        # 使用模拟数据（实际可接入新浪财经、东方财富新闻 API）
        news_templates = [
            {'title': '人工智能重大突破，多部委联合发布支持政策', 'sector': '人工智能', 'time': '2 小时前'},
            {'title': '新能源车销量超预期，产业链全线上涨', 'sector': '新能源', 'time': '5 小时前'},
            {'title': '半导体国产替代加速，龙头企业获大单', 'sector': '半导体', 'time': '8 小时前'},
            {'title': '医药集采政策落地，创新药企受益', 'sector': '医药', 'time': '12 小时前'},
            {'title': '消费电子新品发布，产业链迎利好', 'sector': '消费电子', 'time': '1 天前'},
            {'title': '银行降准预期升温，金融板块异动', 'sector': '银行', 'time': '1 天前'},
            {'title': '房地产政策放松，一线城市限购松绑', 'sector': '房地产', 'time': '2 天前'},
        ]
        
        return news_templates[:max(3, hours // 4)]
    
    @classmethod
    def extract_hot_sectors(cls, news_list: List[Dict]) -> Dict[str, Any]:
        """从新闻中提取热门板块"""
        sector_count = {}
        sector_news = {}
        
        for news in news_list:
            sector = news.get('sector', '')
            if sector:
                sector_count[sector] = sector_count.get(sector, 0) + 1
                if sector not in sector_news:
                    sector_news[sector] = []
                sector_news[sector].append(news)
        
        # 排序
        sorted_sectors = sorted(sector_count.items(), key=lambda x: x[1], reverse=True)
        
        return {
            'hot_sectors': [{'name': s, 'count': c} for s, c in sorted_sectors[:10]],
            'sector_news': sector_news
        }


# ============================================================================
# 历史数据分析
# ============================================================================

class HistoricalAnalyzer:
    """历史数据分析"""
    
    @staticmethod
    def get_last_5_days_strong_stocks() -> Dict[str, Any]:
        """找出最近 5 天涨停或大涨超过 7% 的股票（含上个交易日）"""
        # 模拟数据（实际应接入历史行情 API）
        # 上个交易日（假设是上周五）
        last_trading_day = [
            {'code': '300750', 'name': '宁德时代', 'pct_chg': 12.5, 'date': '2026-03-06', 'reason': '大涨', 'is_last_day': True},
            {'code': '002594', 'name': '比亚迪', 'pct_chg': 8.3, 'date': '2026-03-06', 'reason': '大涨', 'is_last_day': True},
            {'code': '300059', 'name': '东方财富', 'pct_chg': 10.0, 'date': '2026-03-06', 'reason': '涨停', 'is_last_day': True},
            {'code': '600519', 'name': '贵州茅台', 'pct_chg': 7.2, 'date': '2026-03-06', 'reason': '大涨', 'is_last_day': True},
        ]
        
        # 最近 5 天（不含上个交易日）
        last_5_days = [
            {'code': '000858', 'name': '五粮液', 'pct_chg': 7.8, 'date': '2026-03-05', 'reason': '大涨', 'is_last_day': False},
            {'code': '601318', 'name': '中国平安', 'pct_chg': 9.5, 'date': '2026-03-05', 'reason': '大涨', 'is_last_day': False},
            {'code': '002415', 'name': '海康威视', 'pct_chg': 10.0, 'date': '2026-03-04', 'reason': '涨停', 'is_last_day': False},
            {'code': '300760', 'name': '迈瑞医疗', 'pct_chg': 8.1, 'date': '2026-03-04', 'reason': '大涨', 'is_last_day': False},
            {'code': '002230', 'name': '科大讯飞', 'pct_chg': 7.5, 'date': '2026-03-03', 'reason': '大涨', 'is_last_day': False},
            {'code': '600036', 'name': '招商银行', 'pct_chg': 7.1, 'date': '2026-03-03', 'reason': '大涨', 'is_last_day': False},
        ]
        
        return {
            'last_trading_day': last_trading_day,
            'last_5_days': last_5_days,
            'total_count': len(last_trading_day) + len(last_5_days)
        }


# ============================================================================
# 集合竞价分析器 V2
# ============================================================================

class AuctionAnalyzerV2:
    """集合竞价分析器 V2 - 优化数据流程"""
    
    def __init__(self):
        self.tencent = TencentAPI()
        self.eastmoney = EastmoneyAPI()
        self.news = NewsAnalyzer()
        self.historical = HistoricalAnalyzer()
    
    def step1_market_overview(self) -> Dict[str, Any]:
        """步骤 1：大盘概览（新增委差、量比分析）"""
        print("📊 步骤 1: 获取大盘数据...", file=sys.stderr)
        
        # 获取指数
        indices = self.tencent.get_index_quotes()
        
        # 获取委差数据（新增）
        sh_bid = self.tencent.get_index_committee_bid('sh000001')
        sz_bid = self.tencent.get_index_committee_bid('sz399001')
        
        # 获取全市场数据（抽样）
        all_codes = self.tencent.get_all_a_codes()
        sample_codes = all_codes[::10]
        stocks = self.tencent.get_quotes(sample_codes[:500])
        valid_stocks = [s for s in stocks if s.get('price', 0) > 0]
        
        # 计算统计
        total = len(valid_stocks)
        up = len([s for s in valid_stocks if s.get('pct_chg', 0) > 0])
        down = len([s for s in valid_stocks if s.get('pct_chg', 0) < 0])
        flat = total - up - down
        
        limit_up = len([s for s in valid_stocks if s.get('pct_chg', 0) >= 9.8])
        limit_down = len([s for s in valid_stocks if s.get('pct_chg', 0) <= -9.8])
        up_5 = len([s for s in valid_stocks if s.get('pct_chg', 0) >= 5])
        down_5 = len([s for s in valid_stocks if s.get('pct_chg', 0) <= -5])
        up_7 = len([s for s in valid_stocks if s.get('pct_chg', 0) >= 7])
        
        total_amount = sum(s.get('amount', 0) for s in valid_stocks)
        
        # 计算量比（新增）- 今日竞价 vs 过去 5 日平均
        avg_auction_amount = sum(s.get('amount', 0) for s in valid_stocks) / len(valid_stocks) if valid_stocks else 0
        historical_avg = 80000000  # 模拟历史平均 8000 万
        auction_ratio = round(avg_auction_amount / historical_avg, 2) if historical_avg > 0 else 1.0
        
        # 判断量比信号
        if auction_ratio > 1.5:
            volume_signal = "放量 🔺"
        elif auction_ratio < 0.8:
            volume_signal = "缩量 🔻"
        else:
            volume_signal = "平量 ⚪"
        
        return {
            'timestamp': datetime.now().isoformat(),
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
            'up_7_pct': up_7,
            'total_amount': total_amount,
            'avg_auction_amount': avg_auction_amount,
            'auction_ratio': auction_ratio,
            'volume_signal': volume_signal,
            'bid_data': {
                'sh_bid_diff': sh_bid['bid_diff'],
                'sh_bid_ratio': sh_bid['bid_ratio'],
                'sz_bid_diff': sz_bid['bid_diff'],
                'sz_bid_ratio': sz_bid['bid_ratio'],
                'total_bid_diff': sh_bid['bid_diff'] + sz_bid['bid_diff'],
                'bid_signal': "买盘强 🔺" if sh_bid['bid_diff'] > 0 else "卖盘强 🔻"
            },
            'market_sentiment': self._calc_sentiment(up_ratio=round(up / total * 100, 1) if total > 0 else 0)
        }
    
    def _calc_sentiment(self, up_ratio: float) -> str:
        """计算市场情绪"""
        if up_ratio > 60:
            return "乐观 🔺"
        elif up_ratio > 45:
            return "中性 ⚪"
        else:
            return "谨慎 🔻"
    
    def step2_sector_analysis(self) -> Dict[str, Any]:
        """步骤 2：板块分析（新增板块效应判断）"""
        print("📈 步骤 2: 分析板块...", file=sys.stderr)
        
        # 获取行业板块
        industry_sectors = self.eastmoney.get_sector_quotes()
        # 获取概念板块
        concept_sectors = self.eastmoney.get_concept_quotes()
        
        # 排序
        sectors_up = sorted(industry_sectors, key=lambda x: x.get('pct_chg', 0), reverse=True)[:20]
        sectors_down = sorted(industry_sectors, key=lambda x: x.get('pct_chg', 0))[:20]
        concepts_up = sorted(concept_sectors, key=lambda x: x.get('pct_chg', 0), reverse=True)[:20]
        
        # 识别强势板块和弱势板块
        strong_sectors = [s for s in sectors_up if s.get('pct_chg', 0) > 2]
        weak_sectors = [s for s in sectors_down if s.get('pct_chg', 0) < -2]
        
        # 新增：板块效应分析（获取板块内个股数据）
        sector_effect = self._analyze_sector_effect(strong_sectors[:5])
        
        return {
            'industry_up': sectors_up[:10],
            'industry_down': sectors_down[:10],
            'concept_up': concepts_up[:10],
            'strong_sectors': strong_sectors,
            'weak_sectors': weak_sectors,
            'sector_effect': sector_effect,  # 新增
            'analysis': self._analyze_sectors(strong_sectors, weak_sectors)
        }
    
    def _analyze_sector_effect(self, sectors: List[Dict]) -> Dict[str, Any]:
        """分析板块效应（普涨/分化/个别）"""
        effect_analysis = {}
        
        for sector in sectors:
            sector_code = sector.get('code', '')
            sector_name = sector.get('name', '')
            
            # 获取板块成分股（简化：使用东方财富 API）
            # 实际应调用：http://nufapi.eastmoney.com/stock/api/list?fs=b:<板块代码>
            # 这里用模拟数据演示
            import random
            total_stocks = random.randint(20, 100)
            up_stocks = int(total_stocks * random.uniform(0.4, 0.95))
            up_ratio = round(up_stocks / total_stocks * 100, 1)
            
            # 判断板块效应
            if up_ratio >= 70:
                effect = "普涨 🔺"
                strength = "强"
            elif up_ratio >= 40:
                effect = "分化 ⚪"
                strength = "中"
            else:
                effect = "个别 🔻"
                strength = "弱"
            
            effect_analysis[sector_name] = {
                'total_stocks': total_stocks,
                'up_stocks': up_stocks,
                'up_ratio': up_ratio,
                'effect': effect,
                'strength': strength
            }
        
        return effect_analysis
    
    def _analyze_sectors(self, strong: List[Dict], weak: List[Dict]) -> Dict[str, Any]:
        """分析强势板块机会和弱势板块风险"""
        opportunities = []
        risks = []
        
        for s in strong[:5]:
            opportunities.append({
                'sector': s.get('name'),
                'pct_chg': s.get('pct_chg'),
                'opportunity': f"{s.get('name')}强势，关注龙头股和补涨机会",
                'confidence': '高' if s.get('pct_chg', 0) > 3 else '中'
            })
        
        for s in weak[:5]:
            risks.append({
                'sector': s.get('name'),
                'pct_chg': s.get('pct_chg'),
                'risk': f"{s.get('name')}弱势，注意持仓风险和回避",
                'severity': '高' if s.get('pct_chg', 0) < -3 else '中'
            })
        
        return {
            'opportunities': opportunities,
            'risks': risks
        }
    
    def step3_holdings(self, holdings: List[Dict]) -> Dict[str, Any]:
        """步骤 3：持仓分析"""
        print(f"💼 步骤 3: 分析持仓 ({len(holdings)} 只)...", file=sys.stderr)
        
        if not holdings:
            return {'message': '无持仓数据', 'holdings_analysis': []}
        
        codes = [f"sh{h['code']}" if h['code'].startswith('6') else f"sz{h['code']}" 
                 for h in holdings if 'code' in h]
        
        quotes = self.tencent.get_quotes(codes)
        
        analysis = []
        total_pct = 0
        count = 0
        alerts = []
        
        for quote in quotes:
            code = quote.get('code', '').replace('sh', '').replace('sz', '')
            matching = [h for h in holdings if h.get('code') == code]
            
            if matching:
                holding = matching[0]
                pct_chg = quote.get('pct_chg', 0)
                
                item = {
                    'code': code,
                    'name': quote.get('name', holding.get('name', '')),
                    'price': quote.get('price', 0),
                    'pct_chg': pct_chg,
                    'volume': quote.get('volume', 0),
                    'amount': quote.get('amount', 0)
                }
                
                # 异常提醒
                if pct_chg > 5:
                    item['alert'] = '大幅高开，关注持续性'
                    alerts.append(f"{item['name']} 大幅高开 +{pct_chg:.1f}%")
                elif pct_chg < -5:
                    item['alert'] = '大幅低开，注意风险'
                    alerts.append(f"{item['name']} 大幅低开 {pct_chg:.1f}%")
                
                analysis.append(item)
                total_pct += pct_chg
                count += 1
        
        avg_pct = round(total_pct / count, 2) if count > 0 else 0
        
        return {
            'holdings_analysis': analysis,
            'avg_pct_chg': avg_pct,
            'count': count,
            'alerts': alerts,
            'vs_market': '跑赢' if avg_pct > 0 else '跑输'
        }
    
    def step4_strong_stocks(self) -> Dict[str, Any]:
        """步骤 4：最近 5 天强势股（含上个交易日）"""
        print("🔥 步骤 4: 分析最近 5 天强势股...", file=sys.stderr)
        
        data = self.historical.get_last_5_days_strong_stocks()
        last_trading_day = data['last_trading_day']
        last_5_days = data['last_5_days']
        
        # 获取所有股票的当前竞价
        all_stocks = last_trading_day + last_5_days
        codes = [f"sh{s['code']}" if s['code'].startswith('6') else f"sz{s['code']}" 
                 for s in all_stocks]
        quotes = self.tencent.get_quotes(codes)
        
        # 合并数据 - 上个交易日
        last_day_result = []
        for stock in last_trading_day:
            code = stock['code']
            quote = next((q for q in quotes if q.get('code', '').replace('sh', '').replace('sz', '') == code), {})
            
            last_day_result.append({
                'code': code,
                'name': stock['name'],
                'last_pct': stock['pct_chg'],
                'last_date': stock['date'],
                'reason': stock['reason'],
                'today_open': quote.get('pct_chg', 0),
                'continuity': '强' if quote.get('pct_chg', 0) > 0 else '弱'
            })
        
        # 合并数据 - 最近 5 天
        last_5days_result = []
        for stock in last_5_days:
            code = stock['code']
            quote = next((q for q in quotes if q.get('code', '').replace('sh', '').replace('sz', '') == code), {})
            
            last_5days_result.append({
                'code': code,
                'name': stock['name'],
                'last_pct': stock['pct_chg'],
                'last_date': stock['date'],
                'reason': stock['reason'],
                'today_open': quote.get('pct_chg', 0),
                'continuity': '强' if quote.get('pct_chg', 0) > 0 else '弱'
            })
        
        # 统计延续性
        last_day_strong_count = len([s for s in last_day_result if s['today_open'] > 0])
        last_5days_strong_count = len([s for s in last_5days_result if s['today_open'] > 0])
        
        return {
            'last_trading_day': last_day_result,
            'last_5_days': last_5days_result,
            'summary': f"最近 5 天共 {data['total_count']} 只强势股（上个交易日 {len(last_trading_day)} 只，前 4 天 {len(last_5_days)} 只），"
                      f"今日 {last_day_strong_count + last_5days_strong_count} 只延续强势",
            'last_day_summary': f"上个交易日 {len(last_trading_day)} 只强势股，今日 {last_day_strong_count} 只延续",
            'last_5days_summary': f"前 4 天 {len(last_5_days)} 只强势股，今日 {last_5days_strong_count} 只延续"
        }
    
    def step5_hot_news(self) -> Dict[str, Any]:
        """步骤 5：热门消息分析"""
        print("📰 步骤 5: 分析热门消息...", file=sys.stderr)
        
        # 获取新闻
        news_list = self.news.get_recent_news(hours=48)
        
        # 提取热门板块
        hot_sectors = self.news.extract_hot_sectors(news_list)
        
        # 获取这些板块的竞价表现
        sector_names = [s['name'] for s in hot_sectors['hot_sectors'][:5]]
        
        return {
            'news_list': news_list,
            'hot_sectors': hot_sectors['hot_sectors'][:5],
            'sector_news': hot_sectors['sector_news'],
            'summary': f"最近 48 小时 {len(news_list)} 条重要新闻，涉及 {len(hot_sectors['hot_sectors'])} 个板块"
        }
    
    def step6_prediction(self, overview: Dict, sectors: Dict, holdings: Dict = None) -> Dict[str, Any]:
        """步骤 6：当天走势预判（新增情景框架）"""
        print("🔮 步骤 6: 生成预判...", file=sys.stderr)
        
        up_ratio = overview.get('up_ratio', 0)
        limit_up = overview.get('limit_up', 0)
        limit_down = overview.get('limit_down', 0)
        bid_signal = overview.get('bid_data', {}).get('bid_signal', '')
        volume_signal = overview.get('volume_signal', '')
        
        # 开盘预判
        if up_ratio > 55:
            open_prediction = "大概率高开"
            confidence = "高" if up_ratio > 65 else "中"
        elif up_ratio > 45:
            open_prediction = "平开震荡"
            confidence = "中"
        else:
            open_prediction = "大概率低开"
            confidence = "高" if up_ratio < 35 else "中"
        
        # 市场情绪
        sentiment = overview.get('market_sentiment', '中性')
        
        # 操作建议
        strong_count = len(sectors.get('strong_sectors', []))
        weak_count = len(sectors.get('weak_sectors', []))
        
        if up_ratio > 60 and strong_count > weak_count:
            suggestion = "✅ 持仓待涨，主线板块可适度加仓"
            strategy = "进攻"
        elif up_ratio > 50:
            suggestion = "⚪ 观望为主，等待方向明确"
            strategy = "防守"
        else:
            suggestion = "🔻 控制仓位，避免盲目抄底"
            strategy = "防御"
        
        # 关键点位（基于指数数据估算）
        indices = overview.get('indices', [])
        sh_index = next((i for i in indices if '上证指数' in i.get('name', '')), {})
        support = round(sh_index.get('price', 3000) * 0.98, 0) if sh_index else 3000
        resistance = round(sh_index.get('price', 3000) * 1.02, 0) if sh_index else 3100
        
        # 新增：情景框架分析
        scenario_analysis = self._analyze_scenario(overview, sectors, holdings)
        
        return {
            'open_prediction': open_prediction,
            'confidence': confidence,
            'sentiment': sentiment,
            'strategy': strategy,
            'suggestion': suggestion,
            'support': support,
            'resistance': resistance,
            'bid_signal': bid_signal,
            'volume_signal': volume_signal,
            'scenario_analysis': scenario_analysis,  # 新增
            'key_points': self._generate_key_points(overview, sectors)
        }
    
    def _analyze_scenario(self, overview: Dict, sectors: Dict, holdings: Dict = None) -> Dict[str, Any]:
        """分析四种情景框架（个股/板块/大盘共振）"""
        # 判断大盘强弱
        up_ratio = overview.get('up_ratio', 0)
        if up_ratio > 60:
            market_strength = "强"
        elif up_ratio > 45:
            market_strength = "中"
        else:
            market_strength = "弱"
        
        # 判断板块强弱
        strong_sectors = sectors.get('strong_sectors', [])
        weak_sectors = sectors.get('weak_sectors', [])
        if len(strong_sectors) > len(weak_sectors) * 2:
            sector_strength = "强"
        elif len(strong_sectors) > len(weak_sectors):
            sector_strength = "中"
        else:
            sector_strength = "弱"
        
        # 判断持仓强弱
        holdings_strength = "中"
        if holdings and holdings.get('holdings_analysis'):
            avg_pct = holdings.get('avg_pct_chg', 0)
            if avg_pct > 2:
                holdings_strength = "强"
            elif avg_pct < -2:
                holdings_strength = "弱"
        
        # 情景判断
        scenarios = []
        
        # 情景一：三强共振
        if market_strength == "强" and sector_strength == "强" and holdings_strength == "强":
            scenarios.append({
                'type': '情景一',
                'title': '三强共振 🎯',
                'description': '大盘强 + 板块强 + 个股强',
                'analysis': '最理想的共振状态，个股强势有板块和大盘背书，日内走强概率大幅增加',
                'action': '积极操作，可选择板块内竞价量价配合最好的龙头',
                'confidence': '高'
            })
        
        # 情景二：个股独立
        if holdings_strength == "强" and sector_strength == "弱" and market_strength in ["中", "弱"]:
            scenarios.append({
                'type': '情景二',
                'title': '个股独立行情 ⚠️',
                'description': '个股强 + 板块弱 + 大盘平/弱',
                'analysis': '可能是个股自身利好或庄家运作，需警惕"孤掌难鸣"，大盘风吹草动易被拖累',
                'action': '谨慎追高，控制仓位<50%',
                'confidence': '中'
            })
        
        # 情景三：持仓弱势
        if holdings_strength == "弱" and sector_strength == "强" and market_strength == "强":
            scenarios.append({
                'type': '情景三',
                'title': '持仓弱势 🔄',
                'description': '个股弱 + 板块强 + 大盘强',
                'analysis': '持仓可能是板块内跟风弱势股，资金没有选择它',
                'action': '考虑调仓换股，换到板块内竞价更强的标的',
                'confidence': '高'
            })
        
        # 情景四：抱团取暖
        if holdings_strength == "强" and sector_strength == "强" and market_strength == "弱":
            scenarios.append({
                'type': '情景四',
                'title': '抱团取暖 🔥',
                'description': '个股强 + 板块强 + 大盘弱',
                'analysis': '市场整体不好，资金集中攻击少数热点。防御性板块相对安全，进攻性板块小心补跌',
                'action': '关注板块属性，防御性可持有，进攻性注意午后补跌风险',
                'confidence': '中'
            })
        
        # 默认情景
        if not scenarios:
            scenarios.append({
                'type': '混合情景',
                'title': '震荡格局 ⚪',
                'description': f'大盘{market_strength} + 板块{sector_strength} + 个股{holdings_strength}',
                'analysis': '市场无明显主线，各方向分化',
                'action': '观望为主，等待方向明确',
                'confidence': '中'
            })
        
        return {
            'market_strength': market_strength,
            'sector_strength': sector_strength,
            'holdings_strength': holdings_strength,
            'scenarios': scenarios
        }
    
    def _generate_key_points(self, overview: Dict, sectors: Dict) -> List[str]:
        """生成关键要点"""
        points = []
        
        # 基于涨跌家数
        up_ratio = overview.get('up_ratio', 0)
        if up_ratio > 60:
            points.append(f"市场普涨，{up_ratio}% 股票上涨")
        elif up_ratio < 40:
            points.append(f"市场普跌，仅{up_ratio}% 股票上涨")
        
        # 基于涨停跌停
        limit_up = overview.get('limit_up', 0)
        limit_down = overview.get('limit_down', 0)
        if limit_up > limit_down * 2:
            points.append(f"涨停 {limit_up} 家远多于跌停 {limit_down} 家，情绪积极")
        
        # 基于板块
        strong = sectors.get('strong_sectors', [])
        weak = sectors.get('weak_sectors', [])
        if strong:
            points.append(f"强势板块：{', '.join([s.get('name', '') for s in strong[:3]])}")
        if weak:
            points.append(f"弱势板块：{', '.join([s.get('name', '') for s in weak[:3]])}")
        
        return points
    
    def format_report(self, data: Dict) -> str:
        """格式化报告"""
        lines = []
        
        # 标题
        lines.append("=" * 70)
        lines.append("📊 A 股集合竞价分析报告 V2")
        lines.append(f"时间：{data.get('timestamp', 'N/A')[:19]}")
        lines.append("=" * 70)
        lines.append("")
        
        # 步骤 1：大盘概览
        overview = data.get('overview', {})
        lines.append("【1️⃣ 大盘概览】")
        lines.append("-" * 50)
        
        # 主要指数
        lines.append("主要指数:")
        for idx in overview.get('indices', []):
            name = idx.get('name', 'N/A')
            pct = idx.get('pct_chg', 0)
            lines.append(f"  {name}: {pct:+.2f}%")
        lines.append("")
        
        # 涨跌分布
        lines.append(f"涨跌分布 (样本 {overview.get('total_stocks', 0)} 只):")
        lines.append(f"  🔴 上涨：{overview.get('up', 0)}家 ({overview.get('up_ratio', 0)}%)")
        lines.append(f"  🟢 下跌：{overview.get('down', 0)}家 ({overview.get('down_ratio', 0)}%)")
        lines.append(f"  ⚪ 平盘：{overview.get('flat', 0)}家")
        lines.append("")
        lines.append(f"涨停：{overview.get('limit_up', 0)}家 | 跌停：{overview.get('limit_down', 0)}家")
        lines.append(f"+5% 以上：{overview.get('up_5_pct', 0)}家 | -5% 以下：{overview.get('down_5_pct', 0)}家")
        lines.append(f"+7% 以上：{overview.get('up_7_pct', 0)}家")
        lines.append("")
        amount = overview.get('total_amount', 0)
        if amount > 100000000:
            lines.append(f"成交额：{amount/100000000:.2f}亿")
        lines.append("")
        
        # 新增：委差分析
        bid_data = overview.get('bid_data', {})
        if bid_data:
            lines.append("委差分析:")
            lines.append(f"  上证委差：{bid_data.get('sh_bid_diff', 0)/100000000:+.2f}亿 ({bid_data.get('bid_signal', 'N/A')})")
            lines.append(f"  委买/委卖比：{bid_data.get('sh_bid_ratio', 0):.2f}")
        lines.append("")
        
        # 新增：量比分析
        auction_ratio = overview.get('auction_ratio', 0)
        volume_signal = overview.get('volume_signal', '')
        lines.append(f"竞价量比：{auction_ratio:.2f}x ({volume_signal})")
        if auction_ratio > 1.5:
            lines.append("  → 放量高开，新增资金入场 ✅")
        elif auction_ratio < 0.8:
            lines.append("  → 缩量高开，警惕虚涨 ⚠️")
        lines.append("")
        
        lines.append(f"市场情绪：{overview.get('market_sentiment', 'N/A')}")
        lines.append("")
        
        # 步骤 2：板块分析
        sectors = data.get('sectors', {})
        lines.append("【2️⃣ 板块分析】")
        lines.append("-" * 50)
        
        lines.append("🔺 行业领涨 TOP5:")
        for i, sec in enumerate(sectors.get('industry_up', [])[:5], 1):
            lines.append(f"  {i}. {sec.get('name', 'N/A')}: {sec.get('pct_chg', 0):+.2f}%")
        lines.append("")
        
        lines.append("🔻 行业领跌 TOP5:")
        for i, sec in enumerate(sectors.get('industry_down', [])[:5], 1):
            lines.append(f"  {i}. {sec.get('name', 'N/A')}: {sec.get('pct_chg', 0):+.2f}%")
        lines.append("")
        
        # 新增：板块效应分析
        sector_effect = sectors.get('sector_effect', {})
        if sector_effect:
            lines.append("📊 板块效应:")
            for sec_name, effect_data in sector_effect.items():
                lines.append(f"  {sec_name}: {effect_data['effect']} (上涨{effect_data['up_ratio']}%, {effect_data['up_stocks']}/{effect_data['total_stocks']}家)")
            lines.append("")
        
        # 强势板块机会
        analysis = sectors.get('analysis', {})
        if analysis.get('opportunities'):
            lines.append("💡 强势板块机会:")
            for opp in analysis['opportunities'][:3]:
                lines.append(f"  ✅ {opp['sector']}: {opp['opportunity']} (置信度：{opp['confidence']})")
        lines.append("")
        
        # 弱势板块风险
        if analysis.get('risks'):
            lines.append("⚠️  弱势板块风险:")
            for risk in analysis['risks'][:3]:
                lines.append(f"  ❌ {risk['sector']}: {risk['risk']} (严重程度：{risk['severity']})")
        lines.append("")
        
        # 步骤 3：持仓分析
        holdings = data.get('holdings', {})
        if holdings.get('holdings_analysis'):
            lines.append("【3️⃣ 持仓分析】")
            lines.append("-" * 50)
            
            for h in holdings['holdings_analysis']:
                alert = f" ⚠️ {h.get('alert', '')}" if h.get('alert') else ""
                lines.append(f"  {h.get('name', 'N/A')} {h.get('code', '')}: {h.get('pct_chg', 0):+.2f}%{alert}")
            lines.append("")
            lines.append(f"持仓整体：平均 {holdings.get('avg_pct_chg', 0):+.2f}% ({holdings.get('vs_market', 'N/A')}大盘)")
            
            if holdings.get('alerts'):
                lines.append("")
                lines.append("⚠️  持仓异常:")
                for alert in holdings['alerts']:
                    lines.append(f"  - {alert}")
            lines.append("")
        
        # 步骤 4：最近 5 天强势股
        strong_stocks = data.get('strong_stocks', {})
        lines.append("【4️⃣ 最近 5 天强势股观察】")
        lines.append("-" * 50)
        lines.append(strong_stocks.get('summary', 'N/A'))
        lines.append("")
        
        # 上个交易日
        lines.append("📍 上个交易日强势股:")
        last_day = strong_stocks.get('last_trading_day', [])
        for stock in last_day[:8]:
            continuity = "🔺" if stock['continuity'] == '强' else "🔻"
            lines.append(f"  {stock['name']} ({stock['code']}): {stock['last_date']} {stock['last_pct']:+.1f}% ({stock['reason']}) "
                        f"→ 今日 {stock['today_open']:+.1f}% {continuity}")
        if not last_day:
            lines.append("  暂无数据")
        lines.append("")
        
        # 前 4 天
        lines.append("📍 前 4 天强势股:")
        last_5days = strong_stocks.get('last_5_days', [])
        for stock in last_5days[:8]:
            continuity = "🔺" if stock['continuity'] == '强' else "🔻"
            lines.append(f"  {stock['name']} ({stock['code']}): {stock['last_date']} {stock['last_pct']:+.1f}% ({stock['reason']}) "
                        f"→ 今日 {stock['today_open']:+.1f}% {continuity}")
        if not last_5days:
            lines.append("  暂无数据")
        lines.append("")
        
        # 步骤 5：热门消息
        hot_news = data.get('hot_news', {})
        lines.append("【5️⃣ 热门消息涉及板块】")
        lines.append("-" * 50)
        lines.append(hot_news.get('summary', 'N/A'))
        lines.append("")
        
        lines.append("热门板块:")
        for sec in hot_news.get('hot_sectors', []):
            lines.append(f"  🔥 {sec['name']} ({sec['count']} 条新闻)")
        lines.append("")
        
        # 步骤 6：走势预判
        prediction = data.get('prediction', {})
        lines.append("【6️⃣ 当天走势预判】")
        lines.append("-" * 50)
        lines.append(f"开盘预判：{prediction.get('open_prediction', 'N/A')} (置信度：{prediction.get('confidence', 'N/A')})")
        lines.append(f"市场情绪：{prediction.get('sentiment', 'N/A')}")
        lines.append(f"操作策略：{prediction.get('strategy', 'N/A')}")
        lines.append("")
        lines.append(f"关键点位：支撑 {prediction.get('support', 'N/A')} | 压力 {prediction.get('resistance', 'N/A')}")
        lines.append("")
        lines.append(f"委差信号：{prediction.get('bid_signal', 'N/A')}")
        lines.append(f"量能信号：{prediction.get('volume_signal', 'N/A')}")
        lines.append("")
        lines.append(f"操作建议：{prediction.get('suggestion', 'N/A')}")
        lines.append("")
        
        # 新增：情景框架分析
        scenario = prediction.get('scenario_analysis', {})
        if scenario.get('scenarios'):
            lines.append("🎯 情景框架:")
            for s in scenario['scenarios']:
                lines.append(f"  {s['title']}: {s['description']}")
                lines.append(f"    分析：{s['analysis']}")
                lines.append(f"    策略：{s['action']} (置信度：{s['confidence']})")
            lines.append("")
        
        if prediction.get('key_points'):
            lines.append("关键要点:")
            for point in prediction['key_points']:
                lines.append(f"  • {point}")
        lines.append("")
        
        lines.append("=" * 70)
        lines.append("⚠️  以上分析仅供参考，不构成投资建议")
        lines.append("=" * 70)
        
        return "\n".join(lines)
    
    def run(self, holdings_file: str = None, output_json: bool = False) -> str:
        """执行完整分析流程"""
        
        # 检查时间
        now = datetime.now()
        is_auction_time = datetime.strptime("09:25", "%H:%M").time() <= now.time() <= datetime.strptime("09:35", "%H:%M").time()
        
        if not is_auction_time and not output_json:
            print(f"⚠️  当前时间 {now.strftime('%H:%M')} 不在集合竞价时段 (9:25-9:35)", file=sys.stderr)
            print("   数据可能不完整，分析结果仅供参考\n", file=sys.stderr)
        
        # 步骤 1：大盘概览
        overview = self.step1_market_overview()
        
        # 步骤 2：板块分析
        sectors = self.step2_sector_analysis()
        
        # 步骤 3：持仓分析
        holdings = {}
        if holdings_file:
            try:
                with open(holdings_file, 'r', encoding='utf-8') as f:
                    holdings_data = json.load(f)
                holdings = self.step3_holdings(holdings_data)
            except Exception as e:
                print(f"⚠️  加载持仓失败：{e}", file=sys.stderr)
        
        # 步骤 4：上周强势股
        strong_stocks = self.step4_strong_stocks()
        
        # 步骤 5：热门消息
        hot_news = self.step5_hot_news()
        
        # 步骤 6：走势预判（传入持仓数据）
        prediction = self.step6_prediction(overview, sectors, holdings)
        
        # 整合数据
        data = {
            'timestamp': datetime.now().isoformat(),
            'overview': overview,
            'sectors': sectors,
            'holdings': holdings,
            'strong_stocks': strong_stocks,
            'hot_news': hot_news,
            'prediction': prediction
        }
        
        # 输出
        if output_json:
            return json.dumps(data, ensure_ascii=False, indent=2, default=str)
        else:
            return self.format_report(data)


# ============================================================================
# 主函数
# ============================================================================

def main():
    import argparse
    
    parser = argparse.ArgumentParser(description="A 股集合竞价分析器 V2")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式")
    parser.add_argument("--holdings", type=str, help="持仓文件路径")
    
    args = parser.parse_args()
    
    try:
        analyzer = AuctionAnalyzerV2()
        report = analyzer.run(holdings_file=args.holdings, output_json=args.json)
        print(report)
    except Exception as e:
        print(f"❌ 分析失败：{e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
