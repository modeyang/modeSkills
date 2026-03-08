# Portfolio Optimization Methods Guide

## Overview

This guide provides comprehensive coverage of portfolio optimization methods, from classical mean-variance optimization to advanced techniques. Each method includes theoretical foundations, implementation details, and practical considerations.

## Table of Contents

1. [Mean-Variance Optimization (MVO)](#mean-variance-optimization-mvo)
2. [Black-Litterman Model](#black-litterman-model)
3. [Risk Parity Strategies](#risk-parity-strategies)
4. [Robust Optimization](#robust-optimization)
5. [CVaR Optimization](#cvar-optimization)
6. [Hierarchical Risk Parity (HRP)](#hierarchical-risk-parity-hrp)
7. [Multi-Objective Optimization](#multi-objective-optimization)

---

## Mean-Variance Optimization (MVO)

### Theory

**Modern Portfolio Theory (MPT)** by Harry Markowitz (1952) provides the foundation:

**Objective**: Minimize portfolio variance for a given expected return, or maximize return for a given risk level.

**Mathematical Formulation**:

Minimize:
```
σ²p = w'Σw
```

Subject to:
```
w'μ = μp (target return)
w'1 = 1 (fully invested)
w ≥ 0 (no short selling constraint)
```

Where:
- `w` = weight vector
- `Σ` = covariance matrix
- `μ` = expected returns vector
- `μp` = target portfolio return

### Implementation

```python
import numpy as np
from scipy.optimize import minimize

def mean_variance_optimization(returns, cov_matrix, target_return=None, risk_free_rate=0.03):
    """
    Classical Markowitz mean-variance optimization

    Args:
        returns: Expected returns (n_assets,)
        cov_matrix: Covariance matrix (n_assets, n_assets)
        target_return: Target portfolio return (optional)
        risk_free_rate: Risk-free rate for Sharpe ratio calculation

    Returns:
        dict: {
            'weights': Optimal weights,
            'expected_return': Portfolio expected return,
            'volatility': Portfolio volatility,
            'sharpe_ratio': Sharpe ratio
        }
    """
    n_assets = len(returns)

    # Objective function: minimize portfolio variance
    def portfolio_variance(weights):
        return np.dot(weights.T, np.dot(cov_matrix, weights))

    # Constraints
    constraints = [{'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}]  # Sum to 1

    if target_return is not None:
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

    if not result.success:
        raise ValueError(f"Optimization failed: {result.message}")

    weights = result.x

    # Calculate portfolio metrics
    portfolio_return = np.dot(weights, returns)
    portfolio_volatility = np.sqrt(np.dot(weights.T, np.dot(cov_matrix, weights)))
    sharpe_ratio = (portfolio_return - risk_free_rate) / portfolio_volatility

    return {
        'weights': weights,
        'expected_return': portfolio_return,
        'volatility': portfolio_volatility,
        'sharpe_ratio': sharpe_ratio
    }
```

### Efficient Frontier Calculation

```python
def calculate_efficient_frontier(returns, cov_matrix, n_points=100, risk_free_rate=0.03):
    """
    Calculate the efficient frontier

    Args:
        returns: Expected returns (n_assets,)
        cov_matrix: Covariance matrix (n_assets, n_assets)
        n_points: Number of points on the frontier
        risk_free_rate: Risk-free rate

    Returns:
        DataFrame with columns: return, volatility, sharpe, weights
    """
    # Generate target returns
    min_return = returns.min()
    max_return = returns.max()
    target_returns = np.linspace(min_return, max_return, n_points)

    efficient_portfolios = []

    for target in target_returns:
        try:
            result = mean_variance_optimization(returns, cov_matrix, target_return=target)
            efficient_portfolios.append({
                'return': result['expected_return'],
                'volatility': result['volatility'],
                'sharpe': result['sharpe_ratio'],
                'weights': result['weights']
            })
        except:
            continue

    return pd.DataFrame(efficient_portfolios)
```

### Maximum Sharpe Ratio Portfolio (Tangency Portfolio)

```python
def max_sharpe_portfolio(returns, cov_matrix, risk_free_rate=0.03):
    """
    Find the tangency portfolio (maximum Sharpe ratio)

    Args:
        returns: Expected returns (n_assets,)
        cov_matrix: Covariance matrix (n_assets, n_assets)
        risk_free_rate: Risk-free rate

    Returns:
        dict: Optimal portfolio details
    """
    n_assets = len(returns)

    # Objective: maximize Sharpe ratio (minimize negative Sharpe)
    def negative_sharpe(weights):
        portfolio_return = np.dot(weights, returns)
        portfolio_volatility = np.sqrt(np.dot(weights.T, np.dot(cov_matrix, weights)))
        return -(portfolio_return - risk_free_rate) / portfolio_volatility

    constraints = [{'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}]
    bounds = tuple((0, 1) for _ in range(n_assets))
    x0 = np.array([1/n_assets] * n_assets)

    result = minimize(
        negative_sharpe,
        x0,
        method='SLSQP',
        bounds=bounds,
        constraints=constraints
    )

    weights = result.x
    portfolio_return = np.dot(weights, returns)
    portfolio_volatility = np.sqrt(np.dot(weights.T, np.dot(cov_matrix, weights)))
    sharpe_ratio = (portfolio_return - risk_free_rate) / portfolio_volatility

    return {
        'weights': weights,
        'expected_return': portfolio_return,
        'volatility': portfolio_volatility,
        'sharpe_ratio': sharpe_ratio
    }
```

### Practical Considerations

#### 1. Corner Solutions
**Problem**: MVO often concentrates in few assets with extreme historical returns.

**Solutions**:
- Add constraints: maximum weight per asset
- Use robust covariance estimators
- Apply regularization (L2 penalty)
- Use resampling

#### 2. Estimation Error
**Problem**: Small changes in inputs cause large changes in weights.

**Solutions**:
- **Shrinkage estimators** for covariance
- **Bayesian methods** (Black-Litterman)
- **Resampled efficiency**: Generate multiple portfolios from bootstrapped data, average weights
- **Robust optimization**: Optimize for worst-case scenario within confidence intervals

#### 3. Transaction Costs
**Problem**: High turnover erodes returns.

**Solution**: Add turnover constraint:
```python
def optimize_with_turnover(returns, cov_matrix, previous_weights, max_turnover=0.2):
    """
    Include turnover constraint in optimization

    Args:
        previous_weights: Weights from previous period
        max_turnover: Maximum allowed turnover (e.g., 0.2 = 20%)
    """
    n_assets = len(returns)

    def portfolio_variance(weights):
        return np.dot(weights.T, np.dot(cov_matrix, weights))

    constraints = [
        {'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0},
        {'type': 'ineq', 'fun': lambda w: max_turnover - np.sum(np.abs(w - previous_weights))}
    ]

    bounds = tuple((0, 1) for _ in range(n_assets))
    x0 = previous_weights  # Start from previous weights

    result = minimize(
        portfolio_variance,
        x0,
        method='SLSQP',
        bounds=bounds,
        constraints=constraints
    )

    return result.x
```

---

## Black-Litterman Model

### Theory

**Black-Litterman Model** (1992) addresses MVO's sensitivity to input estimates by combining:

1. **Market equilibrium** (prior): Reverse optimization from market caps
2. **Investor views** (likelihood): Professional insights on returns
3. **Bayesian updating**: Combine prior and views into posterior

**Key Formula**:
```
μBL = [(τΣ)^-1 + P'Ω^-1P]^-1 × [(τΣ)^-1π + P'Ω^-1Q]
```

Where:
- `μBL` = Black-Litterman expected returns
- `π` = Equilibrium excess returns (implied by market caps)
- `P` = View picking matrix (links views to assets)
- `Q` = View returns (investor's views)
- `Ω` = View uncertainty matrix
- `τ` = Scalar for uncertainty in prior (typically 0.05-0.10)
- `Σ` = Covariance matrix

### Implementation

```python
def black_litterman(
    cov_matrix,
    market_caps,
    risk_aversion=3.0,
    views=None,
    view_matrix=None,
    view_confidences=None,
    tau=0.05
):
    """
    Black-Litterman model implementation

    Args:
        cov_matrix: Covariance matrix (n_assets, n_assets)
        market_caps: Market capitalization weights (n_assets,)
        risk_aversion: Risk aversion coefficient (typically 2.5-3.5)
        views: Investor views (n_views,)
        view_matrix: P matrix (n_views, n_assets)
        view_confidences: Confidence levels for each view (n_views,)
        tau: Scalar for prior uncertainty (0.02-0.10)

    Returns:
        dict: {
            'bl_returns': Black-Litterman expected returns,
            'bl_weights': Optimal BL portfolio weights,
            'implied_returns': Equilibrium returns (prior)
        }
    """
    # 1. Calculate implied equilibrium returns (prior)
    implied_returns = risk_aversion * np.dot(cov_matrix, market_caps)

    # If no views, return prior
    if views is None:
        bl_returns = implied_returns
    else:
        # 2. Calculate view uncertainty (Omega)
        n_views = len(views)

        if view_confidences is None:
            # Default: proportional to P * Σ * P'
            omega = np.dot(np.dot(view_matrix, cov_matrix), view_matrix.T)
        else:
            # User-specified confidences
            omega = np.dot(np.dot(view_matrix, cov_matrix), view_matrix.T) / view_confidences[:, None]

        # 3. Black-Litterman formula
        tau_sigma = tau * cov_matrix

        # Intermediate matrices
        M1 = np.linalg.inv(tau_sigma + np.dot(np.dot(view_matrix.T, np.linalg.inv(omega)), view_matrix))
        M2 = (np.dot(np.linalg.inv(tau_sigma), implied_returns) +
              np.dot(np.dot(view_matrix.T, np.linalg.inv(omega)), views))

        # Posterior expected returns
        bl_returns = np.dot(M1, M2)

    # 4. Calculate optimal weights from BL returns
    bl_weights = np.dot(np.linalg.inv(risk_aversion * cov_matrix), bl_returns)
    bl_weights = bl_weights / bl_weights.sum()  # Normalize

    return {
        'bl_returns': bl_returns,
        'bl_weights': bl_weights,
        'implied_returns': implied_returns
    }
```

### Creating Views

**Absolute Views**: Direct return expectations
```python
# Example: Asset 3 will return 8%, Asset 5 will return 6%
views = np.array([0.08, 0.06])
view_matrix = np.array([
    [0, 0, 1, 0, 0, 0, 0, 0],  # View on asset 3
    [0, 0, 0, 0, 1, 0, 0, 0]   # View on asset 5
])
```

**Relative Views**: Outperformance/underperformance
```python
# Example: Asset 2 will outperform Asset 4 by 5%
views = np.array([0.05])
view_matrix = np.array([
    [0, 1, 0, -1, 0, 0, 0, 0]  # Asset 2 minus Asset 4
])
```

**Macro Views**: Views on factors
```python
# Example: Tech sector will outperform market by 3%
tech_exposure = np.array([0.8, 0.6, 0.9, 0, 0, 0.2, 0, 0])  # Tech weights
views = np.array([0.03])
view_matrix = tech_exposure.reshape(1, -1)
```

### Confidence Calibration

```python
def calibrate_view_confidences(cov_matrix, view_matrix, confidences='medium'):
    """
    Convert confidence levels to uncertainty values

    Args:
        cov_matrix: Covariance matrix
        view_matrix: View picking matrix
        confidences: 'low', 'medium', 'high', or array of values (0-1)

    Returns:
        Confidences array
    """
    # Base uncertainty: P * Σ * P'
    base_omega = np.dot(np.dot(view_matrix, cov_matrix), view_matrix.T)
    diagonal_omega = np.diag(base_omega).copy()

    if isinstance(confidences, str):
        if confidences == 'low':
            # Higher uncertainty (0.25 confidence)
            conf_array = np.array([0.25] * len(view_matrix))
        elif confidences == 'medium':
            # Medium uncertainty (0.50 confidence)
            conf_array = np.array([0.50] * len(view_matrix))
        elif confidences == 'high':
            # Lower uncertainty (0.75 confidence)
            conf_array = np.array([0.75] * len(view_matrix))
    else:
        conf_array = np.array(confidences)

    # Scale omega by (1 / confidence)
    scaled_confidences = 1 / conf_array

    return scaled_confidences
```

### Complete Black-Litterman Workflow

```python
# 1. Calculate market equilibrium
market_caps = prices.iloc[-1] * shares_outstanding
market_cap_weights = market_caps / market_caps.sum()

# 2. Define views
views = np.array([0.08, 0.05])  # Absolute and relative views
view_matrix = np.array([
    [0, 0, 1, 0, 0, 0, 0, 0],    # Asset 3: 8% return
    [0, 1, 0, -1, 0, 0, 0, 0]     # Asset 2 vs Asset 4: +5% outperformance
])

# 3. Set confidence levels
view_confidences = np.array([0.75, 0.50])  # High confidence on view 1, medium on view 2

# 4. Apply Black-Litterman
bl_result = black_litterman(
    cov_matrix=cov_matrix,
    market_caps=market_cap_weights,
    risk_aversion=3.0,
    views=views,
    view_matrix=view_matrix,
    view_confidences=view_confidences,
    tau=0.05
)

# 5. Optimize with BL returns
optimal_weights = mean_variance_optimization(
    returns=bl_result['bl_returns'],
    cov_matrix=cov_matrix
)

print("Implied Returns (Prior):", bl_result['implied_returns'])
print("BL Returns (Posterior):", bl_result['bl_returns'])
print("Optimal Weights:", optimal_weights['weights'])
```

---

## Risk Parity Strategies

### Theory

**Risk Parity** allocates capital so that each asset contributes equal risk to the portfolio.

**Key Principle**:
```
Marginal Risk Contribution_i = Total Risk / n_assets
```

**Risk Contribution**:
```
RC_i = w_i × (Σw)_i / σp
```

Where:
- `RC_i` = Risk contribution of asset i
- `w_i` = Weight of asset i
- `(Σw)_i` = i-th element of Σw
- `σp` = Portfolio volatility

### Equal Risk Contribution Implementation

```python
def risk_parity_equal_contrib(cov_matrix, tolerance=1e-6):
    """
    Risk parity with equal risk contribution

    Args:
        cov_matrix: Covariance matrix (n_assets, n_assets)
        tolerance: Optimization tolerance

    Returns:
        Risk parity weights (n_assets,)
    """
    n_assets = len(cov_matrix)

    # Objective: minimize sum of squared deviations from equal risk contribution
    def risk_parity_objective(weights, cov_matrix, target_risk):
        portfolio_volatility = np.sqrt(np.dot(weights.T, np.dot(cov_matrix, weights)))
        marginal_contrib = np.dot(cov_matrix, weights)
        risk_contributions = np.multiply(marginal_contrib, weights.T) / portfolio_volatility

        # Target: equal risk contribution
        return np.sum((risk_contributions - target_risk) ** 2)

    # Constraints
    constraints = [{'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}]
    bounds = tuple((0.001, 1) for _ in range(n_assets))  # Small minimum weight

    # Initial guess
    x0 = np.array([1/n_assets] * n_assets)

    # Target: equal risk (1/n_assets for each asset)
    target_risk = 1.0 / n_assets

    # Optimize
    result = minimize(
        fun=lambda w: risk_parity_objective(w, cov_matrix, target_risk),
        x0=x0,
        method='SLSQP',
        bounds=bounds,
        constraints=constraints,
        tol=tolerance,
        options={'ftol': tolerance}
    )

    return result.x
```

### Inverse Volatility Weighting

```python
def inverse_volatility_weights(returns, volatility_scaling=252):
    """
    Simple risk parity: weight proportional to 1/volatility

    Args:
        returns: Asset returns DataFrame
        volatility_scaling: Annualization factor (252 for daily)

    Returns:
        Inverse volatility weights
    """
    # Calculate volatilities
    volatilities = returns.std() * np.sqrt(volatility_scaling)

    # Inverse volatility weights
    inv_vol_weights = 1 / volatilities
    inv_vol_weights = inv_vol_weights / inv_vol_weights.sum()

    return inv_vol_weights.values
```

### Hierarchical Risk Parity (HRP)

```python
from scipy.cluster.hierarchy import linkage, dendrogram
from scipy.spatial.distance import squareform

def hierarchical_risk_parity(returns, method='single'):
    """
    Hierarchical Risk Parity using clustering

    Args:
        returns: Asset returns DataFrame
        method: Linkage method ('single', 'average', 'complete', 'ward')

    Returns:
        HRP weights
    """
    # 1. Calculate correlation matrix
    corr = returns.corr()

    # 2. Convert correlation to distance
    distance = np.sqrt((1 - corr) / 2)

    # 3. Hierarchical clustering
    linkage_matrix = linkage(squareform(distance), method=method)

    # 4. Recursive bisection
    def get_cluster_weights(linkage_matrix, cov_matrix, cluster_indices):
        if len(cluster_indices) == 1:
            return np.array([1.0])

        # Find split point
        n = len(cluster_indices)
        split_point = n // 2

        # Recursively get sub-cluster weights
        left_weights = get_cluster_weights(linkage_matrix, cov_matrix, cluster_indices[:split_point])
        right_weights = get_cluster_weights(linkage_matrix, cov_matrix, cluster_indices[split_point:])

        # Calculate cluster variances
        left_cluster_var = np.dot(left_weights.T, np.dot(cov_matrix[np.ix_(cluster_indices[:split_point], cluster_indices[:split_point])], left_weights))
        right_cluster_var = np.dot(right_weights.T, np.dot(cov_matrix[np.ix_(cluster_indices[split_point:], cluster_indices[split_point:])], right_weights))

        # Allocate inversely proportional to variance
        total_var = left_cluster_var + right_cluster_var
        left_allocation = right_cluster_var / total_var
        right_allocation = left_cluster_var / total_var

        # Combine weights
        combined_weights = np.concatenate([
            left_weights * left_allocation,
            right_weights * right_allocation
        ])

        return combined_weights

    # Calculate covariance matrix
    cov_matrix = returns.cov() * 252

    # Get cluster indices
    cluster_indices = np.arange(len(returns.columns))

    # Calculate HRP weights
    hrp_weights = get_cluster_weights(linkage_matrix, cov_matrix.values, cluster_indices)

    return hrp_weights
```

### Risk Parity Evaluation

```python
def evaluate_risk_contributions(weights, cov_matrix):
    """
    Calculate and display risk contributions

    Args:
        weights: Portfolio weights
        cov_matrix: Covariance matrix

    Returns:
        DataFrame with risk contributions
    """
    portfolio_volatility = np.sqrt(np.dot(weights.T, np.dot(cov_matrix, weights)))
    marginal_contrib = np.dot(cov_matrix, weights)
    risk_contributions = np.multiply(marginal_contrib, weights.T) / portfolio_volatility

    # Create DataFrame
    rc_df = pd.DataFrame({
        'Weight': weights,
        'Marginal_Risk': marginal_contrib,
        'Risk_Contribution': risk_contributions,
        'RC_Percent': risk_contributions / risk_contributions.sum() * 100
    }, index=asset_names)

    return rc_df
```

---

## Robust Optimization

### Theory

**Robust optimization** accounts for estimation error by optimizing for the worst-case scenario within confidence intervals around estimated inputs.

**Formulation**:
```
minimize max Σ(w)  for Σ ∈ U
```

Where `U` is the uncertainty set around the estimated covariance matrix.

### Implementation: Worst-Case CVaR

```python
def robust_cvar_optimization(returns, alpha=0.05, n_simulations=1000, confidence_interval=0.95):
    """
    Robust optimization using worst-case CVaR

    Args:
        returns: Historical returns
        alpha: CVaR confidence level (0.05 for 95% CVaR)
        n_simulations: Number of Monte Carlo simulations
        confidence_interval: Confidence level for input uncertainty

    Returns:
        Robust optimal weights
    """
    n_assets = returns.shape[1]

    # Bootstrap to generate uncertainty set
    np.random.seed(42)
    n_observations = len(returns)

    worst_case_cvars = []

    for _ in range(n_simulations):
        # Resample returns
        bootstrap_idx = np.random.choice(n_observations, n_observations, replace=True)
        bootstrap_returns = returns.iloc[bootstrap_idx]

        # Calculate CVaR for each possible weight distribution
        # This is simplified - in practice, optimize directly for worst-case CVaR

        var = np.percentile(bootstrap_returns, alpha * 100)
        cvar = bootstrap_returns[bootstrap_returns <= var].mean()
        worst_case_cvars.append(cvar)

    # Optimize for worst-case scenario
    # (Simplified - full implementation would integrate uncertainty sets)
    worst_case_cvar = np.mean(worst_case_cvars)

    # Use worst-case CVaR in optimization
    def robust_objective(weights):
        # Simulate portfolio returns under worst-case scenario
        portfolio_returns = np.dot(returns, weights)
        var = np.percentile(portfolio_returns, alpha * 100)
        cvar = portfolio_returns[portfolio_returns <= var].mean()
        return cvar  # Minimize worst-case CVaR

    constraints = [{'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}]
    bounds = tuple((0, 1) for _ in range(n_assets))
    x0 = np.array([1/n_assets] * n_assets)

    result = minimize(
        robust_objective,
        x0,
        method='SLSQP',
        bounds=bounds,
        constraints=constraints
    )

    return result.x
```

---

## CVaR Optimization

### Theory

**Conditional Value at Risk (CVaR)**, also called Expected Shortfall (ES), measures expected loss beyond VaR. It's a coherent risk measure and better captures tail risk than variance.

**Formulation**:
```
CVaR_α = E[Loss | Loss ≥ VaR_α]
```

### Linear Programming Approach

```python
from scipy.optimize import linprog

def cvar_optimization_linear(returns, alpha=0.05, target_return=None):
    """
    CVaR optimization using linear programming

    Args:
        returns: Historical returns (n_obs, n_assets)
        alpha: Confidence level (0.05 for 95% CVaR)
        target_return: Target portfolio return (optional)

    Returns:
        Optimal weights minimizing CVaR
    """
    n_obs, n_assets = returns.shape

    # CVaR can be expressed as linear optimization
    # Variables: weights (n_assets), VaR (1), auxiliary variables for scenarios (n_obs)

    # Objective: minimize CVaR = VaR + (1 / ((1-α) * n_obs)) * sum(z_k)
    # where z_k >= -r_k'w - VaR, z_k >= 0

    # This is a simplified version - full implementation requires proper linear programming setup
    # For brevity, showing conceptual structure

    def cvar_objective(weights):
        portfolio_returns = np.dot(returns, weights)
        var = np.percentile(portfolio_returns, alpha * 100)
        cvar = portfolio_returns[portfolio_returns <= var].mean()
        return cvar

    constraints = [{'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}]

    if target_return is not None:
        constraints.append({
            'type': 'eq',
            'fun': lambda w: np.dot(w, returns.mean()) - target_return
        })

    bounds = tuple((0, 1) for _ in range(n_assets))
    x0 = np.array([1/n_assets] * n_assets)

    result = minimize(
        cvar_objective,
        x0,
        method='SLSQP',
        bounds=bounds,
        constraints=constraints
    )

    return result.x
```

---

## Multi-Objective Optimization

### Theory

**Multi-objective optimization** simultaneously considers multiple conflicting objectives:
- Maximize return
- Minimize risk
- Minimize turnover
- Maximize diversification

### Pareto Optimization

```python
def pareto_optimization(returns, cov_matrix, n_portfolios=50, turnover_penalty=0.5):
    """
    Generate Pareto-optimal portfolios considering return, risk, and turnover

    Args:
        returns: Expected returns
        cov_matrix: Covariance matrix
        n_portfolios: Number of portfolios on Pareto frontier
        turnover_penalty: Penalty for turnover (0-1)

    Returns:
        DataFrame with Pareto-optimal portfolios
    """
    n_assets = len(returns)

    # Generate target returns
    min_ret = returns.min()
    max_ret = returns.max()
    target_returns = np.linspace(min_ret, max_ret, n_portfolios)

    pareto_portfolios = []

    for target in target_returns:
        def multi_objective(weights):
            # Objective 1: Minimize risk
            portfolio_variance = np.dot(weights.T, np.dot(cov_matrix, weights))

            # Objective 2: Minimize turnover (from equal weight baseline)
            baseline_weights = np.array([1/n_assets] * n_assets)
            turnover = np.sum(np.abs(weights - baseline_weights))

            # Combined objective
            return portfolio_variance + turnover_penalty * turnover

        constraints = [
            {'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0},
            {'type': 'eq', 'fun': lambda w: np.dot(w, returns) - target}
        ]

        bounds = tuple((0, 1) for _ in range(n_assets))
        x0 = np.array([1/n_assets] * n_assets)

        result = minimize(
            multi_objective,
            x0,
            method='SLSQP',
            bounds=bounds,
            constraints=constraints
        )

        if result.success:
            weights = result.x
            portfolio_return = np.dot(weights, returns)
            portfolio_volatility = np.sqrt(np.dot(weights.T, np.dot(cov_matrix, weights)))

            pareto_portfolios.append({
                'return': portfolio_return,
                'volatility': portfolio_volatility,
                'sharpe': portfolio_return / portfolio_volatility,
                'turnover': np.sum(np.abs(weights - x0)),
                'weights': weights
            })

    return pd.DataFrame(pareto_portfolios)
```

---

## Practical Selection Guide

### When to Use Each Method

| Method | Best For | Key Advantages | Limitations |
|--------|----------|----------------|-------------|
| **Mean-Variance** | Long-only equity portfolios, clear return targets | Simple, interpretable, well-established | Sensitive to inputs, corner solutions |
| **Black-Litterman** | When you have strong views, want to avoid corner solutions | Incorporates insights, stable weights | Requires view calibration, complex |
| **Risk Parity** | Multi-asset portfolios, balanced risk contributions | Diversified, stable, low turnover | Ignores returns, may underperform in bull markets |
| **HRP** | Large asset universes, hierarchical structure | Fast, no covariance inversion required | Heuristic, not theoretically optimal |
| **Robust Optimization** | High estimation error, tail risk focus | Accounts for uncertainty | Conservative, complex |
| **CVaR Optimization** | Non-normal distributions, tail risk | Coherent risk measure, captures downside | Computationally intensive |

### Combination Strategies

```python
def blended_optimization(returns, cov_matrix, mv_weight=0.5, rp_weight=0.3, bl_weight=0.2):
    """
    Blend multiple optimization methods

    Args:
        returns: Expected returns
        cov_matrix: Covariance matrix
        mv_weight: Weight for mean-variance portfolio
        rp_weight: Weight for risk parity portfolio
        bl_weight: Weight for Black-Litterman portfolio

    Returns:
        Blended portfolio weights
    """
    # Mean-varariance portfolio
    mv_result = mean_variance_optimization(returns, cov_matrix)
    mv_weights = mv_result['weights']

    # Risk parity portfolio
    rp_weights = risk_parity_equal_contrib(cov_matrix)

    # Black-Litterman portfolio
    market_caps = np.ones(len(returns)) / len(returns)  # Equal cap weights
    bl_result = black_litterman(cov_matrix, market_caps)
    bl_weights = bl_result['bl_weights']

    # Blend weights
    blended_weights = (
        mv_weight * mv_weights +
        rp_weight * rp_weights +
        bl_weight * bl_weights
    )

    # Normalize
    blended_weights = blended_weights / blended_weights.sum()

    return blended_weights
```

---

## References & Further Reading

- Markowitz, H. (1952). "Portfolio Selection". Journal of Finance.
- Black, F., & Litterman, R. (1992). "Global Portfolio Optimization". Financial Analysts Journal.
- Maillard, S., Roncalli, T., & Teïletche, J. (2010). "The Properties of Equally Weighted Risk Contribution Portfolios". Journal of Portfolio Management.
- Rockafellar, R. T., & Uryasev, S. (2000). "Optimization of Conditional Value-at-Risk". Journal of Risk.
- DeMiguel, V., Garlappi, L., & Uppal, R. (2009). "Optimal Versus Naive Diversification: How Inefficient is the 1/N Portfolio Strategy?". Review of Financial Studies.
