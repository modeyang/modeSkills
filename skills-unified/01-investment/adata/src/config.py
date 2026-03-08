# coding:utf-8
"""
Adata 配置管理

集中管理 adata 相关的配置参数，包括缓存、网络请求、数据默认值等。
"""

import os
from pathlib import Path
from typing import Optional
from dataclasses import dataclass, field


@dataclass
class AdataConfig:
    """
    Adata 全局配置类

    使用方式:
        # 使用默认配置
        config = AdataConfig()

        # 自定义配置
        config = AdataConfig(
            cache_dir="./my_cache",
            request_interval=1.0,
            verbose=True
        )
    """

    # ============ 缓存配置 ============
    cache_dir: Path = field(default_factory=lambda: Path("./cache/adata"))
    """缓存目录路径"""

    cache_enabled: bool = True
    """是否启用缓存"""

    cache_expire_days: int = 7
    """缓存过期天数"""

    cache_format: str = "parquet"
    """缓存文件格式: parquet/csv/json"""

    # ============ 网络请求配置 ============
    request_interval: float = 0.5
    """请求间隔（秒），避免触发反爬限制"""

    max_retries: int = 3
    """最大重试次数"""

    timeout: int = 30
    """请求超时时间（秒）"""

    retry_delay: float = 2.0
    """重试延迟时间（秒）"""

    # ============ 数据默认值 ============
    default_k_type: int = 1
    """默认K线类型: 1=日, 2=周, 3=月, 5=5分钟, 15=15分钟, 30=30分钟, 60=60分钟"""

    default_adjust_type: int = 1
    """默认复权类型: 0=不复权, 1=前复权, 2=后复权"""

    default_start_date: str = "2020-01-01"
    """默认开始日期"""

    # ============ 输出配置 ============
    output_format: str = "parquet"
    """输出格式: parquet/csv/json/excel"""

    verbose: bool = True
    """是否显示详细日志"""

    show_progress: bool = True
    """是否显示进度条"""

    # ============ 数据验证配置 ============
    validate_data: bool = True
    """是否验证返回数据"""

    min_data_rows: int = 1
    """最小数据行数，少于则认为无效"""

    # ============ 批量操作配置 ============
    batch_size: int = 50
    """批量操作时的批次大小"""

    max_concurrent_requests: int = 5
    """最大并发请求数"""

    # ============ 特定数据源配置 ============
    prefer_concept_source: str = "east"
    """概念数据源偏好: ths(同花顺)/east(东方财富)/baidu"""

    use_index_code: bool = True
    """概念/指数查询时优先使用 index_code"""

    def __post_init__(self):
        """初始化后处理"""
        # 确保 cache_dir 是 Path 对象
        if isinstance(self.cache_dir, str):
            self.cache_dir = Path(self.cache_dir)

        # 创建缓存目录
        if self.cache_enabled:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

    def get_cache_path(self, data_type: str, identifier: str) -> Path:
        """
        获取缓存文件路径

        Args:
            data_type: 数据类型，如 'market', 'info', 'concept'
            identifier: 标识符，如股票代码、概念代码等

        Returns:
            缓存文件的完整路径
        """
        filename = f"{data_type}_{identifier}.{self.cache_format}"
        return self.cache_dir / filename

    def is_cache_valid(self, cache_path: Path) -> bool:
        """
        检查缓存是否有效

        Args:
            cache_path: 缓存文件路径

        Returns:
            True 如果缓存有效且未过期
        """
        if not cache_path.exists():
            return False

        if not self.cache_enabled:
            return False

        # 检查文件修改时间
        import time
        file_age = time.time() - cache_path.stat().st_mtime
        max_age = self.cache_expire_days * 24 * 3600

        return file_age < max_age


@dataclass
class MarketConfig:
    """
    行情数据获取配置

    用于批量获取市场行情时的配置
    """

    stock_codes: list = field(default_factory=list)
    """股票代码列表"""

    start_date: str = "2020-01-01"
    """开始日期"""

    end_date: Optional[str] = None
    """结束日期，None 表示至今"""

    k_type: int = 1
    """K线类型"""

    adjust_type: int = 1
    """复权类型"""

    use_cache: bool = True
    """是否使用缓存"""

    save_to_file: bool = False
    """是否保存到文件"""

    output_dir: Optional[Path] = None
    """输出目录"""

    def __post_init__(self):
        if isinstance(self.output_dir, str):
            self.output_dir = Path(self.output_dir)


@dataclass
class ConceptConfig:
    """
    概念板块配置
    """

    source: str = "east"
    """数据源: ths/east/baidu"""

    include_stock_list: bool = True
    """是否包含成分股"""

    days_type: int = 5
    """资金流向天数: 1/5/10"""

    limit: Optional[int] = None
    """返回数量限制"""


# ============ 全局配置实例 ============

# 默认配置实例
default_config = AdataConfig()

# 快速访问常用配置的快捷方式
class Config:
    """配置快捷访问类"""

    @staticmethod
    def get() -> AdataConfig:
        """获取默认配置"""
        return default_config

    @staticmethod
    def set(config: AdataConfig):
        """设置全局配置"""
        global default_config
        default_config = config

    @staticmethod
    def update(**kwargs):
        """更新配置参数"""
        global default_config
        from dataclasses import replace
        default_config = replace(default_config, **kwargs)


# 环境变量配置支持
def load_from_env():
    """
    从环境变量加载配置

    支持的环境变量:
    - ADATA_CACHE_DIR: 缓存目录
    - ADATA_CACHE_ENABLED: 是否启用缓存 (true/false)
    - ADATA_REQUEST_INTERVAL: 请求间隔（秒）
    - ADATA_VERBOSE: 是否显示详细日志 (true/false)
    - ADATA_OUTPUT_FORMAT: 输出格式
    """
    config = AdataConfig()

    if "ADATA_CACHE_DIR" in os.environ:
        config.cache_dir = Path(os.environ["ADATA_CACHE_DIR"])

    if "ADATA_CACHE_ENABLED" in os.environ:
        config.cache_enabled = os.environ["ADATA_CACHE_ENABLED"].lower() == "true"

    if "ADATA_REQUEST_INTERVAL" in os.environ:
        config.request_interval = float(os.environ["ADATA_REQUEST_INTERVAL"])

    if "ADATA_VERBOSE" in os.environ:
        config.verbose = os.environ["ADATA_VERBOSE"].lower() == "true"

    if "ADATA_OUTPUT_FORMAT" in os.environ:
        config.output_format = os.environ["ADATA_OUTPUT_FORMAT"]

    return config


# 预设配置
class Presets:
    """预设配置"""

    @staticmethod
    def fast() -> AdataConfig:
        """快速配置：禁用缓存，短间隔，高并发"""
        return AdataConfig(
            cache_enabled=False,
            request_interval=0.2,
            max_concurrent_requests=10,
            verbose=False
        )

    @staticmethod
    def conservative() -> AdataConfig:
        """保守配置：长间隔，低并发，启用缓存"""
        return AdataConfig(
            request_interval=1.0,
            max_concurrent_requests=2,
            cache_enabled=True,
            cache_expire_days=30,
            verbose=True
        )

    @staticmethod
    def development() -> AdataConfig:
        """开发配置：详细日志，短缓存时间"""
        return AdataConfig(
            verbose=True,
            show_progress=True,
            cache_expire_days=1,
            request_interval=0.3
        )


# 使用示例
if __name__ == "__main__":
    # 使用默认配置
    config1 = Config.get()
    print(f"默认缓存目录: {config1.cache_dir}")

    # 更新配置
    Config.update(request_interval=1.0, verbose=False)
    config2 = Config.get()
    print(f"更新后请求间隔: {config2.request_interval}")

    # 使用预设配置
    fast_config = Presets.fast()
    print(f"快速配置 - 请求间隔: {fast_config.request_interval}")

    # 从环境变量加载
    env_config = load_from_env()
    print(f"环境变量配置: {env_config}")
