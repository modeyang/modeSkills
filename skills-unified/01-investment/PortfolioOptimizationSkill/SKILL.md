# Portfolio Optimization Skill

## Trigger
Invoke this skill when the user asks about:
- Portfolio optimization strategies
- Asset allocation optimization
- Mean-variance optimization
- Risk-adjusted return maximization
- Portfolio rebalancing
- Multi-asset portfolio construction
- Efficient frontier analysis
- Sharpe ratio optimization
- Risk parity strategies
- Black-Litterman model application
- "如何优化投资组合"
- "资产配置优化"
- "投资组合理论"

## Overview
This skill provides comprehensive portfolio optimization capabilities, integrating modern portfolio theory (MPT), advanced optimization algorithms, and risk management techniques. It helps investors construct efficient portfolios that maximize returns for a given level of risk, or minimize risk for a target return.

## Core Capabilities

### 1. Optimization Methods
- **Mean-Variance Optimization (MVO)**
  - Classical Markowitz framework
  - Covariance matrix estimation
  - Efficient frontier construction
  - Tangency portfolio identification

- **Black-Litterman Model**
  - View incorporation
  - Confidence calibration
  - Equilibrium returns adjustment
  - Blending market views with investor views

- **Risk Parity**
  - Equal risk contribution
  - Inverse volatility weighting
  - Hierarchical Risk Parity (HRP)
  - Cluster-based risk allocation

- **Multi-Objective Optimization**
  - Maximizing Sharpe ratio
  - Minimizing drawdown
  - Target return constraints
  - Sector/asset class limits

### 2. Risk Models
- **Sample Covariance**
- **Shrinkage Estimators**
  - Ledoit-Wolf
  - Oracle Approximating Shrinkage
- **Factor Models**
  - CAPM
  - Fama-French multi-factor
- **Exponential Weighting**
- **Robust Covariance**

### 3. Constraints Management
- Position limits (long/short)
- Sector exposure limits
- Turnover constraints
- Beta constraints
- Liquidity constraints
- Cardinality constraints (number of assets)
- Group constraints

### 4. Performance Evaluation
- **Return Metrics**
  - Annualized return
  - Excess return
  - Alpha (Jensen's)

- **Risk Metrics**
  - Volatility
  - Tracking error
  - Maximum drawdown
  - Downside deviation

- **Risk-Adjusted Metrics**
  - Sharpe ratio
  - Sortino ratio
  - Treynor ratio
  - Information ratio
  - Omega ratio

### 5. Analysis & Reporting
- Efficient frontier visualization
- Portfolio composition analysis
- Contribution analysis
  - Risk contribution
  - Return contribution
- Attribution analysis
- Scenario analysis
- Stress testing

## Implementation Guide

### Data Requirements
```python
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.covariance import LedoitWolf

# Expected returns estimation
returns = assets.pct_change().dropna()
expected_returns = returns.mean() * 252  # Annualized

# Covariance matrix
sample_cov = returns.cov() * 252
lw = LedoitWolf()
robust_cov = lw.fit(returns).covariance_ * 252
```

### Mean-Variance Optimization
```python
def optimize_portfolio(returns, cov_matrix, target_return=None):
    """
    Perform mean-variance optimization

    Args:
        returns: Expected returns vector
        cov_matrix: Covariance matrix
        target_return: Target portfolio return (optional)

    Returns:
        Optimal weights
    """
    n_assets = len(returns)

    # Objective: minimize portfolio variance
    def portfolio_variance(weights):
        return np.dot(weights.T, np.dot(cov_matrix, weights))

    # Constraints
    constraints = [{'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}]  # Sum to 1

    if target_return:
        constraints.append({
            'type': 'eq',
            'fun': lambda w: np.dot(w, returns) - target_return
        })

    # Bounds (no short selling)
    bounds = tuple((0, 1) for _ in range(n_assets))

    # Initial guess (equal weight)
    x0 = np.array([1/n_assets] * n_assets)

    # Optimize
    result = minimize(
        portfolio_variance,
        x0,
        method='SLSQP',
        bounds=bounds,
        constraints=constraints
    )

    return result.x
```

### Black-Litterman Implementation
```python
def black_litterman(
    market_caps,
    cov_matrix,
    views=None,
    view_matrix=None,
    tau=0.05,
    risk_aversion=3.0
):
    """
    Implement Black-Litterman model

    Args:
        market_caps: Market capitalization weights
        cov_matrix: Covariance matrix
        views: Investor views (P * mu = Q)
        view_matrix: View picking matrix (P)
        tau: Scalar for uncertainty of prior
        risk_aversion: Risk aversion coefficient

    Returns:
        Posterior expected returns
    """
    # Equilibrium returns (prior)
    pi = risk_aversion * np.dot(cov_matrix, market_caps)

    if views is None:
        return pi

    # Black-Litterman formula
    tau_sigma = tau * cov_matrix
    omega = np.dot(np.dot(view_matrix, tau_sigma), view_matrix.T)

    # Posterior expected returns
    M1 = np.linalg.inv(tau_sigma + np.dot(np.dot(view_matrix.T, np.linalg.inv(omega)), view_matrix))
    M2 = np.dot(np.linalg.inv(tau_sigma), pi) + np.dot(np.dot(view_matrix.T, np.linalg.inv(omega)), views)

    mu_bl = np.dot(M1, M2)

    return mu_bl
```

### Risk Parity Strategy
```python
def risk_parity_weights(cov_matrix, tolerance=1e-6):
    """
    Calculate risk parity weights (equal risk contribution)

    Args:
        cov_matrix: Covariance matrix
        tolerance: Convergence tolerance

    Returns:
        Risk parity weights
    """
    n_assets = len(cov_matrix)

    def risk_budget_objective(weights, args):
        cov_matrix = args[0]
        assets_risk_budget = args[1]
        portfolio_volatility = np.sqrt(np.dot(weights.T, np.dot(cov_matrix, weights)))

        marginal_contrib = np.dot(cov_matrix, weights)
        risk_contrib = np.multiply(marginal_contrib, weights.T) / portfolio_volatility

        # Target: equal risk contribution
        risk_target = np.multiply(assets_risk_budget, portfolio_volatility)

        return sum(np.square(risk_contrib - risk_target))

    # Initial guess
    x0 = np.array([1/n_assets] * n_assets)

    # Equal risk budget
    assets_risk_budget = np.array([1/n_assets] * n_assets)

    # Constraints
    constraints = [{'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}]
    bounds = tuple((0, 1) for _ in range(n_assets))

    # Optimize
    result = minimize(
        fun=risk_budget_objective,
        x0=x0,
        args=[cov_matrix, assets_risk_budget],
        method='SLSQP',
        bounds=bounds,
        constraints=constraints,
        tol=tolerance
    )

    return result.x
```

### Efficient Frontier Calculation
```python
def calculate_efficient_frontier(returns, cov_matrix, n_portfolios=100):
    """
    Calculate efficient frontier points

    Args:
        returns: Expected returns
        cov_matrix: Covariance matrix
        n_portfolios: Number of portfolios to generate

    Returns:
        DataFrame with portfolio returns, volatilities, and Sharpe ratios
    """
    # Target returns range
    min_ret = returns.min()
    max_ret = returns.max()
    target_returns = np.linspace(min_ret, max_ret, n_portfolios)

    efficient_portfolios = []

    for target_return in target_returns:
        weights = optimize_portfolio(returns, cov_matrix, target_return)

        portfolio_return = np.dot(weights, returns)
        portfolio_volatility = np.sqrt(np.dot(weights.T, np.dot(cov_matrix, weights)))
        sharpe_ratio = portfolio_return / portfolio_volatility

        efficient_portfolios.append({
            'return': portfolio_return,
            'volatility': portfolio_volatility,
            'sharpe': sharpe_ratio,
            'weights': weights
        })

    return pd.DataFrame(efficient_portfolios)
```

### Performance Evaluation
```python
def evaluate_portfolio_performance(weights, returns, risk_free_rate=0.03):
    """
    Calculate comprehensive portfolio performance metrics

    Args:
        weights: Portfolio weights
        returns: Asset returns DataFrame
        risk_free_rate: Annual risk-free rate

    Returns:
        Dictionary with performance metrics
    """
    # Portfolio returns
    portfolio_returns = returns.dot(weights)

    # Annualized metrics
    annual_return = portfolio_returns.mean() * 252
    annual_vol = portfolio_returns.std() * np.sqrt(252)

    # Sharpe ratio
    sharpe_ratio = (annual_return - risk_free_rate) / annual_vol

    # Maximum drawdown
    cumulative = (1 + portfolio_returns).cumprod()
    running_max = cumulative.expanding().max()
    drawdown = (cumulative - running_max) / running_max
    max_drawdown = drawdown.min()

    # Sortino ratio
    downside_returns = portfolio_returns[portfolio_returns < 0]
    downside_deviation = downside_returns.std() * np.sqrt(252)
    sortino_ratio = (annual_return - risk_free_rate) / downside_deviation

    return {
        'annual_return': annual_return,
        'annual_volatility': annual_vol,
        'sharpe_ratio': sharpe_ratio,
        'max_drawdown': max_drawdown,
        'sortino_ratio': sortino_ratio,
        'portfolio_returns': portfolio_returns
    }
```

### Constraints Implementation
```python
def optimize_with_constraints(
    returns,
    cov_matrix,
    target_return=None,
    max_weight=0.3,
    max_sector_exposure=None,
    max_turnover=None,
    previous_weights=None
):
    """
    Portfolio optimization with multiple constraints

    Args:
        returns: Expected returns
        cov_matrix: Covariance matrix
        target_return: Target portfolio return
        max_weight: Maximum single asset weight
        max_sector_exposure: Dict of sector limits
        max_turnover: Maximum allowed turnover
        previous_weights: Previous period weights for turnover calculation

    Returns:
        Optimal weights
    """
    n_assets = len(returns)

    def portfolio_variance(weights):
        return np.dot(weights.T, np.dot(cov_matrix, weights))

    # Constraints list
    constraints = [{'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}]

    if target_return:
        constraints.append({
            'type': 'eq',
            'fun': lambda w: np.dot(w, returns) - target_return
        })

    if max_turnover and previous_weights is not None:
        constraints.append({
            'type': 'ineq',
            'fun': lambda w: max_turnover - np.sum(np.abs(w - previous_weights))
        })

    # Sector exposure constraints
    if max_sector_exposure:
        for sector, limit in max_sector_exposure.items():
            constraints.append({
                'type': 'ineq',
                'fun': lambda w, sector_idx=sector_indices[sector]: limit - np.sum(w[sector_idx])
            })

    # Bounds
    bounds = tuple((0, max_weight) for _ in range(n_assets))

    # Optimize
    x0 = np.array([1/n_assets] * n_assets)
    result = minimize(
        portfolio_variance,
        x0,
        method='SLSQP',
        bounds=bounds,
        constraints=constraints
    )

    return result.x
```

### Visualization & Reporting
```python
import matplotlib.pyplot as plt
import seaborn as sns

def plot_efficient_frontier(efficient_df, optimal_weights=None):
    """
    Visualize efficient frontier

    Args:
        efficient_df: DataFrame with efficient frontier data
        optimal_weights: Optimal portfolio weights to highlight
    """
    plt.figure(figsize=(12, 8))

    # Plot efficient frontier
    plt.plot(
        efficient_df['volatility'],
        efficient_df['return'],
        'b-',
        linewidth=2,
        label='Efficient Frontier'
    )

    # Plot Capital Market Line if optimal portfolio exists
    if optimal_weights is not None:
        opt_return = efficient_df.loc[efficient_df['sharpe'].idxmax(), 'return']
        opt_vol = efficient_df.loc[efficient_df['sharpe'].idxmax(), 'volatility']

        # Plot CML
        cml_x = [0, opt_vol]
        cml_y = [0.03, opt_return]  # Assuming 3% risk-free rate
        plt.plot(cml_x, cml_y, 'r--', linewidth=2, label='Capital Market Line')
        plt.scatter([opt_vol], [opt_return], color='red', s=200, marker='*', label='Optimal Portfolio')

    # Plot individual assets
    plt.scatter(
        annual_vols,
        annual_returns,
        color='gray',
        alpha=0.5,
        label='Individual Assets'
    )

    plt.xlabel('Annualized Volatility', fontsize=12)
    plt.ylabel('Annualized Return', fontsize=12)
    plt.title('Efficient Frontier', fontsize=14, fontweight='bold')
    plt.legend(fontsize=10)
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.show()

def plot_portfolio_composition(weights, asset_names):
    """
    Visualize portfolio composition

    Args:
        weights: Portfolio weights
        asset_names: Asset names
    """
    # Sort by weight
    sorted_idx = np.argsort(weights)[::-1]
    sorted_weights = weights[sorted_idx]
    sorted_names = [asset_names[i] for i in sorted_idx]

    # Create pie chart
    plt.figure(figsize=(10, 8))
    colors = sns.color_palette('husl', len(weights))

    wedges, texts, autotexts = plt.pie(
        sorted_weights,
        labels=sorted_names,
        autopct='%1.1f%%',
        colors=colors,
        startangle=90
    )

    # Enhance text
    for text in texts:
        text.set_fontsize(11)
    for autotext in autotexts:
        autotext.set_color('white')
        autotext.set_fontsize(10)
        autotext.set_fontweight('bold')

    plt.title('Portfolio Composition', fontsize=14, fontweight='bold')
    plt.tight_layout()
    plt.show()
```

## Workflow Examples

### Example 1: Mean-Variance Optimization
```python
# Load price data
prices = pd.read_csv('asset_prices.csv', index_col=0, parse_dates=True)

# Calculate returns
returns = prices.pct_change().dropna()

# Estimate inputs
expected_returns = returns.mean() * 252
cov_matrix = returns.cov() * 252

# Optimize for maximum Sharpe ratio
optimal_weights = optimize_portfolio(expected_returns, cov_matrix)

# Evaluate performance
performance = evaluate_portfolio_performance(optimal_weights, returns)

print(f"Expected Annual Return: {performance['annual_return']:.2%}")
print(f"Annual Volatility: {performance['annual_volatility']:.2%}")
print(f"Sharpe Ratio: {performance['sharpe_ratio']:.2f}")
print(f"Max Drawdown: {performance['max_drawdown']:.2%}")
```

### Example 2: Black-Litterman Model
```python
# Market capitalization weights
market_caps = np.array([0.25, 0.20, 0.15, 0.10, 0.10, 0.10, 0.05, 0.05])

# Investor views
views = np.array([0.08, 0.06])  # Expected returns for views
view_matrix = np.array([
    [0, 1, 0, 0, 0, 0, 0, 0],  # View on asset 2
    [0, 0, 1, -1, 0, 0, 0, 0]  # View: asset 3 outperforms asset 4
])

# Apply Black-Litterman
bl_returns = black_litterman(
    market_caps,
    cov_matrix,
    views=views,
    view_matrix=view_matrix
)

# Optimize with BL returns
optimal_weights = optimize_portfolio(bl_returns, cov_matrix)
```

### Example 3: Risk Parity Portfolio
```python
# Calculate risk parity weights
rp_weights = risk_parity_weights(cov_matrix)

# Evaluate risk contributions
portfolio_volatility = np.sqrt(np.dot(rp_weights.T, np.dot(cov_matrix, rp_weights)))
marginal_contrib = np.dot(cov_matrix, rp_weights)
risk_contrib = np.multiply(marginal_contrib, rp_weights.T) / portfolio_volatility

# Verify equal risk contribution
print("Risk Contributions:")
for i, (asset, contrib) in enumerate(zip(asset_names, risk_contrib)):
    print(f"{asset}: {contrib:.4f} ({contrib/risk_contrib.sum()*100:.1f}%)")
```

### Example 4: Efficient Frontier Analysis
```python
# Calculate efficient frontier
efficient_frontier = calculate_efficient_frontier(expected_returns, cov_matrix, n_portfolios=100)

# Find maximum Sharpe ratio portfolio
max_sharpe_idx = efficient_frontier['sharpe'].idxmax()
max_sharpe_portfolio = efficient_frontier.loc[max_sharpe_idx]

print(f"Maximum Sharpe Ratio: {max_sharpe_portfolio['sharpe']:.2f}")
print(f"Return: {max_sharpe_portfolio['return']:.2%}")
print(f"Volatility: {max_sharpe_portfolio['volatility']:.2%}")

# Visualize
plot_efficient_frontier(efficient_frontier)
```

### Example 5: Constrained Optimization
```python
# Define constraints
max_weight = 0.25  # Max 25% in any single asset
sector_limits = {
    'Technology': 0.40,
    'Financials': 0.30,
    'Healthcare': 0.30
}
max_turnover = 0.20  # Max 20% turnover

# Optimize with constraints
constrained_weights = optimize_with_constraints(
    expected_returns,
    cov_matrix,
    max_weight=max_weight,
    max_sector_exposure=sector_limits,
    max_turnover=max_turnover,
    previous_weights=current_weights
)

# Compare unconstrained vs constrained
print("Unconstrained Weights:", optimal_weights)
print("Constrained Weights:", constrained_weights)
```

## Best Practices

### 1. Input Estimation
- **Use robust estimators** for covariance matrices (Ledoit-Wolf, shrinkage)
- **Apply exponential weighting** to give more weight to recent data
- **Consider factor models** for large universes (100+ assets)
- **Clean data** for outliers and missing values
- **Use sufficient history** (3-5 years daily data, 10+ years for monthly)

### 2. Model Selection
- **Mean-Variance**: Good for long-only equity portfolios
- **Black-Litterman**: Best when you have strong views or want to overcome corner solutions
- **Risk Parity**: Ideal for multi-asset portfolios with diverse risk profiles
- **CVaR Optimization**: Better for non-normal distributions or tail risk focus

### 3. Constraints Design
- **Avoid over-constraining** - too many constraints lead to corner solutions
- **Use realistic limits** based on market liquidity and capacity
- **Consider turnover costs** - high turnover can erode returns
- **Set sensible bounds** - 0% to 100% for long-only, -30% to 100% for long-short

### 4. Backtesting
- **Use out-of-sample testing** - walk-forward analysis
- **Account for transaction costs** - commissions, market impact, slippage
- **Test multiple periods** - different market regimes (bull, bear, volatile)
- **Monitor turnover** - ensure it's implementable
- **Compare to benchmarks** - appropriate indices for your strategy

### 5. Implementation
- **Rebalance frequency**: Monthly or quarterly typically optimal
- **Use bands** - rebalance only when weights deviate beyond thresholds (e.g., ±5%)
- **Consider tax implications** - harvest losses, minimize short-term gains
- **Scale properly** - account for market impact and capacity constraints

### 6. Risk Management
- **Monitor concentration risk** - sector, country, factor exposures
- **Stress test portfolios** - crisis scenarios, factor shocks
- **Use multiple risk models** - compare different approaches
- **Track tracking error** - ensure it aligns with active return targets
- **Implement position limits** - maximum size for any single position

## Common Pitfalls

### 1. Garbage In, Garbage Out
- **Problem**: Poor input estimates lead to poor portfolios
- **Solution**: Use robust estimation methods, validate assumptions

### 2. Corner Solutions
- **Problem**: MVO often concentrates in few assets
- **Solution**: Add constraints, use Black-Litterman, or alternative methods

### 3. Estimation Error
- **Problem**: Small changes in inputs lead to large changes in weights
- **Solution**: Resampling, robust optimization, shrinkage estimators

### 4. Ignoring Transaction Costs
- **Problem**: High turnover strategies underperform after costs
- **Solution**: Include costs in optimization, use turnover constraints

### 5. Overfitting
- **Problem**: Strategies work in-sample but fail out-of-sample
- **Solution**: Rigorous out-of-sample testing, cross-validation

## Related Skills
- `RiskManagementSkill` - Portfolio risk measurement and control
- `TechnicalAnalysisSkill` - Asset selection and timing
- `MarketSentimentSkill` - Market regime identification

## Resources
- `guides/optimization_methods.md` - Detailed guide to optimization algorithms
- `guides/risk_models.md` - Covariance estimation techniques
- `guides/constraints_management.md` - Implementing portfolio constraints
- `examples/mean_variance_example.ipynb` - Complete MVO workflow
- `examples/black_litterman_example.ipynb` - Black-Litterman implementation
- `resources/portfolio_templates.json` - Pre-configured portfolio templates
