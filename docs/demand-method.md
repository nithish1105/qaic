# Q-WATER AP — Crop-Water Demand Calculation Method (FAO-56 Physics)

All demand figures delivered to downstream optimization in **Q-WATER AP** are grounded in the physics-based **FAO Irrigation and Drainage Paper 56** methodology implemented in [fao56.py](file:///Users/nithishkumarreddy/Documents/qaic/server/app/demand/fao56.py) and [engine.py](file:///Users/nithishkumarreddy/Documents/qaic/server/app/demand/engine.py). Machine-learning outputs never overwrite physics baseline numbers.

---

## 1. Daily Reference Evapotranspiration ($\text{ET}_0$)

### Primary Method: FAO-56 Penman-Monteith (Eq. 6)
When daily $T_{\min}$, $T_{\max}$, relative humidity ($\text{RH}$ or $\text{RH}_{\min}/\text{RH}_{\max}$), wind speed ($u_z$), and solar radiation ($R_s$ or sunshine hours) are available:

$$\text{ET}_0 = \frac{0.408 \, \Delta \, (R_n - G) + \gamma \, \frac{900}{T + 273} \, u_2 \, (e_s - e_a)}{\Delta + \gamma \, (1 + 0.34 \, u_2)} \qquad [\text{mm day}^{-1}]$$

Supporting equations implemented identically to Allen et al. (1998):
- **Mean temperature**: $T = (T_{\max} + T_{\min}) / 2$
- **Atmospheric pressure & psychrometric constant** (Eq. 7–8): $P = 101.3 \left(\frac{293 - 0.0065 z}{293}\right)^{5.26}$, $\gamma = 0.000665 P$
- **Saturation & actual vapour pressure** (Eq. 11–13, 17, 19): $e^\circ(T) = 0.6108 \exp\!\left(\frac{17.27 T}{T + 237.3}\right)$, $e_s = (e^\circ(T_{\max}) + e^\circ(T_{\min})) / 2$, slope $\Delta = \frac{4098 \, e^\circ(T)}{(T + 237.3)^2}$
- **Wind height adjustment to 2 m** (Eq. 47): $u_2 = u_z \frac{4.87}{\ln(67.8 z_w - 5.42)}$
- **Net radiation**: $R_n = (1 - 0.23) R_s - R_{nl}$ using solar declination $\delta$, sunset hour angle $\omega_s$, $R_a$ (Eq. 21), clear-sky $R_{so} = (0.75 + 2\times 10^{-5} z) R_a$ (Eq. 37), and Stefan-Boltzmann longwave balance $R_{nl}$ (Eq. 39, $\sigma = 4.903 \times 10^{-9}\text{ MJ K}^{-4}\text{ m}^{-2}\text{ day}^{-1}$). Ground heat flux $G = 0$ at daily timesteps.

### Fallback Method: Hargreaves-Samani (Eq. 52)
Whenever humidity or wind speed telemetry is missing (temperature-only stations), `compute_et0_penman_monteith` delegates explicitly to:

$$\text{ET}_0 = 0.408 \times 0.0023 \, (T_{\text{mean}} + 17.8) \, (T_{\max} - T_{\min})^{0.5} \, R_a$$

Records computed via fallback are stamped `et0_method="hargreaves_samani"` and `et0_confidence="low_temp_only"`.

---

## 2. Growth-Stage Crop Coefficient ($K_c$) & Local Climate Adjustment

Four piecewise growth phases (`initial`, `development`, `mid`, `late`) define $K_c(d)$ for day $d$ after sowing:
1. **Initial ($0 \le d < L_{\text{ini}}$)**: constant $K_{c,\text{ini}}$.
2. **Development ($L_{\text{ini}} \le d < L_{\text{ini}} + L_{\text{dev}}$)**: linear ramp from $K_{c,\text{ini}}$ to adjusted $K_{c,\text{mid}}$.
3. **Mid-season ($L_{\text{ini}} + L_{\text{dev}} \le d < L_{\text{ini}} + L_{\text{dev}} + L_{\text{mid}}$)**: adjusted $K_{c,\text{mid}}$.
4. **Late ($d \ge L_{\text{ini}} + L_{\text{dev}} + L_{\text{mid}}$)**: linear ramp toward adjusted $K_{c,\text{end}}$.

Under non-standard wind ($u_2 \ne 2.0\text{ m/s}$) or minimum humidity ($\text{RH}_{\min} \ne 45\%$), FAO-56 Eq. 62 / Eq. 65 climate adjustments apply to $K_{c,\text{mid}}$ (and to $K_{c,\text{end}}$ when base $K_{c,\text{end}} \ge 0.45$):

$$K_{c,\text{adj}} = K_c + \left[0.04 (u_2 - 2.0) - 0.004 (\text{RH}_{\min} - 45.0)\right] \left(\frac{h}{3.0}\right)^{0.3}$$

Crop evapotranspiration per period of $N$ days: $\text{ET}_c = K_{c,\text{adj}} \cdot \text{ET}_0 \cdot N$.

---

## 3. Effective Rainfall ($P_e$) Methods

Two selectable methods exist (`effective_rain_method`):

1. **USDA SCS Method (`usda_scs`, default)**:
   Converts period rain $P$ over $N$ days into equivalent monthly rate $P_{\text{mo}} = P \cdot \frac{30.4}{N}$:
   $$P_{e,\text{mo}} = \begin{cases} \frac{P_{\text{mo}}(125 - 0.2 P_{\text{mo}})}{125} & P_{\text{mo}} \le 250 \\ 125 + 0.1 P_{\text{mo}} & P_{\text{mo}} > 250 \end{cases}, \qquad P_e = \min\!\left(P,\; P_{e,\text{mo}} \cdot \frac{N}{30.4}\right)$$

2. **Fixed Percentage Method (`fixed_percentage`)**:
   Applies an effective capture fraction (default `0.70`) above an interception/runoff threshold (default `5.0 mm`):
   $$P_e = \max(0,\; (P - P_{\text{threshold}}) \cdot f)$$

---

## 4. Net, Gross Field, At-Source Delivery & Non-Ag Demand

- **Paddy special requirements (`is_paddy=true`)**: adds configurable land-preparation puddling (`puddling_mm = 150 mm` across initial 2 weeks) plus deep percolation (`percolation_mm_day = 2.5 mm/day` during flooded initial–mid stages).
- **Net Irrigation Requirement (NIR)**: $\text{NIR} = \max(0, \text{ET}_c - P_e) + \text{Paddy\_Special}\; [\text{mm}]$
- **Gross Field Requirement (GFR)**: $\text{GFR} = \text{NIR} / E_a\; [\text{mm}]$, where field application efficiency $E_a$ defaults to `0.45` (paddy surface flood), `0.60` (cotton/sugarcane), `0.65`–`0.75` (groundnut/chilli/banana) and is admin-editable with audit logging.
- **At-Field Volume**: $\text{Field\_m3} = \sum_{\text{crop}} (\text{GFR}_{\text{crop}} \times 10 \times \text{Irrigated\_Area\_ha})$ (using $1\text{ mm} \times 1\text{ ha} = 10\text{ m}^3$).
- **At-Source Delivery Demand**: multiplies field demand by $1 / \prod (1 - l_i)$ from the Prompt 4 optimal canal delivery path (`validate.py` `compute_feasible_paths`), clamped cleanly so $\prod(1 - l_i) \ge 0.25$.
- **Higher-Priority Non-Agricultural Reserves**: village population $\times$ configurable LPCD (`55.0 LPCD` JJM rural drinking baseline), plus `livestock_m3_day` and `industrial_m3_day`, persisted as separate reserve fields (`non_ag_drinking_m3`, `non_ag_livestock_m3`, `non_ag_industrial_m3`).
- **Rainfall Uncertainty Scenarios**: evaluates `dry` (P20), `normal` (P50), and `wet` (P80) scenarios from historical multi-year rainfall distributions (defaulting to calibrated `0.55x`, `1.00x`, `1.40x` ratios when <3 years of historical rain are loaded).
