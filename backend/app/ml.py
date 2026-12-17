"""Model evaluation accepts observed history only; it never fabricates training rows."""
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split


def evaluate_models(observations: list[dict]) -> dict:
    if len(observations) < 8:
        raise ValueError("At least 8 validated historical observations are required for holdout evaluation")
    x, y = [], []
    for row in observations:
        required = ("et0_mm_day", "rainfall_mm", "soil_moisture_pct", "area_ha", "demand_m3")
        if any(k not in row or row[k] is None for k in required):
            raise ValueError(f"Each record must include observed values: {', '.join(required)}")
        x.append([float(row[k]) for k in required[:-1]])
        y.append(float(row["demand_m3"]))
    x_train, x_test, y_train, y_test = train_test_split(x, y, test_size=0.25, random_state=42)
    results = {}
    for name, model in (("linear_regression", LinearRegression()),
                        ("random_forest", RandomForestRegressor(n_estimators=200, min_samples_leaf=2, random_state=42))):
        model.fit(x_train, y_train)
        pred = model.predict(x_test)
        results[name] = {"mae_m3": round(float(mean_absolute_error(y_test, pred)), 3),
                         "rmse_m3": round(float(mean_squared_error(y_test, pred) ** 0.5), 3),
                         "r2": round(float(r2_score(y_test, pred)), 4), "holdout_count": len(y_test)}
    return {"features": ["et0_mm_day", "rainfall_mm", "soil_moisture_pct", "area_ha"],
            "target": "observed crop water demand (m³)", "training_count": len(x_train), "test_count": len(x_test),
            "results": results, "notice": "Model outputs are estimates and depend on the supplied observed data; no synthetic records were added."}
