import requests
from typing import Dict, Optional
from .config import Config, logger

class TradeClient:
    """
    jvQuant Trading Client
    Supports stock, ETF, and convertible bond trading.
    """
    
    def __init__(self, server_url: Optional[str] = None, token: Optional[str] = None):
        """
        Initialize the trading client.
        
        Args:
            server_url: Trading server URL (optional, defaults to Config)
            token: API Token (optional, defaults to Config)
        """
        self.server_url = (server_url or Config.TRADE_SERVER).rstrip('/')
        self.token = token or Config.TOKEN
        self.ticket = None
        self.session = requests.Session()
        
        if not self.token:
            logger.error("Token is missing for TradeClient")

    def _get_trade_server(self) -> Optional[str]:
        """
        Allocate a trading server address from jvQuant
        """
        # If the configured URL is already an IP address (or custom domain), use it directly
        # Otherwise, assume it's the allocation URL
        if "query/server" not in Config.TRADE_SERVER:
             return Config.TRADE_SERVER
             
        try:
            logger.info(f"Allocating trade server from {Config.TRADE_SERVER}...")
            # Append token if needed, though usually it's in the query params already
            url = f"{Config.TRADE_SERVER}&token={self.token}"
            response = self.session.get(url, timeout=10)
            
            if response.status_code == 200:
                resp_text = response.text.strip()
                server_url = None
                
                # Check if response is JSON (new format)
                if resp_text.startswith('{') or resp_text.startswith('['):
                    try:
                        import json
                        data = json.loads(resp_text)
                        if data.get('code') == '0' and 'server' in data:
                            server_url = data.get('server').replace('\\/', '/')
                    except Exception:
                        pass
                
                # Fallback to plain text (old format)
                if not server_url and resp_text.startswith("http"):
                    server_url = resp_text

                if server_url and server_url.startswith("http"):
                    logger.info(f"Allocated trade server: {server_url}")
                    return server_url
                else:
                    logger.error(f"Invalid server address received: {resp_text}")
            else:
                logger.error(f"Failed to allocate server: HTTP {response.status_code}")
                
        except Exception as e:
            logger.error(f"Server allocation error: {e}")
            
        return None

    def login(self, account: Optional[str] = None, password: Optional[str] = None) -> Dict:
        """
        Login to the trading counter.
        """
        acc = account or Config.ACCOUNT
        pwd = password or Config.PASSWORD
        
        if not acc or not pwd:
            return {'code': '-1', 'message': 'Account or Password missing'}

        # Ensure we have a valid server URL
        if not self.server_url or "query/server" in self.server_url:
            allocated_url = self._get_trade_server()
            if allocated_url:
                self.server_url = allocated_url.rstrip('/')
            else:
                return {'code': '-1', 'message': 'Failed to allocate trading server'}

        url = f"{self.server_url}/login"
        params = {
            'token': self.token,
            'acc': acc,
            'pass': pwd
        }
        
        try:
            logger.info(f"Logging in to {self.server_url}...")
            response = self.session.get(url, params=params, timeout=10)
            result = response.json()
            
            if result.get('code') == '0':
                self.ticket = result.get('ticket')
                logger.info("Login successful")
            else:
                logger.warning(f"Login failed: {result.get('message')}")
                
            return result
        except Exception as e:
            logger.error(f"Login error: {e}")
            return {'code': '-1', 'message': f'Login exception: {str(e)}'}
    
    def _check_auth(self) -> Dict:
        if not self.ticket:
            return {'code': '-1', 'message': 'Not logged in. Please call login() first.'}
        return {'code': '0'}

    def buy(self, code: str, name: str, price: float, volume: int) -> Dict:
        """Execute Buy Order"""
        auth = self._check_auth()
        if auth['code'] != '0': return auth
            
        url = f"{self.server_url}/buy"
        params = {
            'token': self.token,
            'ticket': self.ticket,
            'code': code,
            'name': name,
            'price': str(price),
            'volume': str(volume)
        }
        
        try:
            logger.info(f"Buying {name}({code}): {volume} @ {price}")
            response = self.session.get(url, params=params, timeout=5)
            return response.json()
        except Exception as e:
            return {'code': '-1', 'message': f'Buy error: {str(e)}'}
    
    def sell(self, code: str, name: str, price: float, volume: int) -> Dict:
        """Execute Sell Order"""
        auth = self._check_auth()
        if auth['code'] != '0': return auth
            
        url = f"{self.server_url}/sale"
        params = {
            'token': self.token,
            'ticket': self.ticket,
            'code': code,
            'name': name,
            'price': str(price),
            'volume': str(volume)
        }
        
        try:
            logger.info(f"Selling {name}({code}): {volume} @ {price}")
            response = self.session.get(url, params=params, timeout=5)
            return response.json()
        except Exception as e:
            return {'code': '-1', 'message': f'Sell error: {str(e)}'}
    
    def cancel_order(self, order_id: str) -> Dict:
        """Cancel an order"""
        auth = self._check_auth()
        if auth['code'] != '0': return auth
            
        url = f"{self.server_url}/cancel"
        params = {
            'token': self.token,
            'ticket': self.ticket,
            'order_id': order_id
        }
        
        try:
            response = self.session.get(url, params=params, timeout=5)
            return response.json()
        except Exception as e:
            return {'code': '-1', 'message': f'Cancel error: {str(e)}'}
    
    def get_holdings(self) -> Dict:
        """Query Holdings"""
        auth = self._check_auth()
        if auth['code'] != '0': return auth
            
        url = f"{self.server_url}/check_hold"
        params = {'token': self.token, 'ticket': self.ticket}
        
        try:
            response = self.session.get(url, params=params, timeout=10)
            return response.json()
        except Exception as e:
            return {'code': '-1', 'message': f'Query holdings error: {str(e)}'}
    
    def get_trade_records(self) -> Dict:
        """Query Trade Records"""
        auth = self._check_auth()
        if auth['code'] != '0': return auth
            
        url = f"{self.server_url}/check_order"
        params = {'token': self.token, 'ticket': self.ticket}
        
        try:
            response = self.session.get(url, params=params, timeout=10)
            return response.json()
        except Exception as e:
            return {'code': '-1', 'message': f'Query records error: {str(e)}'}
