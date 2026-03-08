# Portfolio Constraints Management Guide

## Overview

Constraints are essential for implementing investment guidelines, regulatory requirements, and practical limitations in portfolio optimization. This guide covers constraint types, implementation techniques, and best practices.

## Table of Contents

1. [Basic Constraints](#basic-constraints)
2. [Position Limits](#position-limits)
3. [Sector and Industry Exposure](#sector-and-industry-exposure)
4. [Turnover Constraints](#turnover-constraints)
5. [Leverage and Short Selling](#leverage-and-short-selling)
6. [Factor Exposure Constraints](#factor-exposure-constraints)
7. [Cardinality Constraints](#cardinality-constraints)
8. [Compliance and Regulatory Constraints](#compliance-and-regulatory-constraints)
9. [Constraint Hierarchies](#constraint-hierarchies)
10. [Practical Implementation](#practical-implementation)

---

## Basic Constraints

### Full Investment (Budget Constraint)

**Constraint**: Sum of weights equals 1 (or 100%)

**Implementation**:
```python
{'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}
```

**Variations**:
- **Cash holding**: Allow some cash (e.g., sum to 0.95, keep 5% cash)
- **Leverage**: Sum to 1.5 (50% leverage)

```python
# Allow 5% cash
{'type': 'eq', 'fun': lambda w: np.sum(w) - 0.95}

# 150% long, 50% short (net 100%)
{'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}
{'type': 'ineq', 'fun': lambda w: np.sum(np.abs(w)) - 1.5}  # Gross exposure ≤ 150%
```

### Non-Negativity (Long-Only)

**Constraint**: All weights ≥ 0

**Implementation**:
```python
bounds = tuple((0, 1) for _ in range(n_assets))
```

**With small minimum**:
```python
bounds = tuple((0.001, 1) for _ in range(n_assets))  # Min 0.1% per asset
```

---

## Position Limits

### Maximum Position Size

**Constraint**: No single position exceeds X%

```python
def max_position_constraint(max_weight=0.30):
    """
    Set maximum weight for any single asset

    Args:
        max_weight: Maximum allowed weight (e.g., 0.30 = 30%)

    Returns:
        Bounds tuple for all assets
    """
    n_assets = len(returns)
    bounds = tuple((0, max_weight) for _ in range(n_assets))
    return bounds
```

### Minimum Position Size

**Constraint**: If invested, position must be at least X% (reduces tiny positions)

```python
def min_position_constraint(min_weight=0.01, allow_zero=True):
    """
    Set minimum position size (or zero)

    Args:
        min_weight: Minimum non-zero weight
        allow_zero: If True, weights can be 0 or >= min_weight

    Returns:
        Constraint function or bounds
    """
    if allow_zero:
        # This requires mixed-integer programming (complex)
        # Simplified: use bounds with small minimum
        return tuple((0.001, 1) for _ in range(n_assets))
    else:
        return tuple((min_weight, 1) for _ in range(n_assets))
```

### Asset-Specific Limits

**Constraint**: Different limits for different assets

```python
def custom_position_limits(max_weights_dict):
    """
    Set custom maximum weights per asset

    Args:
        max_weights_dict: Dict mapping asset names to max weights

    Returns:
        Bounds tuple
    """
    bounds = []
    for asset in asset_names:
        max_weight = max_weights_dict.get(asset, 1.0)
        bounds.append((0, max_weight))

    return tuple(bounds)
```

**Example**:
```python
max_weights = {
    'AAPL': 0.15,  # Max 15% in Apple
    'MSFT': 0.15,  # Max 15% in Microsoft
    'GOOGL': 0.10,  # Max 10% in Google
    'Others': 0.05   # Max 5% in others
}
```

---

## Sector and Industry Exposure

### Sector Classification

```python
# Define sector mappings (example for S&P 500)
sector_classifications = {
    'Technology': ['AAPL', 'MSFT', 'GOOGL', 'META', 'NVDA', 'AMD'],
    'Financials': ['JPM', 'BAC', 'WFC', 'GS', 'MS'],
    'Healthcare': ['JNJ', 'UNH', 'PFE', 'ABBV'],
    'Consumer Discretionary': ['AMZN', 'TSLA', 'HD', 'MCD'],
    'Consumer Staples': ['PG', 'KO', 'WMT', 'COST'],
    'Industrials': ['CAT', 'BA', 'HON', 'UNP'],
    'Energy': ['XOM', 'CVX', 'COP', 'SLB'],
    'Utilities': ['NEE', 'DUK', 'SO', 'D'],
    'Real Estate': ['AMT', 'PLD', 'CCI', 'EQIX'],
    'Materials': ['LIN', 'APD', 'SHW', 'DOW']
}
```

### Sector Exposure Limits

```python
def sector_exposure_constraints(asset_names, sector_classifications, sector_limits):
    """
    Create sector exposure constraints

    Args:
        asset_names: List of asset names
        sector_classifications: Dict mapping sectors to asset lists
        sector_limits: Dict mapping sectors to max exposure

    Returns:
        List of constraint dictionaries
    """
    constraints = []

    # Build sector indices
    for sector, limit in sector_limits.items():
        assets_in_sector = sector_classifications.get(sector, [])
        sector_indices = [i for i, asset in enumerate(asset_names) if asset in assets_in_sector]

        if sector_indices:
            constraints.append({
                'type': 'ineq',
                'fun': lambda w, idx=sector_indices, lim=limit: lim - np.sum(w[idx])
            })

    return constraints
```

**Example usage**:
```python
sector_limits = {
    'Technology': 0.35,    # Max 35% in tech
    'Financials': 0.25,    # Max 25% in financials
    'Healthcare': 0.20,    # Max 20% in healthcare
    'Energy': 0.10         # Max 10% in energy
}

constraints = sector_exposure_constraints(asset_names, sector_classifications, sector_limits)
```

### Industry-Level Constraints

```python
# Sub-sector classifications (within Technology)
tech_subsectors = {
    'Semiconductors': ['NVDA', 'AMD', 'INTC', 'QCOM'],
    'Software': ['MSFT', 'ORCL', 'ADBE', 'CRM'],
    'Internet': ['GOOGL', 'META', 'AMZN'],
    'Hardware': ['AAPL', 'HPQ', 'DELL']
}

tech_subsector_limits = {
    'Semiconductors': 0.12,  # Max 12% in semis (within tech limit)
    'Software': 0.15,
    'Internet': 0.10,
    'Hardware': 0.08
}
```

---

## Turnover Constraints

### Turnover Calculation

**Turnover** = Sum of absolute weight changes / 2

```
Turnover = (Σ|w_new - w_old|) / 2
```

### Maximum Turnover Constraint

```python
def turnover_constraint(previous_weights, max_turnover=0.20):
    """
    Limit portfolio turnover

    Args:
        previous_weights: Weights from previous period
        max_turnover: Maximum allowed turnover (e.g., 0.20 = 20%)

    Returns:
        Constraint dictionary
    """
    constraint = {
        'type': 'ineq',
        'fun': lambda w: max_turnover - np.sum(np.abs(w - previous_weights))
    }

    return constraint
```

### Turnover Cost Penalty

**Alternative**: Add penalty to objective function instead of hard constraint

```python
def optimize_with_turnover_penalty(returns, cov_matrix, previous_weights, turnover_cost=0.01):
    """
    Optimize with turnover cost in objective

    Args:
        returns: Expected returns
        cov_matrix: Covariance matrix
        previous_weights: Previous period weights
        turnover_cost: Cost per unit of turnover (e.g., 10 bps = 0.001)

    Returns:
        Optimal weights
    """
    n_assets = len(returns)

    # Objective: minimize variance + turnover cost
    def objective(weights):
        portfolio_variance = np.dot(weights.T, np.dot(cov_matrix, weights))
        turnover = np.sum(np.abs(weights - previous_weights))

        # Expected return (to maximize)
        expected_return = np.dot(weights, returns)

        # Combined objective (minimize)
        # Note: negative return because we maximize return
        return portfolio_variance - expected_return + turnover_cost * turnover

    constraints = [{'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}]
    bounds = tuple((0, 1) for _ in range(n_assets))
    x0 = previous_weights

    result = minimize(
        objective,
        x0,
        method='SLSQP',
        bounds=bounds,
        constraints=constraints
    )

    return result.x
```

---

## Leverage and Short Selling

### Long-Only Portfolio

```python
bounds = tuple((0, 1) for _ in range(n_assets))
```

### Long-Short Portfolio (130/30)

**Strategy**: 130% long, 30% short (net 100% exposure)

```python
def long_short_130_30_constraints():
    """
    Implement 130/30 strategy constraints

    Returns:
        Constraints and bounds
    """
    constraints = [
        {'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0},  # Net = 100%
        {'type': 'ineq', 'fun': lambda w: np.sum(w[w > 0]) - 1.30},  # Long ≤ 130%
        {'type': 'ineq', 'fun': lambda w: np.sum(np.abs(w[w < 0])) - 0.30}  # Short ≤ 30%
    ]

    bounds = tuple((-0.30, 1.30) for _ in range(n_assets))

    return constraints, bounds
```

### Market Neutral (Dollar Neutral)

**Constraint**: Long exposure equals short exposure (net = 0)

```python
def market_neutral_constraints():
    """
    Market neutral constraints

    Returns:
        Constraints and bounds
    """
    constraints = [
        {'type': 'eq', 'fun': lambda w: np.sum(w)},  # Net = 0
        {'type': 'eq', 'fun': lambda w: np.sum(np.abs(w)) - 1.0}  # Gross = 100%
    ]

    bounds = tuple((-1.0, 1.0) for _ in range(n_assets))

    return constraints, bounds
```

### Leverage Limit

```python
def leverage_constraint(max_leverage=1.5):
    """
    Limit gross exposure (leverage)

    Args:
        max_leverage: Maximum gross exposure (e.g., 1.5 = 150%)

    Returns:
        Constraint
    """
    constraint = {
        'type': 'ineq',
        'fun': lambda w: max_leverage - np.sum(np.abs(w))
    }

    return constraint
```

---

## Factor Exposure Constraints

### Factor Loadings

```python
# Example: Fama-French factor loadings
factor_loadings = pd.DataFrame({
    'Asset': asset_names,
    'MKT': [1.2, 0.9, 1.1, 0.8, 1.0, 1.3, 0.7, 1.1],
    'SMB': [0.5, -0.2, 0.3, 0.1, -0.1, 0.4, -0.3, 0.2],
    'HML': [-0.3, 0.4, -0.1, 0.2, 0.3, -0.2, 0.1, -0.4]
}).set_index('Asset')
```

### Factor Neutralization

```python
def factor_neutral_constraint(factor_loadings, factor_name, target=0):
    """
    Neutralize exposure to specific factor

    Args:
        factor_loadings: DataFrame of factor loadings
        factor_name: Factor to neutralize (e.g., 'SMB')
        target: Target factor exposure (default 0)

    Returns:
        Constraint
    """
    loadings = factor_loadings[factor_name].values

    constraint = {
        'type': 'eq',
        'fun': lambda w, load=loadings, tgt=target: np.dot(w, load) - tgt
    }

    return constraint
```

### Factor Exposure Limits

```python
def factor_exposure_limits(factor_loadings, factor_limits):
    """
    Set min/max factor exposures

    Args:
        factor_loadings: DataFrame of factor loadings
        factor_limits: Dict of {factor: (min, max)}

    Returns:
        List of constraints
    """
    constraints = []

    for factor, (min_exp, max_exp) in factor_limits.items():
        loadings = factor_loadings[factor].values

        # Minimum exposure
        constraints.append({
            'type': 'ineq',
            'fun': lambda w, load=loadings, mn=min_exp: np.dot(w, load) - mn
        })

        # Maximum exposure
        constraints.append({
            'type': 'ineq',
            'fun': lambda w, load=loadings, mx=max_exp: mx - np.dot(w, load)
        })

    return constraints
```

**Example**:
```python
# Limit size (HML) exposure to [-0.2, 0.3]
factor_limits = {
    'SMB': (-0.3, 0.3),  # Small-cap bias limits
    'HML': (-0.2, 0.3),  # Value bias limits
    'MKT': (0.8, 1.2)    # Market exposure limits
}
```

### Beta Constraints

```python
def beta_constraint(asset_betas, min_beta=0.8, max_beta=1.2):
    """
    Constrain portfolio beta to market

    Args:
        asset_betas: Array of asset betas
        min_beta: Minimum portfolio beta
        max_beta: Maximum portfolio beta

    Returns:
        List of constraints
    """
    constraints = [
        {'type': 'ineq', 'fun': lambda w: np.dot(w, asset_betas) - min_beta},
        {'type': 'ineq', 'fun': lambda w: max_beta - np.dot(w, asset_betas)}
    ]

    return constraints
```

---

## Cardinality Constraints

### Maximum Number of Holdings

**Challenge**: This requires mixed-integer programming (not supported by scipy.optimize)

**Heuristic approach**: Post-processing

```python
def enforce_cardinality(weights, max_holdings=30, method='largest'):
    """
    Enforce maximum number of holdings (heuristic)

    Args:
        weights: Initial optimal weights
        max_holdings: Maximum number of non-zero positions
        method: 'largest', 'threshold', or 'top_n'

    Returns:
        Adjusted weights
    """
    if method == 'largest':
        # Keep top max_holdings positions
        sorted_indices = np.argsort(weights)[::-1][:max_holdings]
        adjusted_weights = np.zeros_like(weights)
        adjusted_weights[sorted_indices] = weights[sorted_indices]

        # Renormalize
        adjusted_weights = adjusted_weights / adjusted_weights.sum()

    elif method == 'threshold':
        # Increase threshold until ≤ max_holdings
        threshold = 0.01
        while np.sum(weights > threshold) > max_holdings:
            threshold += 0.005

        adjusted_weights = weights.copy()
        adjusted_weights[adjusted_weights < threshold] = 0
        adjusted_weights = adjusted_weights / adjusted_weights.sum()

    return adjusted_weights
```

### Minimum Number of Holdings

```python
def require_minimum_holdings(weights, min_holdings=20):
    """
    Ensure minimum number of positions

    Args:
        weights: Optimal weights
        min_holdings: Minimum number of holdings

    Returns:
        Adjusted weights or original if already satisfied
    """
    n_holdings = np.sum(weights > 0)

    if n_holdings >= min_holdings:
        return weights
    else:
        # Add smallest positions to meet minimum
        sorted_indices = np.argsort(weights)
        needed = min_holdings - n_holdings

        # Add next smallest positions
        for idx in sorted_indices[-needed:]:
            weights[idx] = max(weights[idx], 0.001)  # Min 0.1%

        # Renormalize
        weights = weights / weights.sum()

        return weights
```

---

## Compliance and Regulatory Constraints

### UCITS Compliance (European Funds)

```python
def ucits_constraints():
    """
    UCITS directive constraints

    Limits:
    - Max 10% in single issuer
    - Max 20% in single issuer with justification (up to 25% in specific cases)
    - Max 20% in money market instruments
    """
    constraints = []

    # Single issuer limit (applied per position)
    max_single_issuer = 0.10

    # Money market exposure limit
    # (Assumes first 5 assets are money market instruments)
    money_market_indices = [0, 1, 2, 3, 4]

    constraints.append({
        'type': 'ineq',
        'fun': lambda w, idx=money_market_indices: 0.20 - np.sum(w[idx])
    })

    return constraints, tuple((0, max_single_issuer) for _ in range(n_assets))
```

### 40 Act (US Mutual Funds)

```python
def mutual_fund_40_act_constraints():
    """
    Investment Company Act of 1940 constraints

    Limits:
    - Max 5% in any single issuer (75% of assets must follow this)
    - Max 25% in any single issuer (overall)
    """
    # Simplified implementation
    constraints = []

    # Overall single issuer limit
    max_overall = 0.25

    # (Complex implementation would track issuer-level exposures)

    return constraints, tuple((0, max_overall) for _ in range(n_assets))
```

### ESG Constraints

```python
def esg_constraints(esg_scores, min_esg_score=70):
    """
    ESG score constraints

    Args:
        esg_scores: Array of ESG scores (0-100) for each asset
        min_esg_score: Minimum portfolio average ESG score

    Returns:
        Constraint
    """
    constraint = {
        'type': 'ineq',
        'fun': lambda w: np.dot(w, esg_scores) - min_esg_score
    }

    return constraint
```

```python
# Exclude specific assets (e.g., fossil fuels, tobacco)
excluded_assets = ['XOM', 'CVX', 'MO', 'PM']

def create_exclusion_constraints(asset_names, excluded_assets):
    """
    Force zero weights for excluded assets

    Returns:
        Bounds with zero for excluded assets
    """
    bounds = []
    for asset in asset_names:
        if asset in excluded_assets:
            bounds.append((0, 0))  # Force zero
        else:
            bounds.append((0, 1))

    return tuple(bounds)
```

---

## Constraint Hierarchies

### Primary vs Secondary Constraints

```python
def hierarchical_optimization(returns, cov_matrix, primary_constraints, secondary_constraints):
    """
    Two-stage optimization: primary constraints first, then secondary

    Args:
        returns: Expected returns
        cov_matrix: Covariance matrix
        primary_constraints: Critical constraints (e.g., regulatory)
        secondary_constraints: Desirable constraints (e.g., guidelines)

    Returns:
        Optimal weights satisfying primary (and hopefully secondary) constraints
    """
    # Stage 1: Optimize with primary constraints only
    result_stage1 = minimize(
        lambda w: np.dot(w.T, np.dot(cov_matrix, w)),
        x0=np.array([1/len(returns)] * len(returns)),
        method='SLSQP',
        bounds=tuple((0, 1) for _ in range(len(returns))),
        constraints=primary_constraints
    )

    # Stage 2: Starting from Stage 1, try to add secondary constraints
    all_constraints = primary_constraints + secondary_constraints

    result_stage2 = minimize(
        lambda w: np.dot(w.T, np.dot(cov_matrix, w)),
        x0=result_stage1.x,
        method='SLSQP',
        bounds=tuple((0, 1) for _ in range(len(returns))),
        constraints=all_constraints
    )

    # If Stage 2 fails, return Stage 1
    if result_stage2.success:
        return result_stage2.x
    else:
        return result_stage1.x
```

### Soft Constraints (Penalty Method)

```python
def soft_constraint_optimization(returns, cov_matrix, soft_constraints, penalties):
    """
    Implement soft constraints via penalties in objective

    Args:
        returns: Expected returns
        cov_matrix: Covariance matrix
        soft_constraints: Dict of {name: constraint_function}
        penalties: Dict of {name: penalty_weight}

    Returns:
        Optimal weights
    """
    def objective(weights):
        # Primary objective: minimize variance
        variance = np.dot(weights.T, np.dot(cov_matrix, weights))

        # Add soft constraint penalties
        penalty = 0
        for name, constraint_func in soft_constraints.items():
            penalty += penalties[name] * max(0, constraint_func(weights)) ** 2

        return variance + penalty

    constraints = [{'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}]
    bounds = tuple((0, 1) for _ in range(len(returns)))

    result = minimize(
        objective,
        x0=np.array([1/len(returns)] * len(returns)),
        method='SLSQP',
        bounds=bounds,
        constraints=constraints
    )

    return result.x
```

---

## Practical Implementation

### Complete Constraint Builder

```python
class PortfolioConstraints:
    """
    Comprehensive portfolio constraint builder
    """

    def __init__(self, asset_names):
        self.asset_names = asset_names
        self.n_assets = len(asset_names)
        self.constraints = []
        self.bounds = tuple((0, 1) for _ in range(self.n_assets))

    def add_full_investment(self, target_sum=1.0):
        """Add full investment constraint"""
        self.constraints.append({
            'type': 'eq',
            'fun': lambda w: np.sum(w) - target_sum
        })
        return self

    def add_max_position(self, max_weight):
        """Set maximum weight for any position"""
        self.bounds = tuple((0, max_weight) for _ in range(self.n_assets))
        return self

    def add_turnover_limit(self, previous_weights, max_turnover):
        """Limit turnover"""
        self.constraints.append({
            'type': 'ineq',
            'fun': lambda w: max_turnover - np.sum(np.abs(w - previous_weights))
        })
        return self

    def add_sector_limits(self, sector_classifications, sector_limits):
        """Add sector exposure limits"""
        for sector, limit in sector_limits.items():
            assets_in_sector = sector_classifications.get(sector, [])
            sector_indices = [i for i, asset in enumerate(self.asset_names) if asset in assets_in_sector]

            if sector_indices:
                self.constraints.append({
                    'type': 'ineq',
                    'fun': lambda w, idx=sector_indices, lim=limit: lim - np.sum(w[idx])
                })
        return self

    def add_beta_constraint(self, asset_betas, min_beta=0.8, max_beta=1.2):
        """Constrain portfolio beta"""
        self.constraints.append({
            'type': 'ineq',
            'fun': lambda w: np.dot(w, asset_betas) - min_beta
        })
        self.constraints.append({
            'type': 'ineq',
            'fun': lambda w: max_beta - np.dot(w, asset_betas)
        })
        return self

    def add_leverage_limit(self, max_leverage):
        """Limit gross exposure"""
        self.constraints.append({
            'type': 'ineq',
            'fun': lambda w: max_leverage - np.sum(np.abs(w))
        })
        return self

    def get_constraints(self):
        """Return constraints list"""
        return self.constraints

    def get_bounds(self):
        """Return bounds tuple"""
        return self.bounds
```

### Example: Complete Portfolio Setup

```python
# Initialize
constraints_builder = PortfolioConstraints(asset_names)

# Add basic constraints
constraints_builder.add_full_investment(target_sum=1.0)
constraints_builder.add_max_position(max_weight=0.25)

# Add turnover constraint
constraints_builder.add_turnover_limit(
    previous_weights=current_weights,
    max_turnover=0.20
)

# Add sector limits
constraints_builder.add_sector_limits(
    sector_classifications=sector_classifications,
    sector_limits={'Technology': 0.30, 'Financials': 0.25}
)

# Add beta constraint
constraints_builder.add_beta_constraint(
    asset_betas=asset_betas,
    min_beta=0.9,
    max_beta=1.1
)

# Get constraints and bounds
constraints = constraints_builder.get_constraints()
bounds = constraints_builder.get_bounds()

# Optimize
result = minimize(
    fun=lambda w: np.dot(w.T, np.dot(cov_matrix, w)),
    x0=current_weights,
    method='SLSQP',
    bounds=bounds,
    constraints=constraints
)
```

### Constraint Validation

```python
def validate_constraints(weights, constraints, bounds, tolerance=1e-6):
    """
    Validate that weights satisfy all constraints

    Args:
        weights: Portfolio weights
        constraints: List of constraint dictionaries
        bounds: Bounds tuple
        tolerance: Tolerance for constraint satisfaction

    Returns:
        Dict with validation results
    """
    validation_results = {
        'all_satisfied': True,
        'violations': []
    }

    # Check bounds
    for i, (lower, upper) in enumerate(bounds):
        if weights[i] < lower - tolerance or weights[i] > upper + tolerance:
            validation_results['violations'].append(
                f"Asset {i} weight {weights[i]:.4f} outside bounds [{lower}, {upper}]"
            )

    # Check constraints
    for constraint in constraints:
        fun = constraint['fun']
        result = fun(weights)

        if constraint['type'] == 'eq':
            if abs(result) > tolerance:
                validation_results['violations'].append(
                    f"Equality constraint violated: {result:.6f} != 0"
                )
        elif constraint['type'] == 'ineq':
            if result < -tolerance:
                validation_results['violations'].append(
                    f"Inequality constraint violated: {result:.6f} < 0"
                )

    validation_results['all_satisfied'] = len(validation_results['violations']) == 0

    return validation_results
```

---

## Best Practices

### 1. Constraint Prioritization
- **Tier 1**: Regulatory/compliance (hard constraints)
- **Tier 2**: Risk limits (leverage, beta, duration)
- **Tier 3**: Investment guidelines (sector limits, position sizes)
- **Tier 4**: Preferences (turnover, ESG scores)

### 2. Avoid Over-Constraining
- More constraints → less flexibility → worse optimization results
- Test with and without each constraint to understand impact
- Use soft constraints for preferences

### 3. Realistic Bounds
- Set bounds based on market capacity and liquidity
- Consider trade costs for small positions
- Use minimum position size (e.g., 1-2%) to reduce tiny holdings

### 4. Backtest Constraints
- Validate that constraints don't destroy strategy performance
- Monitor constraint satisfaction over time
- Check if constraints cause corner solutions

### 5. Document Constraints
- Maintain clear documentation of all constraints
- Track changes to constraint parameters
- Record constraint violations and reasons

---

## References & Further Reading

- Cornuejols, G., & Tütüncü, R. (2006). "Optimization Methods in Finance". Cambridge University Press.
- Boyd, S., & Vandenberghe, L. (2004). "Convex Optimization". Cambridge University Press.
- UCITS Directive: https://www.esma.europa.eu/policy-rules/ucits
- Investment Company Act of 1940: https://www.sec.gov/spotlight/40act.shtml
