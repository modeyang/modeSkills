# coding:utf-8
"""
Adata 实用工具集

提供批量数据下载、缓存管理、数据验证等实用功能。
基于 adata 库的 A 股数据获取工具。
"""

import adata
import pandas as pd
import time
import logging
from pathlib import Path
from typing import List, Optional, Dict, Callable, Any, Union
from dataclasses import dataclass
import json
from datetime import datetime, timedelta

from .config import AdataConfig, Config, MarketConfig, Presets


# ============ 日志配置 ============
def setup_logger(name: str = "adata_tools", level=logging.INFO):
    """设置日志"""
    logger = logging.getLogger(name)
    logger.setLevel(level)

    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            '[%(asctime)s] %(levelname)s - %(message)s',
            datefmt='%H:%M:%S'
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)

    return logger


logger = setup_logger()


# ============ 数据验证工具 ============
class DataValidator:
    """数据验证工具"""

    @staticmethod
    def validate_stock_code(code: str) -> bool:
        """
        验证股票代码格式

        Args:
            code: 股票代码，如 '600519', '000001'

        Returns:
            True 如果格式有效
        """
        if not code or not isinstance(code, str):
            return False

        if not code.isdigit():
            return False

        # 检查代码长度和前缀
        if len(code) != 6:
            return False

        prefix = code[:3]
        valid_prefixes = [
            '600', '601', '603', '605',  # 沪市主板
            '688',                        # 沪市科创板
            '000', '001', '002', '003',  # 深市主板/中小板
            '300',                        # 深市创业板
        ]

        return prefix in valid_prefixes

    @staticmethod
    def validate_date(date_str: str) -> bool:
        """
        验证日期格式

        Args:
            date_str: 日期字符串，格式应为 'YYYY-MM-DD'

        Returns:
            True 如果格式有效
        """
        try:
            datetime.strptime(date_str, '%Y-%m-%d')
            return True
        except (ValueError, TypeError):
            return False

    @staticmethod
    def validate_dataframe(df: pd.DataFrame, min_rows: int = 1) -> Dict[str, Any]:
        """
        验证 DataFrame 有效性

        Args:
            df: 要验证的 DataFrame
            min_rows: 最小行数

        Returns:
            验证结果字典，包含 'valid' 和 'issues' 字段
        """
        issues = []

        if df is None:
            return {'valid': False, 'issues': ['DataFrame is None']}

        if df.empty:
            return {'valid': False, 'issues': ['DataFrame is empty']}

        if len(df) < min_rows:
            issues.append(f'DataFrame has only {len(df)} rows, expected at least {min_rows}')

        return {
            'valid': len(issues) == 0,
            'issues': issues
        }


# ============ 缓存管理 ============
class CacheManager:
    """缓存管理器"""

    def __init__(self, config: Optional[AdataConfig] = None):
        """
        初始化缓存管理器

        Args:
            config: Adata 配置，如果不提供则使用默认配置
        """
        self.config = config or Config.get()
        self.logger = logger

    def get_cache_path(self, data_type: str, identifier: str, **params) -> Path:
        """
        生成缓存文件路径

        Args:
            data_type: 数据类型 (market, info, concept, etc.)
            identifier: 标识符 (股票代码、概念代码等)
            **params: 其他参数，会被添加到文件名中

        Returns:
            缓存文件路径
        """
        # 生成参数字符串
        param_str = "_".join(f"{k}_{v}" for k, v in sorted(params.items())) if params else ""

        # 生成文件名
        if param_str:
            filename = f"{data_type}_{identifier}_{param_str}.{self.config.cache_format}"
        else:
            filename = f"{data_type}_{identifier}.{self.config.cache_format}"

        return self.config.cache_dir / filename

    def load_cache(self, cache_path: Path) -> Optional[pd.DataFrame]:
        """
        从缓存加载数据

        Args:
            cache_path: 缓存文件路径

        Returns:
            加载的 DataFrame，如果缓存无效则返回 None
        """
        if not self.config.cache_enabled:
            return None

        if not self.config.is_cache_valid(cache_path):
            return None

        try:
            if self.config.cache_format == 'parquet':
                return pd.read_parquet(cache_path)
            elif self.config.cache_format == 'csv':
                return pd.read_csv(cache_path, parse_dates=['trade_date'] if 'trade_date' in str(cache_path) else None)
            elif self.config.cache_format == 'json':
                return pd.read_json(cache_path)
            else:
                self.logger.warning(f"Unsupported cache format: {self.config.cache_format}")
                return None
        except Exception as e:
            self.logger.error(f"Failed to load cache {cache_path}: {e}")
            return None

    def save_cache(self, data: pd.DataFrame, cache_path: Path):
        """
        保存数据到缓存

        Args:
            data: 要缓存的数据
            cache_path: 缓存文件路径
        """
        if not self.config.cache_enabled:
            return

        try:
            # 确保目录存在
            cache_path.parent.mkdir(parents=True, exist_ok=True)

            if self.config.cache_format == 'parquet':
                data.to_parquet(cache_path, index=False)
            elif self.config.cache_format == 'csv':
                data.to_csv(cache_path, index=False)
            elif self.config.cache_format == 'json':
                data.to_json(cache_path, orient='records', force_ascii=False)
            else:
                self.logger.warning(f"Unsupported cache format: {self.config.cache_format}")
        except Exception as e:
            self.logger.error(f"Failed to save cache {cache_path}: {e}")

    def clear_cache(self, older_than_days: Optional[int] = None):
        """
        清理缓存

        Args:
            older_than_days: 清理多少天前的缓存，None 表示清理所有
        """
        if not self.config.cache_dir.exists():
            return

        cutoff_time = time.time() - (older_than_days * 86400) if older_than_days else 0

        for cache_file in self.config.cache_dir.glob(f"*.{self.config.cache_format}"):
            try:
                if cache_file.stat().st_mtime < cutoff_time:
                    cache_file.unlink()
                    self.logger.info(f"Removed cache: {cache_file.name}")
            except Exception as e:
                self.logger.error(f"Failed to remove cache {cache_file}: {e}")

    def get_cache_info(self) -> Dict[str, Any]:
        """
        获取缓存信息

        Returns:
            缓存统计信息
        """
        if not self.config.cache_dir.exists():
            return {
                'enabled': self.config.cache_enabled,
                'total_files': 0,
                'total_size_mb': 0,
                'cache_dir': str(self.config.cache_dir)
            }

        files = list(self.config.cache_dir.glob(f"*.{self.config.cache_format}"))
        total_size = sum(f.stat().st_size for f in files)

        return {
            'enabled': self.config.cache_enabled,
            'total_files': len(files),
            'total_size_mb': round(total_size / 1024 / 1024, 2),
            'cache_dir': str(self.config.cache_dir),
            'format': self.config.cache_format,
            'expire_days': self.config.cache_expire_days
        }


# ============ 数据获取工具 ============
class AdataTools:
    """
    Adata 数据工具类

    提供批量下载、缓存管理等实用功能
    """

    def __init__(self, config: Optional[AdataConfig] = None):
        """
        初始化工具类

        Args:
            config: Adata 配置
        """
        self.config = config or Config.get()
        self.cache_manager = CacheManager(self.config)
        self.validator = DataValidator()
        self.logger = logger

    def _retry_request(self, func: Callable, *args, max_retries: Optional[int] = None, **kwargs):
        """
        带重试的请求

        Args:
            func: 要执行的函数
            *args: 位置参数
            max_retries: 最大重试次数
            **kwargs: 关键字参数

        Returns:
            函数执行结果
        """
        max_retries = max_retries or self.config.max_retries

        for attempt in range(max_retries):
            try:
                return func(*args, **kwargs)
            except Exception as e:
                if attempt < max_retries - 1:
                    self.logger.warning(f"Request failed (attempt {attempt + 1}/{max_retries}): {e}")
                    time.sleep(self.config.retry_delay)
                else:
                    self.logger.error(f"Request failed after {max_retries} attempts: {e}")
                    raise

    # ============ 股票信息工具 ============
    def get_all_stock_codes(self, use_cache: bool = True) -> pd.DataFrame:
        """
        获取所有股票代码（带缓存）

        Args:
            use_cache: 是否使用缓存

        Returns:
            股票代码 DataFrame
        """
        cache_path = self.cache_manager.get_cache_path('info', 'all_codes')

        # 尝试从缓存加载
        if use_cache:
            cached = self.cache_manager.load_cache(cache_path)
            if cached is not None:
                self.logger.info("Loaded all stock codes from cache")
                return cached

        # 从 API 获取
        self.logger.info("Fetching all stock codes from API...")
        df = adata.stock.info.all_code()

        # 保存到缓存
        self.cache_manager.save_cache(df, cache_path)

        return df

    def get_stock_info(self, stock_code: str, use_cache: bool = True) -> Dict[str, pd.DataFrame]:
        """
        获取单个股票的完整信息

        Args:
            stock_code: 股票代码
            use_cache: 是否使用缓存

        Returns:
            包含各类信息的字典
        """
        if not self.validator.validate_stock_code(stock_code):
            raise ValueError(f"Invalid stock code: {stock_code}")

        info = {}

        # 股本信息
        cache_path = self.cache_manager.get_cache_path('shares', stock_code)
        if use_cache:
            cached = self.cache_manager.load_cache(cache_path)
            if cached is not None:
                info['shares'] = cached
            else:
                info['shares'] = adata.stock.info.get_stock_shares(stock_code=stock_code, is_history=False)
                self.cache_manager.save_cache(info['shares'], cache_path)
        else:
            info['shares'] = adata.stock.info.get_stock_shares(stock_code=stock_code, is_history=False)

        # 行业信息
        cache_path = self.cache_manager.get_cache_path('industry', stock_code)
        if use_cache:
            cached = self.cache_manager.load_cache(cache_path)
            if cached is not None:
                info['industry'] = cached
            else:
                info['industry'] = adata.stock.info.get_industry_sw(stock_code=stock_code)
                self.cache_manager.save_cache(info['industry'], cache_path)
        else:
            info['industry'] = adata.stock.info.get_industry_sw(stock_code=stock_code)

        # 概念信息
        cache_path = self.cache_manager.get_cache_path('concept', stock_code)
        if use_cache:
            cached = self.cache_manager.load_cache(cache_path)
            if cached is not None:
                info['concepts'] = cached
            else:
                info['concepts'] = adata.stock.info.get_concept_east(stock_code=stock_code)
                self.cache_manager.save_cache(info['concepts'], cache_path)
        else:
            info['concepts'] = adata.stock.info.get_concept_east(stock_code=stock_code)

        return info

    # ============ 市场行情工具 ============
    def batch_download_market(
        self,
        stock_codes: List[str],
        start_date: str,
        k_type: int = 1,
        adjust_type: int = 1,
        use_cache: bool = True,
        progress_callback: Optional[Callable[[int, int], None]] = None
    ) -> Dict[str, pd.DataFrame]:
        """
        批量下载多只股票的行情数据

        Args:
            stock_codes: 股票代码列表
            start_date: 开始日期
            k_type: K线类型
            adjust_type: 复权类型
            use_cache: 是否使用缓存
            progress_callback: 进度回调函数 callback(current, total)

        Returns:
            字典，key 为股票代码，value 为行情 DataFrame
        """
        results = {}
        total = len(stock_codes)
        failed = []

        for i, code in enumerate(stock_codes):
            if not self.validator.validate_stock_code(code):
                self.logger.warning(f"Invalid stock code: {code}, skipping...")
                continue

            # 检查缓存
            cache_path = self.cache_manager.get_cache_path(
                'market', code,
                start=start_date, k=k_type, adj=adjust_type
            )

            if use_cache:
                cached = self.cache_manager.load_cache(cache_path)
                if cached is not None:
                    results[code] = cached
                    if progress_callback:
                        progress_callback(i + 1, total)
                    continue

            # 下载新数据
            try:
                df = self._retry_request(
                    adata.stock.market.get_market,
                    stock_code=code,
                    start_date=start_date,
                    k_type=k_type,
                    adjust_type=adjust_type
                )

                if not df.empty:
                    results[code] = df
                    self.cache_manager.save_cache(df, cache_path)
                    self.logger.info(f"[{i+1}/{total}] Downloaded {code}")
                else:
                    failed.append(code)
                    self.logger.warning(f"[{i+1}/{total}] No data for {code}")

            except Exception as e:
                failed.append(code)
                self.logger.error(f"[{i+1}/{total}] Failed to download {code}: {e}")

            # 控制请求频率
            time.sleep(self.config.request_interval)

            if progress_callback:
                progress_callback(i + 1, total)

        # 汇总结果
        self.logger.info(f"Download complete: {len(results)}/{total} successful, {len(failed)} failed")

        if failed and self.config.verbose:
            self.logger.info(f"Failed codes: {failed[:10]}{'...' if len(failed) > 10 else ''}")

        return results

    def get_stock_market(
        self,
        stock_code: str,
        start_date: str,
        end_date: Optional[str] = None,
        k_type: int = 1,
        adjust_type: int = 1,
        use_cache: bool = True
    ) -> pd.DataFrame:
        """
        获取单个股票的行情数据

        Args:
            stock_code: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            k_type: K线类型
            adjust_type: 复权类型
            use_cache: 是否使用缓存

        Returns:
            行情数据 DataFrame
        """
        if not self.validator.validate_stock_code(stock_code):
            raise ValueError(f"Invalid stock code: {stock_code}")

        if not self.validator.validate_date(start_date):
            raise ValueError(f"Invalid start_date: {start_date}")

        # 检查缓存
        cache_path = self.cache_manager.get_cache_path(
            'market', stock_code,
            start=start_date, end=end_date or 'now', k=k_type, adj=adjust_type
        )

        if use_cache:
            cached = self.cache_manager.load_cache(cache_path)
            if cached is not None:
                return cached

        # 获取数据
        df = adata.stock.market.get_market(
            stock_code=stock_code,
            start_date=start_date,
            end_date=end_date,
            k_type=k_type,
            adjust_type=adjust_type
        )

        # 保存缓存
        if not df.empty:
            self.cache_manager.save_cache(df, cache_path)

        return df

    def get_realtime_quotes(self, stock_codes: List[str]) -> pd.DataFrame:
        """
        获取实时行情

        Args:
            stock_codes: 股票代码列表（建议不超过500个）

        Returns:
            实时行情 DataFrame
        """
        if len(stock_codes) > 500:
            self.logger.warning("Too many stock codes (>500), may cause issues")

        valid_codes = [c for c in stock_codes if self.validator.validate_stock_code(c)]

        if len(valid_codes) < len(stock_codes):
            self.logger.warning(f"Filtered out {len(stock_codes) - len(valid_codes)} invalid codes")

        return adata.stock.market.list_market_current(stock_codes=valid_codes)

    # ============ 概念板块工具 ============
    def get_all_concepts(self, source: str = "east") -> pd.DataFrame:
        """
        获取所有概念板块

        Args:
            source: 数据源 (ths/east)

        Returns:
            概念列表 DataFrame
        """
        cache_path = self.cache_manager.get_cache_path('all_concepts', source)

        # 检查缓存
        cached = self.cache_manager.load_cache(cache_path)
        if cached is not None:
            return cached

        # 获取数据
        if source == "ths":
            df = adata.stock.info.all_concept_code_ths()
        elif source == "east":
            df = adata.stock.info.all_concept_code_east()
        else:
            raise ValueError(f"Unsupported source: {source}")

        # 保存缓存
        self.cache_manager.save_cache(df, cache_path)

        return df

    def get_concept_stocks(self, concept_code: str, source: str = "east") -> pd.DataFrame:
        """
        获取概念板块的成分股

        Args:
            concept_code: 概念代码
            source: 数据源 (ths/east)

        Returns:
            成分股 DataFrame
        """
        cache_path = self.cache_manager.get_cache_path('concept_stocks', f"{source}_{concept_code}")

        # 检查缓存
        cached = self.cache_manager.load_cache(cache_path)
        if cached is not None:
            return cached

        # 获取数据
        if source == "ths":
            df = adata.stock.info.concept_constituent_ths(index_code=concept_code)
        elif source == "east":
            df = adata.stock.info.concept_constituent_east(concept_code=concept_code)
        else:
            raise ValueError(f"Unsupported source: {source}")

        # 保存缓存
        self.cache_manager.save_cache(df, cache_path)

        return df

    # ============ 资金流向工具 ============
    def get_capital_flow(self, stock_code: str, start_date: Optional[str] = None) -> pd.DataFrame:
        """
        获取个股资金流向

        Args:
            stock_code: 股票代码
            start_date: 开始日期（可选）

        Returns:
            资金流向 DataFrame
        """
        if start_date:
            return adata.stock.market.get_capital_flow(stock_code=stock_code, start_date=start_date)
        else:
            return adata.stock.market.get_capital_flow(stock_code=stock_code)

    def get_concept_capital_flow(self, days_type: int = 5) -> pd.DataFrame:
        """
        获取所有概念的资金流向

        Args:
            days_type: 天数类型 (1/5/10)

        Returns:
            概念资金流向 DataFrame
        """
        return adata.stock.market.all_capital_flow_east(days_type=days_type)

    # ============ 北向资金工具 ============
    def get_north_flow(self, start_date: Optional[str] = None) -> pd.DataFrame:
        """
        获取北向资金流向

        Args:
            start_date: 开始日期（可选）

        Returns:
            北向资金流向 DataFrame
        """
        if start_date:
            return adata.sentiment.north.north_flow(start_date=start_date)
        else:
            return adata.sentiment.north.north_flow()

    # ============ 财务数据工具 ============
    def get_finance_core(self, stock_code: str) -> pd.DataFrame:
        """
        获取核心财务数据

        Args:
            stock_code: 股票代码

        Returns:
            财务数据 DataFrame
        """
        return adata.stock.finance.get_core_index(stock_code=stock_code)

    # ============ 数据导出工具 ============
    def export_to_excel(
        self,
        data: Dict[str, pd.DataFrame],
        output_path: Path,
        sheet_prefix: str = "Sheet"
    ):
        """
        将数据导出到 Excel 文件

        Args:
            data: 数据字典，key 为名称，value 为 DataFrame
            output_path: 输出文件路径
            sheet_prefix: 工作表名称前缀
        """
        with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
            for i, (name, df) in enumerate(data.items()):
                sheet_name = f"{sheet_prefix}_{i+1}"[:31]  # Excel 限制31字符
                df.to_excel(writer, sheet_name=sheet_name, index=False)

        self.logger.info(f"Exported {len(data)} sheets to {output_path}")


# ============ 便捷函数 ============
def quick_download(
    stock_codes: List[str],
    start_date: str,
    config: Optional[AdataConfig] = None
) -> Dict[str, pd.DataFrame]:
    """
    快速下载多只股票行情

    Args:
        stock_codes: 股票代码列表
        start_date: 开始日期
        config: 配置（可选）

    Returns:
        股票行情数据字典
    """
    tools = AdataTools(config or Presets.fast())
    return tools.batch_download_market(stock_codes, start_date)


def get_stock_summary(stock_code: str) -> Dict[str, Any]:
    """
    获取股票摘要信息

    Args:
        stock_code: 股票代码

    Returns:
        包含各种信息的字典
    """
    tools = AdataTools()

    # 获取基本信息
    info = tools.get_stock_info(stock_code)

    # 获取最新行情
    quotes = tools.get_realtime_quotes([stock_code])

    # 获取资金流向
    flow = tools.get_capital_flow(stock_code)

    return {
        'info': info,
        'quote': quotes,
        'capital_flow': flow.tail(10) if not flow.empty else pd.DataFrame()
    }


# ============ 使用示例 ============
if __name__ == "__main__":
    # 创建工具实例
    tools = AdataTools()

    # 示例1: 获取所有股票代码
    print("=== 获取所有股票代码 ===")
    all_codes = tools.get_all_stock_codes()
    print(f"共 {len(all_codes)} 只股票")

    # 示例2: 批量下载行情
    print("\n=== 批量下载行情 ===")
    codes = ['600519', '000001', '000002']
    market_data = tools.batch_download_market(codes, '2023-01-01')
    for code, df in market_data.items():
        print(f"{code}: {len(df)} 条数据")

    # 示例3: 获取股票信息
    print("\n=== 获取股票信息 ===")
    info = tools.get_stock_info('600519')
    print(f"行业: {info['industry']}")

    # 示例4: 缓存管理
    print("\n=== 缓存信息 ===")
    cache_info = tools.cache_manager.get_cache_info()
    print(json.dumps(cache_info, indent=2, ensure_ascii=False))

    # 示例5: 获取概念资金流向
    print("\n=== 概念资金流向 ===")
    concept_flow = tools.get_concept_capital_flow(days_type=5)
    print(f"共 {len(concept_flow)} 个概念")
    print(concept_flow.head(3))
