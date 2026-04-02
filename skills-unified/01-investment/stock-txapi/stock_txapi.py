#!/usr/bin/env python3
"""
腾讯股票API封装
提供实时行情、K线、资金流向、龙虎榜等数据
"""

import requests
import json
import time
from typing import Dict, List, Optional, Union

# API域名
BASE_URL_QT = "qt.gtimg.cn"
BASE_URL_WEB = "web.ifzq.gtimg.cn"
BASE_URL_APP = "web.ifzq.gtappstock.com"

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
}


def _get(url: str, params: dict = None) -> dict:
    """通用请求"""
    try:
        resp = requests.get(url, params=params, headers=HEADERS, timeout=10)
        return {'status': 'ok', 'data': resp.text, 'code': 200}
    except Exception as e:
        return {'status': 'error', 'message': str(e), 'code': 500}


def _parse_quote(content: str, code: str) -> dict:
    """解析实时行情"""
    if not content or content == 'null':
        return {'error': '无数据'}
    
    try:
        key = f"v_{code}"
        if key in content:
            content = content.replace(f'{key}="', '').replace('"', '')
            parts = content.split('~')
            
            if len(parts) < 20:
                return {'error': '数据不完整'}
            
            current = float(parts[3]) if parts[3] else 0
            prev = float(parts[11]) if parts[11] else 0
            
            # 手动计算涨跌幅
            change = current - prev
            pct = (change / prev * 100) if prev > 0 else 0
            
            # 修正异常字段
            high = float(parts[8]) if parts[8] and float(parts[8]) < current * 1.5 else current
            low = float(parts[9]) if parts[9] and float(parts[9]) > current * 0.5 else current
            open_price = float(parts[10]) if parts[10] and float(parts[10]) < current * 1.5 else prev
            
            return {
                'name': parts[1],
                'code': parts[2],
                'current': current,
                'prev_close': prev,
                'open': open_price,
                'high': high,
                'low': low,
                'change': round(change, 2),
                'change_pct': round(pct, 2),
                'volume': int(parts[6]) if parts[6] else 0,
                'amount': float(parts[7]) if parts[7] else 0,
                'turnover': float(parts[12]) if parts[12] else 0,
            }
    except Exception as e:
        return {'error': f'解析失败: {str(e)}'}
    
    return {'error': '未知错误'}


def get_realtime_quote(code: str) -> dict:
    """获取实时行情"""
    url = f"https://{BASE_URL_QT}/q={code}"
    result = _get(url)
    
    if result['status'] == 'ok':
        return _parse_quote(result['data'], code)
    return result


def get_realtime_quotes(codes: List[str]) -> List[dict]:
    """批量获取实时行情"""
    code_str = ','.join(codes)
    url = f"https://{BASE_URL_QT}/q={code_str}"
    result = _get(url)
    
    if result['status'] == 'ok':
        quotes = []
        for code in codes:
            quote = _parse_quote(result['data'], code)
            if 'error' not in quote:
                quotes.append(quote)
        return quotes
    return []


def get_kline(code: str, ktype: str = "day", num: int = 100, fq: str = "qfq") -> dict:
    """获取K线数据"""
    url = f"https://{BASE_URL_WEB}/appstock/app/fqkline/get"
    # 腾讯 fqkline 接口要求保留起止日期两个占位字段：
    # symbol,period,start,end,count,fq
    params = {'param': f"{code},{ktype},,,{num},{fq}"}
    result = _get(url, params)
    
    if result['status'] == 'ok':
        try:
            data = json.loads(result['data'])
            
            if data.get('code') != 0:
                return {'status': 'error', 'message': data.get('msg', 'error')}
            
            stock_data = data.get('data', {}).get(code, {})
            if not isinstance(stock_data, dict):
                return {'status': 'error', 'message': 'unexpected kline payload structure'}
            
            # 尝试多种字段名
            klines = stock_data.get('qfqday', [])
            if not klines:
                klines = stock_data.get('day', [])
            if not klines:
                klines = stock_data.get('qfq', [])
            
            result = []
            for k in klines:
                if len(k) >= 5:
                    volume = int(float(k[5])) if len(k) > 5 and k[5] else 0
                    result.append({
                        'date': k[0],
                        'open': float(k[1]),
                        'close': float(k[2]),
                        'high': float(k[3]),
                        'low': float(k[4]),
                        'volume': volume,
                    })
            
            sliced = result[:num]
            return {'status': 'ok', 'data': sliced, 'count': len(sliced)}
            
        except Exception as e:
            return {'status': 'error', 'message': str(e)}
    
    return result


def get_money_flow(code: str) -> dict:
    """获取资金流向"""
    url = f"https://{BASE_URL_APP}/appstock/app/finance/mainfund"
    params = {'_var': 'mainfund', 'param': code}
    result = _get(url, params)
    
    if result['status'] == 'ok':
        try:
            text = result['data']
            start = text.find('{')
            end = text.rfind('}') + 1
            json_str = text[start:end]
            data = json.loads(json_str)
            
            fund = data.get('data', {}).get(code, {})
            return {
                'status': 'ok',
                'main_in': fund.get('main_in', 0),
                'main_out': fund.get('main_out', 0),
                'net_in': fund.get('net_in', 0),
                'main_rate': fund.get('main_rate', 0),
            }
        except Exception as e:
            return {'status': 'error', 'message': str(e)}
    
    return result


def get_longhu_list(date: str = None) -> dict:
    """获取龙虎榜列表"""
    if not date:
        date = time.strftime("%Y%m%d")
    
    url = f"https://{BASE_URL_APP}/appstock/app/longhu/getLongHuList"
    params = {'date': date}
    result = _get(url, params)
    
    if result['status'] == 'ok':
        try:
            data = json.loads(result['data'])
            return {'status': 'ok', 'data': data}
        except Exception as e:
            return {'status': 'error', 'message': str(e)}
    
    return result


def get_big_deals(code: str, num: int = 50) -> dict:
    """获取大单交易"""
    url = f"https://{BASE_URL_QT}/q={code},bigDeal,{num}"
    result = _get(url)
    
    if result['status'] == 'ok':
        try:
            text = result['data']
            key = f"v_{code}_bigDeal"
            if key in text:
                text = text.replace(f'{key}="', '').replace('"', '')
                deals = []
                for line in text.split('\n'):
                    parts = line.split('~')
                    if len(parts) >= 4:
                        deals.append({
                            'time': parts[0],
                            'price': float(parts[1]),
                            'volume': int(parts[2]),
                            'type': '买入' if parts[3] == 'B' else '卖出'
                        })
                return {'status': 'ok', 'data': deals}
        except Exception as e:
            return {'status': 'error', 'message': str(e)}
    
    return result


def get_company_info(code: str) -> dict:
    """获取公司基本信息（通过实时行情）"""
    # 简化方案：通过实时行情返回基本信息
    quote = get_realtime_quote(code)
    if 'error' not in quote:
        return {
            'status': 'ok',
            'name': quote.get('name', ''),
            'code': quote.get('code', ''),
            'current': quote.get('current', 0),
            'prev_close': quote.get('prev_close', 0),
        }
    return {'status': 'error', 'message': '获取失败'}


def get_depth(code: str) -> dict:
    """获取盘口数据"""
    url = f"https://{BASE_URL_QT}/q={code},diy_zhangdan"
    result = _get(url)
    
    if result['status'] == 'ok':
        try:
            text = result['data']
            key = f"v_{code}_diy_zhangdan"
            if key in text:
                text = text.replace(f'{key}="', '').replace('"', '')
                parts = text.split('~')
                return {
                    'status': 'ok',
                    'turnover_rate': parts[0] if parts[0] else 0,
                    'ratio': parts[1] if parts[1] else 0,
                }
        except Exception as e:
            return {'status': 'error', 'message': str(e)}
    
    return result


# CLI入口
if __name__ == "__main__":
    import sys
    
    if len(sys.argv) < 3:
        print("用法:")
        print("  python stock_txapi.py quote <股票代码>   # 实时行情")
        print("  python stock_txapi.py kline <代码> <类型> <数量>  # K线")
        print("  python stock_txapi.py flow <代码>         # 资金流向")
        print("  python stock_txapi.py longhu             # 龙虎榜")
        sys.exit(1)
    
    cmd = sys.argv[1]
    
    if cmd == "quote":
        code = sys.argv[2]
        data = get_realtime_quote(code)
        print(json.dumps(data, indent=2, ensure_ascii=False))
    
    elif cmd == "kline":
        code = sys.argv[2]
        ktype = sys.argv[3] if len(sys.argv) > 3 else "day"
        num = int(sys.argv[4]) if len(sys.argv) > 4 else 100
        data = get_kline(code, ktype, num)
        print(json.dumps(data, indent=2, ensure_ascii=False))
    
    elif cmd == "flow":
        code = sys.argv[2]
        data = get_money_flow(code)
        print(json.dumps(data, indent=2, ensure_ascii=False))
    
    elif cmd == "longhu":
        data = get_longhu_list()
        print(json.dumps(data, indent=2, ensure_ascii=False))
    
    else:
        print(f"未知命令: {cmd}")
