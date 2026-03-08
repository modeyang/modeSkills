#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Adata 代理管理器
支持自动从代理池获取、刷新、删除失效代理
"""

import adata
import requests
import time
from typing import Optional, Dict
import logging

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class AdataProxyManager:
    """Adata 代理管理器"""
    
    def __init__(
        self,
        proxy_pool_url: str = 'http://127.0.0.1:5010',
        auto_refresh: bool = True,
        max_retry: int = 3
    ):
        """
        初始化代理管理器
        
        Args:
            proxy_pool_url: 代理池 API 地址
            auto_refresh: 是否自动刷新失效代理
            max_retry: 最大重试次数
        """
        self.proxy_pool_url = proxy_pool_url
        self.auto_refresh = auto_refresh
        self.max_retry = max_retry
        self.current_proxy = None
        self.proxy_stats = {
            'success': 0,
            'fail': 0,
            'refresh': 0
        }
        
    def get_proxy(self) -> Optional[str]:
        """
        从代理池获取代理
        
        Returns:
            代理地址（ip:port）或 None
        """
        try:
            response = requests.get(
                f'{self.proxy_pool_url}/get',
                timeout=5
            )
            if response.status_code == 200:
                data = response.json()
                proxy = data.get('proxy')
                if proxy:
                    self.current_proxy = proxy
                    logger.info(f"✅ 获取代理成功: {proxy}")
                    return proxy
                else:
                    logger.warning("⚠️ 代理池返回空代理")
            else:
                logger.warning(f"⚠️ 代理池返回异常状态码: {response.status_code}")
        except requests.exceptions.Timeout:
            logger.error("❌ 请求代理池超时")
        except requests.exceptions.ConnectionError:
            logger.error(f"❌ 无法连接到代理池: {self.proxy_pool_url}")
        except Exception as e:
            logger.error(f"❌ 获取代理失败: {e}")
        return None
    
    def set_proxy(self, proxy: str) -> bool:
        """
        设置 adata 代理
        
        Args:
            proxy: 代理地址（ip:port）
            
        Returns:
            是否设置成功
        """
        try:
            adata.proxy(is_proxy=True, ip=proxy)
            self.current_proxy = proxy
            logger.info(f"✅ 代理已设置: {proxy}")
            return True
        except Exception as e:
            logger.error(f"❌ 设置代理失败: {e}")
            return False
    
    def delete_proxy(self, proxy: Optional[str] = None) -> bool:
        """
        从代理池删除失效代理
        
        Args:
            proxy: 要删除的代理，默认为当前代理
            
        Returns:
            是否删除成功
        """
        proxy_to_delete = proxy or self.current_proxy
        if not proxy_to_delete:
            logger.warning("⚠️ 没有可删除的代理")
            return False
        
        try:
            response = requests.get(
                f'{self.proxy_pool_url}/delete',
                params={'proxy': proxy_to_delete},
                timeout=5
            )
            if response.status_code == 200:
                logger.info(f"🗑️ 已删除失效代理: {proxy_to_delete}")
                if proxy_to_delete == self.current_proxy:
                    self.current_proxy = None
                return True
            else:
                logger.warning(f"⚠️ 删除代理失败，状态码: {response.status_code}")
        except Exception as e:
            logger.error(f"❌ 删除代理失败: {e}")
        return False
    
    def refresh_proxy(self) -> bool:
        """
        刷新代理（获取新代理并设置）
        
        Returns:
            是否刷新成功
        """
        new_proxy = self.get_proxy()
        if new_proxy:
            success = self.set_proxy(new_proxy)
            if success:
                self.proxy_stats['refresh'] += 1
                return True
        return False
    
    def execute_with_proxy(
        self,
        func,
        *args,
        auto_retry: bool = True,
        **kwargs
    ):
        """
        使用代理执行 adata 函数
        
        Args:
            func: adata 函数
            *args: 函数参数
            auto_retry: 失败是否自动重试
            **kwargs: 函数关键字参数
            
        Returns:
            函数执行结果或 None
        """
        retry_count = 0
        
        while retry_count < self.max_retry:
            try:
                # 执行函数
                result = func(*args, **kwargs)
                
                # 成功
                self.proxy_stats['success'] += 1
                logger.info(f"✅ 请求成功 (成功: {self.proxy_stats['success']}, "
                          f"失败: {self.proxy_stats['fail']}, "
                          f"刷新: {self.proxy_stats['refresh']})")
                return result
                
            except Exception as e:
                # 失败
                self.proxy_stats['fail'] += 1
                logger.warning(f"⚠️ 请求失败: {e}")
                
                # 是否自动重试
                if not auto_retry:
                    logger.error("❌ 不自动重试，退出")
                    return None
                
                # 是否达到最大重试次数
                if retry_count >= self.max_retry - 1:
                    logger.error(f"❌ 已达到最大重试次数 ({self.max_retry})，退出")
                    return None
                
                # 尝试刷新代理
                if self.auto_refresh:
                    logger.info(f"🔄 正在刷新代理... (重试 {retry_count + 1}/{self.max_retry})")
                    
                    # 删除当前失效代理
                    if self.current_proxy:
                        self.delete_proxy(self.current_proxy)
                    
                    # 获取新代理
                    if self.refresh_proxy():
                        retry_count += 1
                        time.sleep(1)  # 延迟 1 秒后重试
                        continue
                    else:
                        logger.error("❌ 刷新代理失败，退出")
                        return None
                else:
                    logger.error("❌ 不自动刷新代理，退出")
                    return None
        
        return None
    
    def get_stats(self) -> Dict:
        """
        获取代理统计信息
        
        Returns:
            统计信息字典
        """
        total = self.proxy_stats['success'] + self.proxy_stats['fail']
        success_rate = (
            self.proxy_stats['success'] / total * 100 
            if total > 0 else 0
        )
        
        return {
            **self.proxy_stats,
            'total': total,
            'success_rate': f"{success_rate:.2f}%",
            'current_proxy': self.current_proxy
        }
    
    def print_stats(self):
        """打印代理统计信息"""
        stats = self.get_stats()
        print("\n" + "=" * 50)
        print("代理统计信息")
        print("=" * 50)
        print(f"当前代理: {stats['current_proxy']}")
        print(f"总请求次数: {stats['total']}")
        print(f"成功次数: {stats['success']}")
        print(f"失败次数: {stats['fail']}")
        print(f"刷新次数: {stats['refresh']}")
        print(f"成功率: {stats['success_rate']}")
        print("=" * 50 + "\n")


# ============================================================================
# 使用示例
# ============================================================================

def example_basic_usage():
    """基础使用示例"""
    print("\n=== 示例 1: 基础使用 ===\n")
    
    # 创建代理管理器
    proxy_manager = AdataProxyManager()
    
    # 初始化代理
    proxy_manager.refresh_proxy()
    
    # 使用代理获取股票列表
    df = proxy_manager.execute_with_proxy(
        adata.stock.info.all_code
    )
    
    if df is not None:
        print(f"✅ 成功获取 {len(df)} 条股票数据")
        print(df.head(10))
    
    # 打印统计信息
    proxy_manager.print_stats()


def example_batch_requests():
    """批量请求示例"""
    print("\n=== 示例 2: 批量请求 ===\n")
    
    # 创建代理管理器
    proxy_manager = AdataProxyManager(auto_refresh=True)
    
    # 初始化代理
    proxy_manager.refresh_proxy()
    
    # 批量获取股票行情
    stock_codes = ['000001', '000002', '600519', '600036', '002837']
    
    for code in stock_codes:
        print(f"\n正在获取 {code} 的数据...")
        
        df = proxy_manager.execute_with_proxy(
            adata.stock.market.get_market,
            stock_code=code,
            start_date='2023-01-01',
            k_type=1
        )
        
        if df is not None:
            print(f"✅ {code} 数据获取成功，共 {len(df)} 条记录")
        
        # 延迟 1 秒，避免请求过快
        time.sleep(1)
    
    # 打印统计信息
    proxy_manager.print_stats()


def example_concept_analysis():
    """概念分析示例"""
    print("\n=== 示例 3: 概念分析 ===\n")
    
    # 创建代理管理器
    proxy_manager = AdataProxyManager(auto_refresh=True)
    
    # 初始化代理
    proxy_manager.refresh_proxy()
    
    # 获取商业航天概念成分股
    print("正在获取商业航天概念成分股...")
    df_constituents = proxy_manager.execute_with_proxy(
        adata.stock.info.concept_constituent_east,
        concept_code="BK0488"
    )
    
    if df_constituents is not None:
        print(f"✅ 成功获取 {len(df_constituents)} 只成分股")
        print(df_constituents.head(10))
        
        # 获取概念 K 线
        print("\n正在获取商业航天概念 K 线...")
        df_kline = proxy_manager.execute_with_proxy(
            adata.stock.market.get_market_concept_east,
            index_code="BK0488",
            k_type=1
        )
        
        if df_kline is not None:
            print(f"✅ 成功获取 {len(df_kline)} 条 K 线数据")
            print(df_kline.tail(10))
    
    # 打印统计信息
    proxy_manager.print_stats()


if __name__ == '__main__':
    # 运行示例
    example_basic_usage()
    # example_batch_requests()
    # example_concept_analysis()
