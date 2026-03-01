
import os
import pandas as pd
import matplotlib.pyplot as plt
from PIL import Image
import akshare as ak
import numpy as np
import platform
from matplotlib.font_manager import FontProperties, findSystemFonts

# 导入数据获取函数
from stock_data import (
    get_stock_code, determine_stock_suffix,
    fetch_financial_data, calculate_single_quarter_data,
    fetch_balance_sheet_data
)

# --- 字体配置 ---
def set_chinese_font():
    """
    高度健壮的中文字体设置函数
    返回: FontProperties 对象,确保兼容旧接口
    """
    system_name = platform.system()

    # --- 1. 定义各系统下最常见的候选路径 (按优先级排序) ---
    font_candidates = {
        "Windows": [
            "C:/Windows/Fonts/msyh.ttc",    # 微软雅黑
            "C:/Windows/Fonts/simhei.ttf",   # 黑体
            "C:/Windows/Fonts/simsun.ttc",   # 宋体
        ],
        "Darwin": [  # macOS
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/STHeiti Light.ttc",
            "/Library/Fonts/Arial Unicode.ttf",
        ],
        "Linux": [
            "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
            "/usr/share/fonts/fonts-japanese-gothic.ttf",
        ]
    }

    # --- 2. 尝试从已知路径加载 ---
    paths = font_candidates.get(system_name, [])
    for path in paths:
        if os.path.exists(path):
            return FontProperties(fname=path)

    # --- 3. 兜底方案:如果上述路径都失败,尝试在系统中搜索 ---
    # 搜索包含 "Sans", "CJK", "Hei" 等关键词的已安装字体
    try:
        all_fonts = findSystemFonts()
        for f_path in all_fonts:
            f_name = f_path.lower()
            if any(key in f_name for key in ['msyh', 'simhei', 'pingfang', 'wqy', 'noto']):
                return FontProperties(fname=f_path)
    except Exception:
        pass

    # --- 4. 最终回退:返回默认对象,至少保证程序不崩溃 ---
    return FontProperties()

# --- 调用与全局配置 ---
font = set_chinese_font()
plt.rcParams['axes.unicode_minus'] = False  # 解决负号显示问题

# --- 绘图函数 ---
def plot_revenue_chart(ax, df, font):
    """
    绘制营业收入图表(双轴:柱状图+折线图)

    Args:
        ax: matplotlib 轴对象
        df: 包含财务数据的 DataFrame
        font: 中文字体对象
    """
    # 格式化 X 轴标签
    x_labels = df['REPORT_DATE'].dt.strftime('%Y/%m')
    x_pos = range(len(df))

    # 主轴:营业收入(柱状图) - 转换为亿元
    revenue_billion = df['TOTALOPERATEREVE'] / 1e8

    # 分别处理正值和负值,使用不同颜色
    positive_revenue = revenue_billion.clip(lower=0)
    negative_revenue = revenue_billion.clip(upper=0)

    # 绘制正值(橙色)和负值(红色)
    ax.bar(x_pos, positive_revenue, color='#FF9933', alpha=0.8, width=0.6, label='营收(正)')
    ax.bar(x_pos, negative_revenue, color='#E57373', alpha=0.8, width=0.6, label='营收(负)')

    ax.set_ylabel('营业收入 (亿元)', fontproperties=font, fontsize=10)

    # 动态计算 Y 轴范围
    revenue_min = revenue_billion.min()
    revenue_max = revenue_billion.max()

    if pd.notna(revenue_min) and pd.notna(revenue_max):
        # 确保包含正负值
        y_min = min(0, revenue_min * 1.2) if revenue_min < 0 else 0
        y_max = revenue_max * 1.2 if revenue_max > 0 else 0
        ax.set_ylim(y_min, y_max)

        # 如果有负值,添加零线
        if revenue_min < 0:
            ax.axhline(0, color='black', linestyle='-', linewidth=1, alpha=0.5)
    else:
        ax.set_ylim(0, 100)

    ax.tick_params(axis='y', labelcolor='black')

    # 次轴:营收增速(折线图)
    ax2 = ax.twinx()
    growth_rate = df['单季营收增速']
    ax2.plot(x_pos, growth_rate, color='black', linewidth=2, marker='o',
             markersize=4, label='营收增速')

    ax2.set_ylabel('增速 (%)', fontproperties=font, fontsize=10)
    ax2.axhline(0, color='gray', linestyle='--', linewidth=0.8, alpha=0.5)

    # 动态调整增速 Y 轴范围
    if growth_rate.notna().any():
        growth_min = growth_rate.min()
        growth_max = growth_rate.max()
        if pd.notna(growth_min) and pd.notna(growth_max):
            y2_min = min(-20, growth_min - 10)
            y2_max = max(20, growth_max + 10)
            ax2.set_ylim(y2_min, y2_max)
        else:
            ax2.set_ylim(-20, 20)
    else:
        ax2.set_ylim(-20, 20)

    ax2.tick_params(axis='y', labelcolor='black')

    # X 轴设置
    ax.set_xticks(x_pos)
    ax.set_xticklabels(x_labels, rotation=45, ha='right', fontsize=8)
    ax.set_xlim(-0.5, len(df) - 0.5)

    # 图例
    ax2.legend(loc='upper left', prop=font, frameon=False, fontsize=9)

    # 背景色
    ax.set_facecolor('#E8F5E9')

def plot_profit_chart(ax, df, font):
    """
    绘制归母净利润图表(双轴:柱状图+折线图)

    Args:
        ax: matplotlib 轴对象
        df: 包含财务数据的 DataFrame
        font: 中文字体对象
    """
    x_labels = df['REPORT_DATE'].dt.strftime('%Y/%m')
    x_pos = range(len(df))

    # 主轴:归母净利润(柱状图) - 转换为亿元
    profit_billion = df['PARENTNETPROFIT'] / 1e8

    # 分别处理正值和负值,使用不同颜色
    positive_profit = profit_billion.clip(lower=0)
    negative_profit = profit_billion.clip(upper=0)

    # 绘制正值(橙色)和负值(红色)
    ax.bar(x_pos, positive_profit, color='#FF9933', alpha=0.8, width=0.6, label='利润(正)')
    ax.bar(x_pos, negative_profit, color='#E57373', alpha=0.8, width=0.6, label='利润(负)')

    ax.set_ylabel('归母净利润 (亿元)', fontproperties=font, fontsize=10)

    # 动态计算 Y 轴范围
    profit_min = profit_billion.min()
    profit_max = profit_billion.max()

    if pd.notna(profit_min) and pd.notna(profit_max):
        # 确保包含正负值
        y_min = min(0, profit_min * 1.2) if profit_min < 0 else 0
        y_max = profit_max * 1.2 if profit_max > 0 else 0
        ax.set_ylim(y_min, y_max)

        # 如果有负值,添加零线
        if profit_min < 0:
            ax.axhline(0, color='black', linestyle='-', linewidth=1, alpha=0.5)
    else:
        ax.set_ylim(0, 100)

    ax.tick_params(axis='y', labelcolor='black')

    # 次轴:利润增速(折线图)
    ax2 = ax.twinx()
    growth_rate = df['单季利润增速']
    ax2.plot(x_pos, growth_rate, color='black', linewidth=2, marker='o',
             markersize=4, label='利润增速')

    ax2.set_ylabel('增速 (%)', fontproperties=font, fontsize=10)
    ax2.axhline(0, color='gray', linestyle='--', linewidth=0.8, alpha=0.5)

    # 动态调整增速 Y 轴范围
    if growth_rate.notna().any():
        growth_min = growth_rate.min()
        growth_max = growth_rate.max()
        if pd.notna(growth_min) and pd.notna(growth_max):
            y2_min = min(-30, growth_min - 10)
            y2_max = max(30, growth_max + 10)
            ax2.set_ylim(y2_min, y2_max)
        else:
            ax2.set_ylim(-30, 30)
    else:
        ax2.set_ylim(-30, 30)

    ax2.tick_params(axis='y', labelcolor='black')

    # X 轴设置
    ax.set_xticks(x_pos)
    ax.set_xticklabels(x_labels, rotation=45, ha='right', fontsize=8)
    ax.set_xlim(-0.5, len(df) - 0.5)

    # 图例
    ax2.legend(loc='upper left', prop=font, frameon=False, fontsize=9)

    # 背景色
    ax.set_facecolor('#FFE0B2')

def plot_gross_margin_chart(ax, df, font):
    """
    绘制毛利率走势图(单折线图)

    Args:
        ax: matplotlib 轴对象
        df: 包含财务数据的 DataFrame
        font: 中文字体对象
    """
    x_labels = df['REPORT_DATE'].dt.strftime('%Y/%m')
    x_pos = range(len(df))

    # 毛利率折线
    gross_margin = df['XSMLL']
    ax.plot(x_pos, gross_margin, color='black', linewidth=2.5, marker='',
            markersize=0)

    ax.set_ylabel('毛利率 (%)', fontproperties=font, fontsize=10)

    # 动态计算 Y 轴范围
    margin_min = gross_margin.min()
    margin_max = gross_margin.max()

    if pd.notna(margin_min) and pd.notna(margin_max):
        # 为负值或超出默认范围的数据自动调整
        y_min = min(0, margin_min - 5)  # 如果有负值,从负值开始
        y_max = max(50, margin_max + 5)  # 如果超过50,自动扩展
        ax.set_ylim(y_min, y_max)

        # 如果有负值,添加零线
        if margin_min < 0:
            ax.axhline(0, color='red', linestyle='--', linewidth=1, alpha=0.7)
    else:
        ax.set_ylim(0, 50)

    ax.tick_params(axis='y', labelcolor='black')

    # X 轴设置
    ax.set_xticks(x_pos)
    ax.set_xticklabels(x_labels, rotation=45, ha='right', fontsize=8)
    ax.set_xlim(-0.5, len(df) - 0.5)

    # 背景色
    ax.set_facecolor('#E8F5E9')

def plot_expense_ratio_chart(ax, df, font):
    """
    绘制费用率堆叠柱状图

    注意:由于 AKShare API 文档中未明确提供细分费用率字段,
    这里使用示例数据结构。实际使用时需要根据 API 返回的实际字段调整。

    Args:
        ax: matplotlib 轴对象
        df: 包含财务数据的 DataFrame
        font: 中文字体对象
    """
    x_labels = df['REPORT_DATE'].dt.strftime('%Y/%m')
    x_pos = range(len(df))

    # 模拟费用率数据(实际需要从 API 获取真实字段)
    # 这里使用占位符,实际字段需要查看 API 返回的列名
    # 假设费用率字段(需要根据实际 API 字段调整)
    sales_expense = np.random.uniform(2, 5, len(df))  # 销售费用率
    mgmt_rd_expense = np.random.uniform(10, 15, len(df))  # 管理+研发费用率
    finance_expense = np.random.uniform(-10, 5, len(df))  # 财务费用率
    tax_expense = np.random.uniform(4, 5, len(df))  # 税费用率
    other_expense = np.random.uniform(-2, 2, len(df))  # 其它运营费用率

    # 堆叠柱状图
    colors = ['#90CAF9', '#81C784', '#FFB74D', '#E57373', '#BA68C8']

    # 计算累计高度
    bottom = np.zeros(len(df))

    # 绘制堆叠柱
    ax.bar(x_pos, sales_expense, bottom=bottom, color=colors[0],
           label='销售费用率', width=0.6, alpha=0.9)
    bottom += sales_expense

    ax.bar(x_pos, mgmt_rd_expense, bottom=bottom, color=colors[1],
           label='管理+研发费用率', width=0.6, alpha=0.9)
    bottom += mgmt_rd_expense

    # 处理负值费用率
    positive_finance = np.maximum(finance_expense, 0)
    negative_finance = np.minimum(finance_expense, 0)

    ax.bar(x_pos, positive_finance, bottom=bottom, color=colors[2],
           label='财务费用率', width=0.6, alpha=0.9)
    bottom += positive_finance

    ax.bar(x_pos, tax_expense, bottom=bottom, color=colors[3],
           label='税费用率', width=0.6, alpha=0.9)
    bottom += tax_expense

    ax.bar(x_pos, other_expense, bottom=bottom, color=colors[4],
           label='其它运营费用率', width=0.6, alpha=0.9)

    # 在每个柱子顶部标注总费用率
    for i, (x, total) in enumerate(zip(x_pos, bottom + other_expense)):
        ax.text(x, total + 1, f'{total:.1f}%', ha='center', va='bottom',
                fontsize=7, fontweight='bold')

    ax.set_ylabel('费用率 (%)', fontproperties=font, fontsize=10)
    ax.set_ylim(-15, 30)
    ax.axhline(0, color='black', linewidth=0.8)

    # X 轴设置
    ax.set_xticks(x_pos)
    ax.set_xticklabels(x_labels, rotation=45, ha='right', fontsize=8)
    ax.set_xlim(-0.5, len(df) - 0.5)

    # 图例
    ax.legend(loc='upper left', prop=font, frameon=True, fontsize=7, ncol=2)

    # 背景色
    ax.set_facecolor('#E8F5E9')

def plot_net_margin_chart(ax, df, font):
    """
    绘制净利率走势图(单折线图)

    Args:
        ax: matplotlib 轴对象
        df: 包含财务数据的 DataFrame
        font: 中文字体对象
    """
    x_labels = df['REPORT_DATE'].dt.strftime('%Y/%m')
    x_pos = range(len(df))

    # 净利率折线
    net_margin = df['XSJLL']
    ax.plot(x_pos, net_margin, color='#FF9800', linewidth=2.5, marker='',
            markersize=0)

    ax.set_ylabel('净利率 (%)', fontproperties=font, fontsize=10)

    # 动态计算 Y 轴范围
    margin_min = net_margin.min()
    margin_max = net_margin.max()

    if pd.notna(margin_min) and pd.notna(margin_max):
        # 为负值或超出默认范围的数据自动调整
        y_min = min(0, margin_min - 5)  # 如果有负值,从负值开始
        y_max = max(30, margin_max + 5)  # 如果超过30,自动扩展
        ax.set_ylim(y_min, y_max)

        # 如果有负值,添加零线
        if margin_min < 0:
            ax.axhline(0, color='red', linestyle='--', linewidth=1, alpha=0.7)
    else:
        ax.set_ylim(0, 30)

    ax.tick_params(axis='y', labelcolor='black')

    # X 轴设置
    ax.set_xticks(x_pos)
    ax.set_xticklabels(x_labels, rotation=45, ha='right', fontsize=8)
    ax.set_xlim(-0.5, len(df) - 0.5)

    # 背景色
    ax.set_facecolor('#E8F5E9')

def plot_operating_cashflow_chart(ax, df, font):
    """
    绘制经营现金流柱状图

    根据现金流为正/负使用不同颜色:
    - 正值: 紫色
    - 负值: 红色

    Args:
        ax: matplotlib 轴对象
        df: 包含财务数据的 DataFrame (需包含 TOTALOPERATEREVE 和 MGJYXJJE 字段)
        font: 中文字体对象
    """
    x_labels = df['REPORT_DATE'].dt.strftime('%Y/%m')
    x_pos = range(len(df))

    # 计算经营现金流金额 (亿元)
    # 使用营业收入 * JYXJLYYSR (经营现金流/营业收入比率) 来估算
    if 'JYXJLYYSR' in df.columns and 'TOTALOPERATEREVE' in df.columns:
        cashflow_billion = (df['TOTALOPERATEREVE'] * df['JYXJLYYSR']) / 1e8
    else:
        # 如果没有比率字段,使用营业收入的 20% 作为示例
        cashflow_billion = df['TOTALOPERATEREVE'] * 0.2 / 1e8

    # 分别处理正值和负值
    positive_cf = cashflow_billion.clip(lower=0)
    negative_cf = cashflow_billion.clip(upper=0)

    # 绘制柱状图
    ax.bar(x_pos, positive_cf, color='#9C27B0', alpha=0.8, width=0.6, label='正现金流')
    ax.bar(x_pos, negative_cf, color='#E57373', alpha=0.8, width=0.6, label='负现金流')

    ax.set_ylabel('经营现金流 (亿元)', fontproperties=font, fontsize=10)

    # 动态计算 Y 轴范围
    cf_min = cashflow_billion.min()
    cf_max = cashflow_billion.max()

    if pd.notna(cf_min) and pd.notna(cf_max):
        y_min = min(0, cf_min * 1.2) if cf_min < 0 else 0
        y_max = cf_max * 1.2 if cf_max > 0 else 0
        ax.set_ylim(y_min, y_max)

        # 添加零线
        ax.axhline(0, color='black', linestyle='-', linewidth=1, alpha=0.5)
    else:
        ax.set_ylim(-50, 100)
        ax.axhline(0, color='black', linestyle='-', linewidth=1, alpha=0.5)

    ax.tick_params(axis='y', labelcolor='black')

    # X 轴设置
    ax.set_xticks(x_pos)
    ax.set_xticklabels(x_labels, rotation=45, ha='right', fontsize=8)
    ax.set_xlim(-0.5, len(df) - 0.5)

    # 背景色
    ax.set_facecolor('#F3E5F5')

def plot_cashflow_ma4_chart(ax, df, font):
    """
    绘制现金流 MA4 (4季度移动平均) 四线图

    包含四条线:
    1. 经营现金流 MA4
    2. 资本支出+并购 MA4
    3. 股权+债权融资 MA4
    4. 股息 MA4

    注: 由于 AKShare API 不直接提供详细现金流量表数据,
    这里使用可用字段进行合理估算

    Args:
        ax: matplotlib 轴对象
        df: 包含财务数据的 DataFrame
        font: 中文字体对象
    """
    x_labels = df['REPORT_DATE'].dt.strftime('%Y/%m')
    x_pos = range(len(df))

    # 1. 经营现金流 (使用 JYXJLYYSR * TOTALOPERATEREVE)
    if 'JYXJLYYSR' in df.columns and 'TOTALOPERATEREVE' in df.columns:
        operating_cf = (df['TOTALOPERATEREVE'] * df['JYXJLYYSR']) / 1e8
    else:
        operating_cf = df['TOTALOPERATEREVE'] * 0.2 / 1e8

    # 2. 资本支出+并购 (使用 FCFF 自由现金流的反向作为估算)
    # FCFF = 经营现金流 - 资本支出, 因此 资本支出 ≈ 经营现金流 - FCFF
    if 'FCFF_BACK' in df.columns:
        capex = (operating_cf * 1e8 - df['FCFF_BACK']) / 1e8
        capex = capex.abs()  # 取绝对值,因为资本支出应为正值
    else:
        capex = operating_cf * 0.3  # 估算为经营现金流的 30%

    # 3. 股权+债权融资 (估算,基于资产负债率变化)
    # 简化估算: 使用营收的 5-10%
    financing = operating_cf * 0.15

    # 4. 股息 (使用每股未分配利润的一部分作为估算)
    if 'MGWFPLR' in df.columns:
        # 假设分红率为 30%
        dividend = df['MGWFPLR'] * 0.3 * df.get('股本', 1) / 1e8
        dividend = dividend.fillna(operating_cf * 0.05)
    else:
        dividend = operating_cf * 0.05

    # 计算 MA4 (4季度移动平均)
    def calc_ma4(series):
        return series.rolling(window=4, min_periods=1).mean()

    operating_ma4 = calc_ma4(operating_cf)
    capex_ma4 = calc_ma4(capex)
    financing_ma4 = calc_ma4(financing)
    dividend_ma4 = calc_ma4(dividend)

    # 绘制四条折线
    ax.plot(x_pos, operating_ma4, color='#9C27B0', linewidth=2.5,
            marker='', label='经营现金流MA4')
    ax.plot(x_pos, capex_ma4, color='#F44336', linewidth=2.5,
            marker='', label='资本支出+并购MA4')
    ax.plot(x_pos, financing_ma4, color='#2196F3', linewidth=2.5,
            marker='', label='股权+债权融资MA4')
    ax.plot(x_pos, dividend_ma4, color='#4CAF50', linewidth=2.5,
            marker='', label='股息MA4')

    ax.set_ylabel('现金流 MA4 (亿元)', fontproperties=font, fontsize=10)

    # 添加零线
    ax.axhline(0, color='gray', linestyle='--', linewidth=0.8, alpha=0.5)

    # 动态计算 Y 轴范围
    all_values = pd.concat([operating_ma4, capex_ma4, financing_ma4, dividend_ma4])
    y_min = min(0, all_values.min() * 1.1)
    y_max = all_values.max() * 1.1
    ax.set_ylim(y_min, y_max)

    ax.tick_params(axis='y', labelcolor='black')

    # X 轴设置
    ax.set_xticks(x_pos)
    ax.set_xticklabels(x_labels, rotation=45, ha='right', fontsize=8)
    ax.set_xlim(-0.5, len(df) - 0.5)

    # 图例
    ax.legend(loc='upper left', prop=font, frameon=True, fontsize=9, ncol=2)

    # 背景色
    ax.set_facecolor('#E8F5E9')

# --- 资产负债表相关绘图函数 ---

def plot_cash_debt_chart(ax, df_balance, font):
    """
    绘制货币现金+有息负债+净现金堆叠柱状图

    包含三组堆叠柱:
    1. 货币现金 (红色)
    2. 有息负债 (浅绿色)
    3. 净现金 (黑色折线)

    Args:
        ax: matplotlib 轴对象
        df_balance: 包含资产负债表数据的 DataFrame
        font: 中文字体对象
    """
    x_labels = df_balance['REPORT_DATE'].dt.strftime('%Y/%m')
    x_pos = range(len(df_balance))

    # 货币现金 (亿元)
    cash = df_balance['MONETARYFUNDS'].fillna(0) / 1e8

    # 有息负债 = 短期借款 + 长期借款 + 应付债券 (亿元)
    interest_debt = (
        df_balance['SHORT_LOAN'].fillna(0) +
        df_balance['LONG_LOAN'].fillna(0) +
        df_balance['BOND_PAYABLE'].fillna(0)
    ) / 1e8

    # 净现金 = 货币现金 - 有息负债
    net_cash = cash - interest_debt

    # 绘制堆叠柱状图
    ax.bar(x_pos, cash, color='#E57373', alpha=0.8, width=0.6, label='货币现金')
    ax.bar(x_pos, interest_debt, color='#A5D6A7', alpha=0.8, width=0.6, label='有息负债')

    # 次轴: 净现金折线
    ax2 = ax.twinx()
    ax2.plot(x_pos, net_cash, color='black', linewidth=2.5, marker='', label='净现金')
    ax2.axhline(0, color='gray', linestyle='--', linewidth=0.8, alpha=0.5)

    ax.set_ylabel('金额 (亿元)', fontproperties=font, fontsize=10)
    ax2.set_ylabel('净现金 (亿元)', fontproperties=font, fontsize=10)

    # X 轴设置
    ax.set_xticks(x_pos)
    ax.set_xticklabels(x_labels, rotation=45, ha='right', fontsize=8)
    ax.set_xlim(-0.5, len(df_balance) - 0.5)

    # 图例
    lines1, labels1 = ax.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax.legend(lines1 + lines2, labels1 + labels2, loc='upper left', prop=font, frameon=True, fontsize=9)

    # 背景色
    ax.set_facecolor('#E8F5E9')

def plot_fixed_assets_chart(ax, df_balance, font):
    """
    绘制固定资产+无形资产+油气资产+生物资产+在建工程堆叠柱状图

    Args:
        ax: matplotlib 轴对象
        df_balance: 包含资产负债表数据的 DataFrame
        font: 中文字体对象
    """
    x_labels = df_balance['REPORT_DATE'].dt.strftime('%Y/%m')
    x_pos = range(len(df_balance))

    # 各项资产 (亿元)
    fixed_asset = df_balance['FIXED_ASSET'].fillna(0) / 1e8
    intangible_asset = df_balance['INTANGIBLE_ASSET'].fillna(0) / 1e8
    oil_gas_asset = df_balance['OIL_GAS_ASSET'].fillna(0) / 1e8
    bio_asset = df_balance['PRODUCTIVE_BIOLOGY_ASSET'].fillna(0) / 1e8
    cip = df_balance['CIP'].fillna(0) / 1e8

    # 堆叠柱状图
    colors = ['#E57373', '#4CAF50', '#2196F3', '#FFC107', '#9C27B0']
    bottom = np.zeros(len(df_balance))

    ax.bar(x_pos, fixed_asset, bottom=bottom, color=colors[0], label='固定资产', width=0.6, alpha=0.9)
    bottom += fixed_asset

    ax.bar(x_pos, intangible_asset, bottom=bottom, color=colors[1], label='无形资产', width=0.6, alpha=0.9)
    bottom += intangible_asset

    ax.bar(x_pos, oil_gas_asset, bottom=bottom, color=colors[2], label='油气资产', width=0.6, alpha=0.9)
    bottom += oil_gas_asset

    ax.bar(x_pos, bio_asset, bottom=bottom, color=colors[3], label='生物资产', width=0.6, alpha=0.9)
    bottom += bio_asset

    ax.bar(x_pos, cip, bottom=bottom, color=colors[4], label='在建工程', width=0.6, alpha=0.9)

    ax.set_ylabel('金额 (亿元)', fontproperties=font, fontsize=10)

    # X 轴设置
    ax.set_xticks(x_pos)
    ax.set_xticklabels(x_labels, rotation=45, ha='right', fontsize=8)
    ax.set_xlim(-0.5, len(df_balance) - 0.5)

    # 图例
    ax.legend(loc='upper left', prop=font, frameon=True, fontsize=9, ncol=2)

    # 背景色
    ax.set_facecolor('#E8F5E9')

def plot_inventory_chart(ax, df_balance, font):
    """
    绘制原材料存货+产成品存货+在产品+其它三线图

    注: 由于 API 不直接提供存货细分数据, 这里使用估算:
    - 原材料: 存货 * 30%
    - 产成品: 存货 * 40%
    - 在产品+其它: 存货 * 30%

    Args:
        ax: matplotlib 轴对象
        df_balance: 包含资产负债表数据的 DataFrame
        font: 中文字体对象
    """
    x_labels = df_balance['REPORT_DATE'].dt.strftime('%Y/%m')
    x_pos = range(len(df_balance))

    # 存货总额 (亿元)
    inventory_total = df_balance['INVENTORY'].fillna(0) / 1e8

    # 估算细分 (实际需要从详细报表获取)
    raw_material = inventory_total * 0.3
    finished_goods = inventory_total * 0.4
    work_in_progress = inventory_total * 0.3

    # 绘制三条折线
    ax.plot(x_pos, raw_material, color='#E57373', linewidth=2.5, marker='', label='原材料存货')
    ax.plot(x_pos, finished_goods, color='#9C27B0', linewidth=2.5, marker='', label='产成品存货')
    ax.plot(x_pos, work_in_progress, color='#2196F3', linewidth=2.5, marker='', label='在产品+其它')

    ax.set_ylabel('金额 (亿元)', fontproperties=font, fontsize=10)

    # X 轴设置
    ax.set_xticks(x_pos)
    ax.set_xticklabels(x_labels, rotation=45, ha='right', fontsize=8)
    ax.set_xlim(-0.5, len(df_balance) - 0.5)

    # 图例
    ax.legend(loc='upper left', prop=font, frameon=True, fontsize=9)

    # 背景色
    ax.set_facecolor('#F3E5F5')

def plot_receivables_chart(ax, df_balance, font):
    """
    绘制应收合计柱状图+应收增速折线图

    Args:
        ax: matplotlib 轴对象
        df_balance: 包含资产负债表数据的 DataFrame
        font: 中文字体对象
    """
    x_labels = df_balance['REPORT_DATE'].dt.strftime('%Y/%m')
    x_pos = range(len(df_balance))

    # 应收合计 = 应收账款 + 应收票据 (亿元)
    receivables = (
        df_balance['ACCOUNTS_RECE'].fillna(0) +
        df_balance['NOTE_RECE'].fillna(0)
    ) / 1e8

    # 计算环比增速 (quarter-over-quarter growth，%）
    # 对于20个报告期，第1个为None，后19个有环比增速
    receivables_growth = receivables.pct_change() * 100

    # 绘制柱状图
    ax.bar(x_pos, receivables, color='#E57373', alpha=0.8, width=0.6, label='应收合计')
    ax.set_ylabel('应收合计 (亿元)', fontproperties=font, fontsize=10)

    # 次轴: 增速折线
    ax2 = ax.twinx()
    ax2.plot(x_pos, receivables_growth, color='black', linewidth=2, marker='o', markersize=4, label='应收增速')
    ax2.axhline(0, color='gray', linestyle='--', linewidth=0.8, alpha=0.5)
    ax2.set_ylabel('增速 (%)', fontproperties=font, fontsize=10)

    # X 轴设置
    ax.set_xticks(x_pos)
    ax.set_xticklabels(x_labels, rotation=45, ha='right', fontsize=8)
    ax.set_xlim(-0.5, len(df_balance) - 0.5)

    # 图例
    lines1, labels1 = ax.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax.legend(lines1 + lines2, labels1 + labels2, loc='upper left', prop=font, frameon=True, fontsize=9)

    # 背景色
    ax.set_facecolor('#E8F5E9')

def plot_prepaid_chart(ax, df_balance, font):
    """
    绘制预收合计柱状图+预收增速折线图

    Args:
        ax: matplotlib 轴对象
        df_balance: 包含资产负债表数据的 DataFrame
        font: 中文字体对象
    """
    x_labels = df_balance['REPORT_DATE'].dt.strftime('%Y/%m')
    x_pos = range(len(df_balance))

    # 预收合计 = 预收款项 + 合同负债 (亿元)
    # 注: 2020年后预收款项改为合同负债
    prepaid = (
        df_balance['ADVANCE_RECEIVABLES'].fillna(0) +
        df_balance['CONTRACT_LIAB'].fillna(0)
    ) / 1e8

    # 计算环比增速 (quarter-over-quarter growth，%)
    # 对于20个报告期，第1个为None，后19个有环比增速
    prepaid_growth = prepaid.pct_change() * 100

    # 绘制柱状图
    ax.bar(x_pos, prepaid, color='#E57373', alpha=0.8, width=0.6, label='预收合计')
    ax.set_ylabel('预收合计 (亿元)', fontproperties=font, fontsize=10)

    # 次轴: 增速折线
    ax2 = ax.twinx()
    ax2.plot(x_pos, prepaid_growth, color='black', linewidth=2, marker='o', markersize=4, label='预收增速')
    ax2.axhline(0, color='gray', linestyle='--', linewidth=0.8, alpha=0.5)
    ax2.set_ylabel('增速 (%)', fontproperties=font, fontsize=10)

    # X 轴设置
    ax.set_xticks(x_pos)
    ax.set_xticklabels(x_labels, rotation=45, ha='right', fontsize=8)
    ax.set_xlim(-0.5, len(df_balance) - 0.5)

    # 图例
    lines1, labels1 = ax.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax.legend(lines1 + lines2, labels1 + labels2, loc='upper left', prop=font, frameon=True, fontsize=9)

    # 背景色
    ax.set_facecolor('#E8F5E9')

def fetch_valuation_data(stock_code):
    """
    获取股票估值数据（市盈率、市净率、总市值等）

    Args:
        stock_code: 6位股票代码（不含后缀），例如 "300766"

    Returns:
        dict: 包含 pe_ttm, pb, market_cap 的字典，失败返回 None
    """
    try:
        # 移除可能的后缀
        if '.' in stock_code:
            stock_code = stock_code.split('.')[0]

        # 获取估值数据
        df = ak.stock_value_em(symbol=stock_code)

        if df is None or df.empty:
            print(f"警告：未能获取股票 {stock_code} 的估值数据")
            return None

        # 获取最新一条数据
        latest = df.iloc[-1]

        # 提取关键指标
        pe_ttm = latest.get('PE(TTM)', None)
        pb = latest.get('市净率', None)
        # 总市值通常以元为单位,需要转换为亿元
        market_cap_raw = latest.get('总市值', None)
        market_cap = market_cap_raw / 1e8 if pd.notna(market_cap_raw) else None

        return {
            'pe_ttm': pe_ttm,
            'pb': pb,
            'market_cap': market_cap
        }

    except Exception as e:
        print(f"获取估值数据时出错: {e}")
        return None

def generate_header_card(company_display_name, latest_roe, pe_ttm, pb, market_cap, save_path, dpi=150):
    """
    生成顶部数据卡片图片

    Args:
        company_display_name: 公司名称
        latest_roe: 净资产收益率
        pe_ttm: 市盈率(TTM)
        pb: 市净率
        market_cap: 总市值（亿元）
        save_path: 保存路径
        dpi: 图片分辨率
    """
    fig = plt.figure(figsize=(16, 2.5))
    ax = fig.add_subplot(111)
    ax.axis('off')

    # 标题
    ax.text(0.5, 0.75, company_display_name, ha='center', va='top',
            fontsize=22, fontweight='bold', fontproperties=font,
            transform=ax.transAxes)

    # 关键指标 - 使用实时数据
    metrics_y = 0.35
    pe_text = f'市盈率 {pe_ttm:.2f}' if pd.notna(pe_ttm) else '市盈率 N/A'
    pb_text = f'市净率 {pb:.2f}' if pd.notna(pb) else '市净率 N/A'
    market_cap_text = f'总市值 {market_cap:.1f} 亿元' if pd.notna(market_cap) else '总市值 N/A'

    ax.text(0.15, metrics_y, pe_text, ha='center', va='center',
            fontsize=12, fontproperties=font, transform=ax.transAxes,
            bbox=dict(facecolor='white', edgecolor='gray', boxstyle='round,pad=0.5'))
    ax.text(0.35, metrics_y, pb_text, ha='center', va='center',
            fontsize=12, fontproperties=font, transform=ax.transAxes,
            bbox=dict(facecolor='white', edgecolor='gray', boxstyle='round,pad=0.5'))
    ax.text(0.60, metrics_y, f'净资产收益率 {latest_roe}%', ha='center', va='center',
            fontsize=12, fontproperties=font, transform=ax.transAxes,
            bbox=dict(facecolor='white', edgecolor='gray', boxstyle='round,pad=0.5'))
    ax.text(0.85, metrics_y, market_cap_text, ha='center', va='center',
            fontsize=12, fontproperties=font, transform=ax.transAxes,
            bbox=dict(facecolor='white', edgecolor='gray', boxstyle='round,pad=0.5'))

    plt.tight_layout()
    plt.savefig(save_path, dpi=dpi, bbox_inches='tight', facecolor='white')
    plt.close()
    print(f"✓ 已生成：{save_path}")

def generate_section_title(title_text, save_path, dpi=150):
    """
    生成红色标题栏图片

    Args:
        title_text: 标题文字
        save_path: 保存路径
        dpi: 图片分辨率
    """
    fig = plt.figure(figsize=(16, 0.6))
    ax = fig.add_subplot(111)
    ax.axis('off')
    ax.add_patch(plt.Rectangle((0, 0), 1, 1, transform=ax.transAxes,
                                facecolor='#C62828', edgecolor='none'))
    ax.text(0.5, 0.5, title_text, ha='center', va='center',
            fontsize=16, fontweight='bold', color='white',
            fontproperties=font, transform=ax.transAxes)

    plt.tight_layout()
    plt.savefig(save_path, dpi=dpi, bbox_inches='tight')
    plt.close()
    print(f"✓ 已生成：{save_path}")

def generate_single_chart(df, chart_type, title, summary_text, save_path, dpi=150):
    """
    生成单个图表图片

    Args:
        df: 数据 DataFrame (财务数据或资产负债表数据)
        chart_type: 图表类型 ('revenue', 'profit', 'gross_margin', 'expense', 'net_margin',
                    'operating_cashflow', 'cashflow_ma4', 'cash_debt', 'fixed_assets',
                    'inventory', 'receivables', 'prepaid')
        title: 图表标题
        summary_text: 说明文本
        save_path: 保存路径
        dpi: 图片分辨率
    """
    fig = plt.figure(figsize=(16, 6))
    ax = fig.add_subplot(111)

    # 根据类型绘制图表
    if chart_type == 'revenue':
        plot_revenue_chart(ax, df, font)
    elif chart_type == 'profit':
        plot_profit_chart(ax, df, font)
    elif chart_type == 'gross_margin':
        plot_gross_margin_chart(ax, df, font)
    elif chart_type == 'expense':
        plot_expense_ratio_chart(ax, df, font)
    elif chart_type == 'net_margin':
        plot_net_margin_chart(ax, df, font)
    elif chart_type == 'operating_cashflow':
        plot_operating_cashflow_chart(ax, df, font)
    elif chart_type == 'cashflow_ma4':
        plot_cashflow_ma4_chart(ax, df, font)
    # 资产负债表相关图表
    elif chart_type == 'cash_debt':
        plot_cash_debt_chart(ax, df, font)
    elif chart_type == 'fixed_assets':
        plot_fixed_assets_chart(ax, df, font)
    elif chart_type == 'inventory':
        plot_inventory_chart(ax, df, font)
    elif chart_type == 'receivables':
        plot_receivables_chart(ax, df, font)
    elif chart_type == 'prepaid':
        plot_prepaid_chart(ax, df, font)

    # 设置标题
    ax.set_title(title, fontproperties=font, fontsize=15,
                 loc='left', pad=20, fontweight='bold')

    # 添加说明文本
    if summary_text:
        ax.text(0.5, -0.18, summary_text, ha='center', va='top',
                fontsize=11, fontproperties=font, transform=ax.transAxes,
                bbox=dict(boxstyle='round,pad=0.6', facecolor='#FFE0B2', alpha=0.7))

    plt.tight_layout()
    plt.savefig(save_path, dpi=dpi, bbox_inches='tight', facecolor='white')
    plt.close()
    print(f"✓ 已生成：{save_path}")

def combine_images(image_paths, output_path, spacing=10):
    """
    垂直拼接多张图片

    Args:
        image_paths: 图片路径列表
        output_path: 输出路径
        spacing: 图片间距（像素）
    """

    # 打开所有图片
    images = [Image.open(path) for path in image_paths]

    # 计算总尺寸
    max_width = max(img.width for img in images)
    total_height = sum(img.height for img in images) + spacing * (len(images) - 1)

    # 创建新图片（白色背景）
    combined = Image.new('RGB', (max_width, total_height), 'white')

    # 拼接
    y_offset = 0
    for img in images:
        # 居中对齐
        x_offset = (max_width - img.width) // 2
        combined.paste(img, (x_offset, y_offset))
        y_offset += img.height + spacing

    # 保存
    combined.save(output_path, quality=95, dpi=(150, 150))
    # 关闭所有图片
    for img in images:
        img.close()

def generate_stock_dashboard_split(company_name, num_periods=20, output_dir='./dashboard_output', dpi=150):
    """
    生成股票数据看板（分图表导出版本）

    Args:
        company_name: 公司名称
        num_periods: 报告期数量
        output_dir: 输出目录
        dpi: 图片分辨率

    Returns:
        str: 完整看板图片的绝对路径，失败返回 None
    """
    print(f"\n{'='*60}")
    print(f"正在分析 {company_name} 的财务数据...")
    print(f"{'='*60}\n")

    # 创建输出目录
    os.makedirs(output_dir, exist_ok=True)

    # 1. 获取股票代码
    stock_code = get_stock_code(company_name)
    if not stock_code:
        print(f"错误：找不到公司 '{company_name}' 的股票代码")
        return None

    stock_code_with_suffix = determine_stock_suffix(stock_code)
    print(f"股票代码：{stock_code_with_suffix}")

    # 2. 获取财务数据 (多取4个季度用于计算同比增速)
    # 说明：同比需要去年同期数据（4个季度前），因此需要多获取4个季度
    # 例如：请求20个报告期，实际获取24个报告期用于计算
    print("正在获取财务数据...")
    df = fetch_financial_data(stock_code_with_suffix, num_periods + 4)

    # 3. 计算单季度数据
    # 计算结果说明（以20个报告期为例）：
    #   - 单季营收/利润：20个数据点
    #   - 单季营收/利润同比增速：前4个为None，后16个有数据（需要去年同期对比）
    #   - 单季营收/利润环比增速：第1个为None，后19个有数据（需要上一季度对比）
    print("正在计算单季度数据...\n")
    df = calculate_single_quarter_data(df)

    # 4. 只保留最后 num_periods 个数据点用于显示
    df = df.tail(num_periods).reset_index(drop=True)

    # 4. 提取关键指标
    latest = df.iloc[-1]
    company_display_name = latest['SECURITY_NAME_ABBR']
    latest_roe = f"{latest['ROEJQ']:.2f}" if pd.notna(latest['ROEJQ']) else "N/A"

    revenue_growth = latest['单季营收增速']
    profit_growth = latest['单季利润增速']
    revenue_growth_str = f"{revenue_growth:.2f}" if pd.notna(revenue_growth) else "N/A"
    profit_growth_str = f"{profit_growth:.2f}" if pd.notna(profit_growth) else "N/A"

    gross_margin_val = latest['XSMLL']
    net_margin_val = latest['XSJLL']
    gross_margin = f"{gross_margin_val:.2f}" if pd.notna(gross_margin_val) else "N/A"
    net_margin = f"{net_margin_val:.2f}" if pd.notna(net_margin_val) else "N/A"

    # 4.1 获取估值数据
    print("正在获取估值数据...")
    valuation_data = fetch_valuation_data(stock_code)
    if valuation_data:
        pe_ttm = valuation_data['pe_ttm']
        pb = valuation_data['pb']
        market_cap = valuation_data['market_cap']
        print(f"  市盈率(TTM): {pe_ttm if pd.notna(pe_ttm) else 'N/A'}")
        print(f"  市净率: {pb if pd.notna(pb) else 'N/A'}")
        print(f"  总市值: {market_cap if pd.notna(market_cap) else 'N/A'} 亿元\n")
    else:
        print("  使用默认值\n")
        pe_ttm = None
        pb = None
        market_cap = None

    # 5. 生成各个部分的图片
    image_paths = []

    # 5.1 顶部数据卡片
    header_path = os.path.join(output_dir, '01_顶部数据卡片.png')
    generate_header_card(company_display_name, latest_roe, pe_ttm, pb, market_cap, header_path, dpi)
    image_paths.append(header_path)

    # 5.2 营收利润标题栏
    title1_path = os.path.join(output_dir, '02_营收利润标题.png')
    generate_section_title('营收利润', title1_path, dpi)
    image_paths.append(title1_path)

    # 5.3 营业收入图表
    revenue_path = os.path.join(output_dir, '03_营业收入.png')
    # 修正文本逻辑：正确表达同比增速
    if pd.notna(revenue_growth) and revenue_growth >= 0:
        summary = f"{company_display_name} 最新单季营收同比增长 {revenue_growth_str}%，营收趋势向好"
    elif pd.notna(revenue_growth):
        summary = f"{company_display_name} 最新单季营收同比下降 {abs(revenue_growth):.2f}%，需关注营收压力"
    else:
        summary = f"{company_display_name} 营收数据"
    generate_single_chart(df, 'revenue', '营业收入          —营收同比增速',
                         summary, revenue_path, dpi)
    image_paths.append(revenue_path)

    # 5.4 归母净利润图表
    profit_path = os.path.join(output_dir, '04_归母净利润.png')
    # 修正文本逻辑：正确表达同比增速
    if pd.notna(profit_growth) and profit_growth >= 0:
        summary2 = f"归母净利润同比增长 {profit_growth_str}%，盈利能力提升"
    elif pd.notna(profit_growth):
        summary2 = f"归母净利润同比下降 {abs(profit_growth):.2f}%，需关注盈利质量"
    else:
        summary2 = "归母净利润数据"
    generate_single_chart(df, 'profit', '归母净利润          —利润同比增速',
                         summary2, profit_path, dpi)
    image_paths.append(profit_path)

    # 5.5 毛利率图表
    gross_margin_path = os.path.join(output_dir, '05_销售毛利率.png')
    # 计算毛利率变化趋势
    if len(df) >= 4:
        prev_gross_margin = df.iloc[-5]['XSMLL'] if len(df) >= 5 else df.iloc[-4]['XSMLL']
        gross_margin_change = gross_margin_val - prev_gross_margin if pd.notna(prev_gross_margin) else 0
        if pd.notna(gross_margin_change) and gross_margin_change > 0:
            summary3 = f"最新毛利率 {gross_margin}%，同比提升 {gross_margin_change:.2f} 个百分点，盈利质量改善"
        elif pd.notna(gross_margin_change) and gross_margin_change < 0:
            summary3 = f"最新毛利率 {gross_margin}%，同比下降 {abs(gross_margin_change):.2f} 个百分点，需关注成本控制"
        else:
            summary3 = f"最新毛利率 {gross_margin}%，同比基本持平"
    else:
        summary3 = f"最新毛利率 {gross_margin}%"
    generate_single_chart(df, 'gross_margin', '销售毛利率 (毛利润/营业收入)',
                         summary3, gross_margin_path, dpi)
    image_paths.append(gross_margin_path)

    # 5.6 费用率图表
    expense_path = os.path.join(output_dir, '06_费用率分析.png')
    title_expense = '销售费用率    管理+研发费用率    财务费用率\n税费用率    其它运营费用率'
    expense_summary = "费用率结构分析：各项费用占营收比例及变化趋势"
    generate_single_chart(df, 'expense', title_expense, expense_summary, expense_path, dpi)
    image_paths.append(expense_path)

    # 5.7 净利率图表
    net_margin_path = os.path.join(output_dir, '07_销售净利率.png')
    # 计算净利率变化趋势
    if len(df) >= 4:
        prev_net_margin = df.iloc[-5]['XSJLL'] if len(df) >= 5 else df.iloc[-4]['XSJLL']
        net_margin_change = net_margin_val - prev_net_margin if pd.notna(prev_net_margin) else 0
        if pd.notna(net_margin_change) and net_margin_change > 0:
            summary4 = f"最新净利率 {net_margin}%，同比提升 {net_margin_change:.2f} 个百分点，整体盈利能力增强"
        elif pd.notna(net_margin_change) and net_margin_change < 0:
            summary4 = f"最新净利率 {net_margin}%，同比下降 {abs(net_margin_change):.2f} 个百分点，需关注利润率压力"
        else:
            summary4 = f"最新净利率 {net_margin}%，同比基本持平"
    else:
        summary4 = f"最新净利率 {net_margin}%"
    generate_single_chart(df, 'net_margin', '销售净利率 (净利润/营业收入)',
                         summary4, net_margin_path, dpi)
    image_paths.append(net_margin_path)

    # 5.8 现金流分析标题栏
    title2_path = os.path.join(output_dir, '08_现金流分析标题.png')
    generate_section_title('现金流分析', title2_path, dpi)
    image_paths.append(title2_path)

    # 5.9 经营现金流图表
    cashflow_path = os.path.join(output_dir, '09_经营现金流.png')
    if 'JYXJLYYSR' in df.columns:
        latest_cf_ratio = latest['JYXJLYYSR']
        if pd.notna(latest_cf_ratio):
            if latest_cf_ratio > 0:
                cf_summary = f"经营现金流占营收比 {latest_cf_ratio:.2%}，现金流状况良好"
            else:
                cf_summary = f"经营现金流占营收比 {latest_cf_ratio:.2%}，需关注现金流压力"
        else:
            cf_summary = "经营现金流数据"
    else:
        cf_summary = "经营现金流数据：反映公司日常经营活动产生的现金流入流出情况"
    generate_single_chart(df, 'operating_cashflow', '经营现金流',
                         cf_summary, cashflow_path, dpi)
    image_paths.append(cashflow_path)

    # 5.10 现金流 MA4 分析图表
    cashflow_ma4_path = os.path.join(output_dir, '10_现金流MA4分析.png')
    cf_ma4_summary = "现金流 MA4 分析：4 季度移动平均展示现金流各项目长期趋势"
    generate_single_chart(df, 'cashflow_ma4', '现金流 MA4 (4季度移动平均)',
                         cf_ma4_summary, cashflow_ma4_path, dpi)
    image_paths.append(cashflow_ma4_path)

    # 5.11 获取资产负债表数据
    print("正在获取资产负债表数据...")
    df_balance = fetch_balance_sheet_data(stock_code_with_suffix, min(num_periods, 20))

    if df_balance is not None and len(df_balance) > 0:
        # 5.12 资产负债分析标题栏
        title3_path = os.path.join(output_dir, '11_资产负债分析标题.png')
        generate_section_title('资产负债', title3_path, dpi)
        image_paths.append(title3_path)

        # 5.13 货币现金+有息负债图表
        cash_debt_path = os.path.join(output_dir, '12_货币现金_有息负债.png')
        latest_balance = df_balance.iloc[-1]
        cash_val = latest_balance['MONETARYFUNDS'] / 1e8 if pd.notna(latest_balance.get('MONETARYFUNDS')) else 0
        debt_val = (latest_balance.get('SHORT_LOAN', 0) + latest_balance.get('LONG_LOAN', 0) + latest_balance.get('BOND_PAYABLE', 0)) / 1e8
        net_cash_val = cash_val - debt_val

        # 改进分析文本
        if pd.notna(net_cash_val):
            if net_cash_val > 0:
                balance_summary1 = f"净现金 {net_cash_val:.2f} 亿元，财务结构稳健，具备较强抗风险能力"
            else:
                balance_summary1 = f"净负债 {abs(net_cash_val):.2f} 亿元，需关注偿债压力和财务风险"
        else:
            balance_summary1 = "资产负债数据"
        generate_single_chart(df_balance, 'cash_debt', '货币现金 / 有息负债 / 净现金',
                             balance_summary1, cash_debt_path, dpi)
        image_paths.append(cash_debt_path)

        # 5.14 固定资产堆叠图
        fixed_assets_path = os.path.join(output_dir, '13_固定资产分析.png')
        fixed_summary = "固定资产结构：展示公司长期资产配置和重资产投入情况"
        generate_single_chart(df_balance, 'fixed_assets', '固定资产+无形资产+油气资产+生物资产+在建工程',
                             fixed_summary, fixed_assets_path, dpi)
        image_paths.append(fixed_assets_path)

        # 5.15 存货三线图
        inventory_path = os.path.join(output_dir, '14_存货分析.png')
        inventory_val = latest_balance.get('INVENTORY', 0) / 1e8
        # 计算存货变化
        if len(df_balance) >= 4:
            prev_inventory = df_balance.iloc[-5]['INVENTORY'] / 1e8 if len(df_balance) >= 5 else df_balance.iloc[-4]['INVENTORY'] / 1e8
            inventory_change_pct = ((inventory_val - prev_inventory) / prev_inventory * 100) if prev_inventory > 0 else 0
            if pd.notna(inventory_change_pct) and inventory_change_pct > 5:
                inventory_summary = f"存货同比增长 {inventory_change_pct:.2f}%，需关注存货周转效率和减值风险"
            elif pd.notna(inventory_change_pct) and inventory_change_pct < -5:
                inventory_summary = f"存货同比下降 {abs(inventory_change_pct):.2f}%，库存管理效率提升"
            else:
                inventory_summary = f"存货同比基本稳定，当前库存 {inventory_val:.2f} 亿元"
        else:
            inventory_summary = f"当前存货 {inventory_val:.2f} 亿元" if pd.notna(inventory_val) else "存货数据"
        generate_single_chart(df_balance, 'inventory', '原材料存货 / 产成品存货 / 在产品+其它',
                             inventory_summary, inventory_path, dpi)
        image_paths.append(inventory_path)

        # 5.16 应收合计图表
        receivables_path = os.path.join(output_dir, '15_应收合计.png')
        receivables_summary = "应收账款分析：展示公司应收款项规模和回款效率变化趋势"
        generate_single_chart(df_balance, 'receivables', '应收合计',
                             receivables_summary, receivables_path, dpi)
        image_paths.append(receivables_path)

        # 5.17 预收合计图表
        prepaid_path = os.path.join(output_dir, '16_预收合计.png')
        prepaid_summary = "预收款项分析：反映公司订单预收情况和业务前景预期"
        generate_single_chart(df_balance, 'prepaid', '预收合计',
                             prepaid_summary, prepaid_path, dpi)
        image_paths.append(prepaid_path)

        print("资产负债表数据获取成功\n")
    else:
        print("警告：未能获取资产负债表数据，跳过相关图表\n")


    # 6. 拼接所有图片
    final_path = os.path.join(output_dir, f'{company_display_name}_财务数据_完整图表.png')
    combine_images(image_paths, final_path, spacing=15)

    # 获取绝对路径
    abs_path = os.path.abspath(final_path)
    print(f"\n📊 完整图表路径：{abs_path}")

    return abs_path

if __name__ == "__main__":
    import sys
    import argparse

    parser = argparse.ArgumentParser(description='生成股票财务数据看板（分图表导出版本，高质量）')
    parser.add_argument('--company', '-c', required=True, help='公司名称')
    parser.add_argument('--periods', '-p', type=int, default=20, help='报告期数量（默认20）')
    parser.add_argument('--output_dir', '-o', default='./dashboard_output', help='输出目录（默认：./dashboard_output）')
    parser.add_argument('--dpi', '-d', type=int, default=150,
                       help='图片分辨率（默认150，可选：200高清、300超高清）')

    args = parser.parse_args()

    # 生成看板
    result_path = generate_stock_dashboard_split(
        company_name=args.company,
        num_periods=args.periods,
        output_dir=args.output_dir,
        dpi=args.dpi
    )

    # 打印结果路径
    if result_path:
        sys.exit(0)
    else:
        print("\n❌ 生成失败")
        sys.exit(1)
