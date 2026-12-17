# Q-WATER AP — 5-Minute Live Walkthrough Demo Script

> Seeded strictly in `APP_ENV=development` (`make seed-demo && cd server && .venv/bin/python -m app.cli seed-demo-walkthrough && .venv/bin/python -m app.cli seed-demo-transfer && .venv/bin/python -m app.cli seed-demo-iot`).

## 1. Public Experience & Interactive Map (`0:00 – 1:00`)
1. Open `/` (`http://localhost:3005`): showcase deep-ocean Three.js Krishna–Godavari topography, scroll choreography, reachability story, and instant switching across **EN / తెలుగు / हिन्दी / தமிழ்**.
2. Open `/map`: inspect administrative drill-down (State → Krishna District LGD `510` → Mandal → Manginapudi village polygon), toggle Rivers/Canals/Reservoirs/Water-Stress/Sensors layers, and test **"Find my village"**.

## 2. Mobile-First Farmer Portal (`1:00 – 2:30`)
1. Resize browser to **360px width** (mobile emulation) and open `/login?tab=farmer`.
2. Enter `+919876543210` → tap Request OTP → use the displayed local dev OTP banner → sign in to `/farmer`.
3. Show the **Approved Weekly Allocation** card (m³ + tanker equivalents), upstream reservoir/reach diagram, FAO-56 **"How is this calculated?"** explainer, and soil/groundwater cards.
4. Tap **Voice / Help Assistant**, ask in English or Telugu (*"Why does my village have a shortage?"* / *"మా గ్రామానికి ఎంత నీరు వస్తుంది?"*), noting grounded citation and `"Demo / Estimated data"` disclaimer.
5. Open `/farmer/request`, step through submitting an extra water request with an idempotent draft save + soil card scan upload.

## 3. Administrator Governance Portal (`2:30 – 5:00`)
1. Sign out and open `/login?tab=admin` → use the **Development Quick Login** (`water_admin` or `super_admin`).
2. **Overview (`/admin`)**: review Needs-Attention banner, Live-vs-Dead Prakasam Barrage gauges, Head/Middle/Tail reach bars, and latest events.
3. **Demand & Optimizer (`/admin/demand`, `/admin/optimizer`)**: show Dry/Normal/Wet FAO-56 crop water totals, queue a HiGHS MILP + simulated QAOA benchmark run, inspect Gini fairness & QUBO heatmap, and view rule-based binding-constraint explanations.
4. **Allocations & Approval (`/admin/allocations`)**: review safety checks, compare diff against current plan, approve with mandatory justification (and verify **Official Plan PDF** export).
5. **Inter-Basin Transfers & Sensors (`/admin/transfers`, `/admin/groundwater`)**: compare No-Transfer vs Balanced vs Source-Protected Godavari–Krishna scenarios (Pareto frontier + tribunal constraints), and inspect piezometer anomalies & water-table fluctuation estimates.
6. **Compliance (`/admin/audit`, `/admin/settings`)**: verify SHA-256 hash chain integrity (`Re-Verify Hash Chain`), inspect Failed Jobs & DLQ tab (`super_admin`).
