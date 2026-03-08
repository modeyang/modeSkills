import urllib.request
import urllib.parse
import json
import sys
from .config import get_token

BASE_URL = "http://jvQuant.com/query/server"

def get_server_address(market, type_str, token):
    """
    查询分配的服务器地址
    market: 'ab' (沪深), 'us' (美股), 'hk' (港股)
    type_str: 'websocket' (行情), 'trade' (交易)
    """
    params = {
        "market": market,
        "type": type_str,
        "token": token
    }
    query_string = urllib.parse.urlencode(params)
    url = f"{BASE_URL}?{query_string}"
    
    print(f"Requesting: {url}")
    try:
        with urllib.request.urlopen(url) as response:
            data = response.read().decode('utf-8')
            return data
    except Exception as e:
        return f"Error: {e}"

def main():
    try:
        token = get_token()
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)

    print("--- jvQuant 服务器分配查询 ---")
    
    # 沪深行情
    print("\n[沪深 WebSocket 行情]")
    print(get_server_address("ab", "websocket", token))

    # 沪深交易
    print("\n[沪深 交易服务器]")
    print(get_server_address("ab", "trade", token))

    # 美股行情
    print("\n[美股 WebSocket 行情]")
    print(get_server_address("us", "websocket", token))

    # 港股行情
    print("\n[港股 WebSocket 行情]")
    print(get_server_address("hk", "websocket", token))

if __name__ == "__main__":
    main()
