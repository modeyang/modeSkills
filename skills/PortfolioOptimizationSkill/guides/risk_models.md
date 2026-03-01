# Risk Models for Portfolio Optimization

## Overview

Risk models are fundamental to portfolio optimization. The quality of risk estimates directly impacts portfolio performance. This guide covers covariance estimation techniques, factor models, and robust risk modeling approaches.

## Table of Contents

1. [Sample Covariance Matrix](#sample-covariance-matrix)
2. [Shrinkage Estimators](#shrinkage-estimators)
3. [Factor Models](#factor-models)
4. [Exponential Weighting](#exponential-weighting)
5. [Robust Covariance Estimation](#robust-covariance-estimation)
6. [Covariance Prediction](#covariance-prediction)
7. [Practical Comparison](#practical-comparison)

---

## Sample Covariance Matrix

### Theory

**Sample covariance** is the unbiased estimator of the covariance matrix:

```
Σ = (1 / (n-1)) × Σ (r_i - μ̄)(r_i - μ̄)'

where:
r_i = returns vector for observation i
μ̄ = sample mean returns
n = number of observations
```

### Implementation

```python
import numpy as np
import pandas as pd

def sample_covariance(returns, annualization_factor=252):
    """
    Calculate sample covariance matrix

    Args:
        returns: DataFrame of asset returns (n_obs, n_assets)
        annualization_factor: Factor to annualize (252 for daily, 12 for monthly)

    Returns:
        Covariance matrix (n_assets, n_assets)
    """
    # Calculate covariance
    cov_matrix = returns.cov() * annualization_factor

    return cov_matrix.values
```

### Limitations

1. **Estimation error**: Requires n >> p (observations >> assets)
   - For 100 assets, need at least 500-1000 observations
   - With insufficient data, matrix is singular or unstable

2. **Extreme values**: Outliers disproportionately affect estimates

3. **Stationarity assumption**: Assumes risk relationships are constant over time

4. **No structure**: Ignores known relationships (sectors, factors)

---

## Shrinkage Estimators

### Theory

**Shrinkage** reduces estimation error by combining the sample covariance with a structured estimator:

```
Σ_shrink = δ × F + (1 - δ) × S

where:
δ = shrinkage intensity (0-1)
F = structured estimator (target)
S = sample covariance
```

### Ledoit-Wolf Shrinkage

**Target**: Constant correlation matrix

**Formula**:
```
F_ii = S_ii
F_ij = sqrt(S_ii × S_jj) × r̄

where:
r̄ = average off-diagonal correlation
```

```python
class LedoitWolfShrinkage:
    """
    Ledoit-Wolf shrinkage towards constant correlation matrix
    """

    def __init__(self):
        self.shrinkage_ = None
        self.covariance_ = None

    def fit(self, returns):
        """
        Fit Ledoit-Wolf shrinkage estimator

        Args:
            returns: DataFrame of returns (n_obs, n_assets)

        Returns:
            self
        """
        returns = returns.values
        n_obs, n_assets = returns.shape

        # Sample covariance
        sample_cov = np.cov(returns, rowvar=False)

        # Sample means
        sample_means = returns.mean(axis=0)

        # Calculate shrinkage intensity
        # (Simplified - full implementation is complex)

        # 1. Calculate average correlation
        corr_matrix = np.corrcoef(returns, rowvar=False)
        avg_corr = (np.sum(corr_matrix) - n_assets) / (n_assets * (n_assets - 1))

        # 2. Build target (constant correlation matrix)
        target = np.zeros((n_assets, n_assets))
        for i in range(n_assets):
            for j in range(n_assets):
                if i == j:
                    target[i, j] = sample_cov[i, i]
                else:
                    target[i, j] = np.sqrt(sample_cov[i, i] * sample_cov[j, j]) * avg_corr

        # 3. Estimate optimal shrinkage (simplified)
        # In practice, use: https://www.scikit-learn.org/stable/modules/generated/sklearn.covariance.LedoitWolf.html
        self.shrinkage_ = max(0.0, min(1.0, 0.1))  # Placeholder

        # 4. Shrinkage combination
        self.covariance_ = (
            self.shrinkage_ * target +
            (1 - self.shrinkage_) * sample_cov
        )

        return self

    def transform(self):
        """Return shrunk covariance matrix"""
        return self.covariance_
```

### Oracle Approximating Shrinkage (OAS)

**Improvement over Ledoit-Wolf**: Assumes data is Gaussian (better analytical solution)

```python
from sklearn.covariance import OAS

def oas_covariance(returns):
    """
    Oracle Approximating Shrinkage estimator

    Args:
        returns: DataFrame of returns

    Returns:
        Shrunk covariance matrix
    """
    oas = OAS()
    oas.fit(returns)
    return oas.covariance_
```

### Comparison: LW vs OAS

| Aspect | Ledoit-Wolf | OAS |
|--------|-------------|-----|
| Target | Constant correlation | Gaussian assumption |
| Shrinkage formula | Numerical estimation | Closed-form solution |
| Performance | Good for general data | Better for Gaussian data |
| Computational cost | Higher | Lower |

---

## Factor Models

### Theory

**Factor models** decompose asset returns into systematic (factor) and idiosyncratic components:

```
r = α + βF + ε

where:
r = asset returns
α = asset-specific alphas
β = factor loadings (n_assets, n_factors)
F = factor returns
ε = idiosyncratic returns (asset-specific)
```

**Covariance decomposition**:
```
Σ = βΣ_Fβ' + Σ_ε

where:
Σ_F = factor covariance matrix
Σ_ε = diagonal matrix of idiosyncratic variances
```

### CAPM (Single Factor)

```python
def capm_covariance(returns, market_returns, annualization_factor=252):
    """
    Covariance matrix from CAPM (single-factor model)

    Args:
        returns: Asset returns DataFrame (n_obs, n_assets)
        market_returns: Market returns Series (n_obs,)
        annualization_factor: Annualization factor

    Returns:
        CAPM-based covariance matrix
    """
    n_assets = returns.shape[1]

    # Estimate betas
    cov_with_market = returns.covwith(market_returns) * annualization_factor
    market_variance = market_returns.var() * annualization_factor
    betas = cov_with_market / market_variance

    # Estimate residual variances
    residuals = returns.values - np.outer(betas, market_returns.values).T
    residual_variances = np.var(residuals, axis=0) * annualization_factor

    # Build covariance matrix
    # Σ = ββ'σ²_m + diag(σ²_ε)
    capm_cov = np.outer(betas, betas) * market_variance
    np.fill_diagonal(capm_cov, np.diag(capm_cov) + residual_variances)

    return capm_cov
```

### Fama-French Multi-Factor Model

```python
def fama_french_covariance(returns, factor_returns, annualization_factor=252):
    """
    Covariance matrix from Fama-French multi-factor model

    Args:
        returns: Asset returns DataFrame (n_obs, n_assets)
        factor_returns: Factor returns DataFrame (n_obs, n_factors)
        annualization_factor: Annualization factor

    Returns:
        Fama-French based covariance matrix
    """
    n_assets = returns.shape[1]
    n_factors = factor_returns.shape[1]

    # Estimate factor loadings (betas) via OLS
    betas = []
    residual_variances = []

    for asset in returns.columns:
        asset_returns = returns[asset].values
        factor_data = factor_returns.values

        # Add constant for alpha
        X = np.column_stack([np.ones(len(asset_returns)), factor_data])

        # OLS regression
        beta_coeffs, _, _, _ = np.linalg.lstsq(X, asset_returns, rcond=None)

        # Extract betas (excluding alpha)
        asset_betas = beta_coeffs[1:]  # Exclude alpha
        betas.append(asset_betas)

        # Calculate residual variance
        predicted_returns = X @ beta_coeffs
        residuals = asset_returns - predicted_returns
        residual_var = np.var(residuals) * annualization_factor
        residual_variances.append(residual_var)

    betas = np.array(betas)

    # Factor covariance matrix
    factor_cov = factor_returns.cov() * annualization_factor

    # Build asset covariance matrix
    # Σ = βΣ_Fβ' + diag(σ²_ε)
    asset_cov = (betas @ factor_cov @ betas.T)
    np.fill_diagonal(asset_cov, np.diag(asset_cov) + np.array(residual_variances))

    return asset_cov
```

### Statistical Factor Models (PCA)

```python
from sklearn.decomposition import PCA

def pca_factor_model(returns, n_factors=5, annualization_factor=252):
    """
    Covariance matrix from PCA factor model

    Args:
        returns: Asset returns DataFrame (n_obs, n_assets)
        n_factors: Number of principal components to retain
        annualization_factor: Annualization factor

    Returns:
        PCA-based covariance matrix
    """
    n_obs, n_assets = returns.shape

    # Standardize returns
    returns_standardized = (returns - returns.mean()) / returns.std()

    # Fit PCA
    pca = PCA(n_components=n_factors)
    factor_loadings = pca.fit_transform(returns_standardized)

    # Factor returns (principal components)
    factor_returns = pca.components_.T * np.sqrt(pca.explained_variance_)

    # Factor covariance
    factor_cov = np.cov(factor_returns.T) * annualization_factor

    # Residual covariance (diagonal approximation)
    reconstructed_returns = factor_loadings @ factor_returns.T
    residuals = returns_standardized.values - reconstructed_returns
    residual_variances = np.var(residuals, axis=0) * annualization_factor

    # Build covariance matrix
    # Σ = βΣ_Fβ' + diag(σ²_ε)
    pca_cov = (factor_loadings @ factor_cov @ factor_loadings.T)
    np.fill_diagonal(pca_cov, np.diag(pca_cov) + residual_variances)

    return pca_cov
```

---

## Exponential Weighting

### Theory

**Exponential weighting** gives more weight to recent observations, capturing time-varying risk:

```
w_t = λ^(t-1) × (1 - λ) / (1 - λ^n)

where:
λ = decay factor (0.94-0.99 for daily data)
t = time period (1 = most recent)
n = total observations
```

### Implementation

```python
def exponential_covariance(returns, lambda_decay=0.94, annualization_factor=252):
    """
    Exponentially weighted covariance matrix

    Args:
        returns: DataFrame of returns (n_obs, n_assets)
        lambda_decay: Decay factor (0.94-0.99)
        annualization_factor: Annualization factor

    Returns:
        Exponentially weighted covariance matrix
    """
    returns = returns.values
    n_obs, n_assets = returns.shape

    # Calculate exponentially weighted mean
    weights = np.array([
        lambda_decay ** i * (1 - lambda_decay) / (1 - lambda_decay ** n_obs)
        for i in range(n_obs)
    ][::-1])  # Reverse to give most recent data highest weight

    # Weighted mean
    weighted_mean = np.average(returns, axis=0, weights=weights)

    # Weighted covariance
    weighted_returns = returns - weighted_mean
    ewm_cov = np.zeros((n_assets, n_assets))

    for i in range(n_assets):
        for j in range(n_assets):
            weighted_cov = np.average(
                weighted_returns[:, i] * weighted_returns[:, j],
                weights=weights
            )
            ewm_cov[i, j] = weighted_cov * annualization_factor

    return ewm_cov
```

### Pandas Built-in Method

```python
def exponential_covariance_pandas(returns, span=60, annualization_factor=252):
    """
    Exponential weighting using pandas EWM

    Args:
        returns: DataFrame of returns
        span: Span for exponential weighting (related to lambda via λ = 1 - 2/(span+1))
        annualization_factor: Annualization factor

    Returns:
        Latest exponentially weighted covariance matrix
    """
    # Calculate EWM covariance
    ewm_cov = returns.ewm(span=span).cov().iloc[-len(returns.columns):]

    # Annualize
    ewm_cov = ewm_cov * annualization_factor

    return ewm_cov.values
```

---

## Robust Covariance Estimation

### Minimum Covariance Determinant (MCD)

**Theory**: Find subset of observations that minimizes the determinant of the covariance matrix (robust to outliers).

```python
from sklearn.covariance import MinCovDet

def mcd_robust_covariance(returns, support_fraction=None, annualization_factor=252):
    """
    Minimum Covariance Determinant (MCD) robust estimator

    Args:
        returns: DataFrame of returns
        support_fraction: Fraction of data to include (default: min(n_obs, n_assets+1) / n_obs)
        annualization_factor: Annualization factor

    Returns:
        Robust covariance matrix
    """
    mcd = MinCovDet(support_fraction=support_fraction)
    mcd.fit(returns)

    robust_cov = mcd.covariance_ * annualization_factor

    return robust_cov
```

### Empirical Bayesian Shrinkage

**Theory**: Combine sample covariance with Bayesian prior that incorporates structure.

```python
def bayesian_shrinkage(returns, prior='diagonal', shrinkage='auto'):
    """
    Bayesian shrinkage covariance estimator

    Args:
        returns: DataFrame of returns
        prior: Type of prior ('diagonal', 'identity', 'constant_correlation')
        shrinkage: Shrinkage intensity ('auto' or float 0-1)

    Returns:
        Shrunk covariance matrix
    """
    n_obs, n_assets = returns.shape
    sample_cov = returns.cov().values * 252

    # Build prior
    if prior == 'diagonal':
        prior_cov = np.diag(np.diag(sample_cov))
    elif prior == 'identity':
        prior_cov = np.eye(n_assets)
    elif prior == 'constant_correlation':
        # Build constant correlation prior (Ledoit-Wolf style)
        avg_var = np.trace(sample_cov) / n_assets
        prior_cov = np.full((n_assets, n_assets), avg_var)
        np.fill_diagonal(prior_cov, np.diag(sample_cov))

    # Estimate shrinkage (simplified)
    if shrinkage == 'auto':
        # Rule of thumb: n_assets / (n_assets + n_obs)
        shrinkage = n_assets / (n_assets + n_obs)

    # Shrinkage combination
    shrunk_cov = shrinkage * prior_cov + (1 - shrinkage) * sample_cov

    return shrunk_cov
```

---

## Covariance Prediction

### GARCH Models

**Theory**: Model volatility clustering and time-varying variance.

```python
from arch import arch_model

def garch_covariance(returns, p=1, q=1, annualization_factor=252):
    """
    Multivariate G covariance estimation (univariate GARCH for each asset)

    Args:
        returns: DataFrame of returns
        p: GARCH lag order
        q: ARCH lag order
        annualization_factor: Annualization factor

    Returns:
        Conditional covariance matrix
    """
    n_assets = returns.shape[1]
    conditional_variances = []

    for asset in returns.columns:
        # Fit GARCH(p, q) model
        asset_returns = returns[asset].values * 100  # Scale for convergence
        model = arch_model(asset_returns, vol='Garch', p=p, q=q)
        fitted_model = model.fit(disp='off')

        # Get last conditional variance
        last_variance = fitted_model.conditional_volatility[-1] ** 2
        conditional_variances.append(last_variance / 10000)  # Rescale

    # Assume constant correlations (simplified)
    conditional_corr = returns.corr()
    conditional_std = np.sqrt(np.array(conditional_variances))

    # Build covariance matrix: D * R * D
    conditional_cov = np.diag(conditional_std) @ conditional_corr.values @ np.diag(conditional_std)
    conditional_cov = conditional_cov * annualization_factor

    return conditional_cov
```

### Dynamic Conditional Correlation (DCC-GARCH)

**Theory**: Model both time-varying volatilities and correlations.

```python
def dcc_garch(returns, p=1, q=1):
    """
    Dynamic Conditional Correlation GARCH

    Note: Full implementation requires specialized libraries (e.g., rmgarch in R)
    This is a simplified placeholder

    Args:
        returns: DataFrame of returns
        p, q: GARCH orders

    Returns:
        DCC-GARCH conditional covariance matrix
    """
    # Placeholder - in practice, use:
    # - R: rmgarch package
    # - Python: dccgarch or similar libraries

    # Simplified approach: Exponential weighting + GARCH variances
    from scipy.optimize import minimize

    # ... (complex implementation omitted for brevity)

    pass
```

---

## Practical Comparison

### Simulation Study

```python
def compare_risk_models(returns, true_covariance=None):
    """
    Compare different risk model estimators

    Args:
        returns: Simulated or real returns
        true_covariance: True covariance (if simulated)

    Returns:
        DataFrame with comparison metrics
    """
    models = {
        'Sample': sample_covariance(returns),
        'Ledoit-Wolf': LedoitWolfShrinkage().fit(returns).transform(),
        'OAS': oas_covariance(returns),
        'Exponential': exponential_covariance(returns, lambda_decay=0.97),
        'MCD': mcd_robust_covariance(returns),
        'PCA(5)': pca_factor_model(returns, n_factors=5)
    }

    results = []

    for name, cov_estimate in models.items():
        # Calculate metrics
        n_assets = cov_estimate.shape[0]

        # Condition number (stability)
        cond_number = np.linalg.cond(cov_estimate)

        # Frobenius norm (if true covariance known)
        if true_covariance is not None:
            error = np.linalg.norm(cov_estimate - true_covariance, 'fro')
        else:
            error = None

        # Negative eigenvalues (invalid matrices)
        eigenvalues = np.linalg.eigvalsh(cov_estimate)
        n_negative = np.sum(eigenvalues < 0)

        results.append({
            'Model': name,
            'Condition_Number': cond_number,
            'Frobenius_Error': error,
            'Negative_Eigenvalues': n_negative,
            'Min_Eigenvalue': eigenvalues.min(),
            'Max_Eigenvalue': eigenvalues.max()
        })

    return pd.DataFrame(results).set_index('Model')
```

### Performance Characteristics

| Model | Stability | Accuracy | Computational Cost | Best For |
|-------|-----------|----------|-------------------|----------|
| Sample | Low (singular for p>n) | High (with sufficient data) | Low | Large datasets, few assets |
| Ledoit-Wolf | High | Medium | Medium | General use, balanced |
| OAS | High | Medium (Gaussian) | Low | Normal distributions |
| Exponential | Medium | Medium (time-varying) | Low | Short-term risk, regime changes |
| MCD | High | High (with outliers) | High | Data with outliers/crashes |
| Factor Models | High | Medium (factor misspecification) | Medium-High | Large asset universes, structured data |
| PCA | High | Medium | Medium | Dimensionality reduction, latent factors |
| GARCH | Medium | High (time-varying) | Very High | Short-term volatility forecasting |

### Selection Guidelines

```python
def select_risk_model(returns, n_obs, n_assets, data_quality='good'):
    """
    Automated risk model selection

    Args:
        returns: Returns DataFrame
        n_obs: Number of observations
        n_assets: Number of assets
        data_quality: 'good', 'noisy', 'outliers'

    Returns:
        Selected covariance matrix and model name
    """
    ratio = n_obs / n_assets

    # Decision tree
    if ratio > 5:
        # Sufficient data
        if data_quality == 'outliers':
            cov_matrix = mcd_robust_covariance(returns)
            model_name = 'MCD'
        elif data_quality == 'noisy':
            cov_matrix = LedoitWolfShrinkage().fit(returns).transform()
            model_name = 'Ledoit-Wolf'
        else:
            cov_matrix = sample_covariance(returns)
            model_name = 'Sample'
    elif ratio > 2:
        # Moderate data
        cov_matrix = LedoitWolfShrinkage().fit(returns).transform()
        model_name = 'Ledoit-Wolf'
    else:
        # Insufficient data
        if n_assets > 50:
            # Large universe - use factor model
            cov_matrix = pca_factor_model(returns, n_factors=min(10, n_assets//5))
            model_name = 'PCA Factor Model'
        else:
            # Small universe - use strong shrinkage
            cov_matrix = oas_covariance(returns)
            model_name = 'OAS'

    return cov_matrix, model_name
```

---

## Best Practices

### 1. Data Requirements
- **Minimum**: 3× as many observations as assets (3 years daily for 100 assets)
- **Better**: 5-10× as many observations
- **For factor models**: Can work with fewer (n_obs > n_factors)

### 2. Handling Missing Data
```python
def handle_missing_returns(returns, method='pairwise'):
    """
    Handle missing values in returns

    Args:
        returns: DataFrame with potential NaN values
        method: 'pairwise', 'drop', 'fill'

    Returns:
        Clean returns DataFrame
    """
    if method == 'pairwise':
        # Use pairwise complete observations for covariance
        # (pandas default behavior for .cov())
        return returns
    elif method == 'drop':
        # Drop rows with any missing values
        return returns.dropna()
    elif method == 'fill':
        # Forward fill, then backward fill
        return returns.fillna(method='ffill').fillna(method='bfill')
```

### 3. Regularization
```python
def regularize_covariance(cov_matrix, epsilon=1e-6):
    """
    Ensure covariance matrix is positive definite

    Args:
        cov_matrix: Covariance matrix
        epsilon: Small value to add to diagonal

    Returns:
        Regularized covariance matrix
    """
    # Add small value to diagonal if not positive definite
    eigenvalues = np.linalg.eigvalsh(cov_matrix)

    if eigenvalues.min() <= 0:
        cov_matrix = cov_matrix + epsilon * np.eye(cov_matrix.shape[0])

    return cov_matrix
```

### 4. Scaling and Normalization
```python
def scale_risk_model(cov_matrix, target_volatility=0.15):
    """
    Scale covariance to target portfolio volatility

    Args:
        cov_matrix: Covariance matrix
        target_volatility: Target annual volatility (e.g., 0.15 = 15%)

    Returns:
        Scaled covariance matrix
    """
    # Equal-weight portfolio volatility
    n_assets = cov_matrix.shape[0]
    equal_weights = np.array([1/n_assets] * n_assets)

    current_volatility = np.sqrt(
        np.dot(equal_weights.T, np.dot(cov_matrix, equal_weights))
    )

    # Scale factor
    scale_factor = (target_volatility / current_volatility) ** 2

    scaled_cov = cov_matrix * scale_factor

    return scaled_cov
```

---

## References & Further Reading

- Ledoit, O., & Wolf, M. (2004). "A Well-Conditioned Estimator for Large-Dimensional Covariance Matrices". Journal of Multivariate Analysis.
- Chen, Y., Wiesel, A., & Hero, A. O. (2011). "Shrinkage Estimation of High-Dimensional Covariance Matrices". IEEE Signal Processing Magazine.
- Fan, J., Fan, Y., & Lv, J. (2008). "High-Dimensional Covariance Matrix Estimation Using a Factor Model". Journal of Econometrics.
- Engle, R. (2002). "Dynamic Conditional Correlation: A Simple Class of Multivariate Generalized Autoregressive Conditional Heteroskedasticity Models". Journal of Business & Economic Statistics.
- Rousseeuw, P. J. (1984). "Least Median of Squares Regression". Journal of the American Statistical Association (MCD foundation).
