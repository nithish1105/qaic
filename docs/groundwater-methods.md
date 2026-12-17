# Q-WATER AP — Hydrogeological Analytics & Recharge Estimation Methods

> **Core Scientific Guardrail:** A rise in groundwater level alone **does not** equal recharge volume. Recharge estimation requires documented aquifer storage parameters ($S_y$), aquifer area, recession correction, and uncertainty bounds. Where calibrated parameters are missing, Q-WATER AP refuses to compute a volume and displays trends only.

---

## 1. Water-Level Definitions & Station Time Series
For each piezometer / DWLR installation with surveyed benchmark elevation $Z_{\text{MP}}$ (meters above Mean Sea Level, m AMSL) and measured depth to water $D_{\text{WT}}$ (meters below measuring point / ground level):

$$H(t) = Z_{\text{MP}} - D_{\text{WT}}(t)$$

- **Pre-Monsoon vs Post-Monsoon Comparison:** Compares May (Pre-Monsoon) baseline depth against November (Post-Monsoon) depth for matching calendar years.
- **Long-Term Trend & Statistical Significance:** Computed on aggregated monthly/seasonal series via:
  1. **Ordinary Least Squares (OLS)** slope ($\text{m/yr}$, positive depth slope = falling water table; converted to elevation change $-\text{m/yr}$) and two-sided $t$-test $p$-value.
  2. **Non-parametric Mann-Kendall ($S$, $Z$-score, $p$) & Theil-Sen median slope**, robust against outliers and seasonal gaps. Trends with $p < 0.05$ and $n \ge 6$ intervals are tagged statistically significant.

---

## 2. Level-Change Surface Interpolation & Reliability
Spatial surfaces between two periods (or current anomaly) over district/mandal coordinates $(\lambda_i, \phi_i)$ support two explicit methods:
1. **Inverse Distance Weighting (IDW, $p = 2$):**
   $$\hat{z}(x_0) = \frac{\sum_{i=1}^k d(x_0, x_i)^{-2} z_i}{\sum_{i=1}^k d(x_0, x_i)^{-2}}$$
   Uncertainty is summarized using local station density and Leave-One-Out Cross-Validation (LOO-CV) RMSE.
2. **Ordinary Kriging (Isotropic Spherical Variogram):**
   Estimates spatial sill, range, and nugget empirically from station pairs and solves $\mathbf{K}\mathbf{w} = \mathbf{k}_0$ to output both predicted level change $\hat{z}(x_0)$ and Kriging standard error $\sigma_K(x_0)$.

**Station-Density Reliability Disclosure:** Grid outputs include station count, effective density ($\text{stations} / 100\text{ km}^2$), and an explicit `"unreliable_sparse_network"` warning whenever density $< 0.5 / 100\text{ km}^2$ or $< 3$ validated stations fall in scope.

---

## 3. Pumping, Canal-Seepage & Rainfall Signal Separation
Q-WATER AP applies transparent correlation diagnostics rather than unverified black-box attribution:
- **Rainfall-Response Signal:** Lagged cross-correlation ($0\text{–}30$ days) between gridded/gauge daily rainfall $P(t)$ and water-level rise $\Delta H^+(t)$.
- **Canal-Seepage Signal:** Correlation between nearby active canal discharge $Q_{\text{canal}}(t)$ and non-rainy-season water-level stabilization near command reaches.
- **Pumping Drawdown Proxy:** Residual dry-period decline after stripping rainfall lags and canal seepage terms.
- **Low-Evidence Refusal:** If overlapping validated observations are $< 10$ days or $|r| < 0.25$, attribution returns `"insufficient_data"` rather than fabricating shares.

---

## 4. Recharge Estimation Module (Strictly Caveated)

### Method A: Water-Table Fluctuation (WTF) with Recession Correction
Following GEC-2015 / Healy & Cook (2002):

$$\Delta H_{\text{corr}} = \left( H_{\text{post}} - H_{\text{pre}} \right) + \Delta H_{\text{rec}}$$

where $\Delta H_{\text{rec}} \ge 0$ projects the natural baseflow/pumping recession that would have occurred between $t_{\text{pre}}$ and $t_{\text{post}}$ without recharge, estimated from pre-monsoon dry-season recession slope.
Recharge volume over effective aquifer area $A$ with calibrated specific yield $S_y$ is:

$$R_{\text{MCM}} = \frac{A_{\text{ha}} \cdot 10^4 \cdot S_y \cdot \Delta H_{\text{corr}}}{10^6}$$

Uncertainty bounds $[R_{\text{low}}, R_{\text{high}}]$ propagate parameter tolerances $(S_y \pm \sigma_{S_y})$ and $(A \pm \sigma_A)$.

### Method B: Optional Soil-Water Balance (SWB)
Coupled to Prompt 5 Penman-Monteith $\text{ET}_c$ and daily rainfall:

$$R_{\text{SWB}} = \max\left(0,\; \sum P_t - \sum \text{ET}_{c,t} - Q_{\text{runoff},t} - \Delta \theta_t \right)$$

### Method C: Optional Canal-Seepage Component
Coupled to Prompt 4 validated canal edges (`loss_fraction` and measured or optimized delivery volume $Q_{\text{del}}$):

$$R_{\text{seep}} = k_{\text{recharge}} \cdot \sum_{\ell} \ell_{\text{loss}} \cdot Q_{\text{del},\ell}$$

### Missing-Parameter Blocking
If `specific_yield` or `aquifer_area_ha` is undefined or invalid in `aquifer_parameters`, the API returns `status: "parameters_missing"` with the list of missing parameters and outputs **zero recharge volume**.

---

## 5. Groundwater Stress Classification & Allocation Feedback Loop
Default thresholds (configurable & audited in `groundwater_stress_thresholds`):

| Category | Post-Monsoon Depth (m bgl) | Long-Term Trend | Operational Meaning |
| --- | --- | --- | --- |
| `safe` | $< 8.0$ m | Non-declining ($\ge -0.05$ m/yr) | Normal conjunctive balance |
| `semi_critical` | $8.0\text{–}12.0$ m | Mild decline ($0.05\text{–}0.15$ m/yr) | Monitor extraction & seepage |
| `critical` | $12.0\text{–}16.0$ m | Significant decline ($0.15\text{–}0.30$ m/yr) | Prioritized conjunctively in WSI |
| `over_exploited` | $> 16.0$ m | Steep decline ($> 0.30$ m/yr) | High stress weight in Prompt 5 WSI |
