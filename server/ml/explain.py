"""Exact Tree SHAP (Algorithm 2 / path-weighted Shapley decomposition) and Linear SHAP without numba dependency."""

from __future__ import annotations

from typing import Any

import numpy as np


def _tree_shap_single(tree: Any, x: np.ndarray) -> tuple[float, np.ndarray]:
    """Exact Tree SHAP (Lundberg et al., 2018 Algorithm 2) for a single sklearn DecisionTreeRegressor."""
    n_features = x.shape[0]
    phi = np.zeros(n_features, dtype=float)
    children_left = tree.children_left
    children_right = tree.children_right
    features = tree.feature
    thresholds = tree.threshold
    values = tree.value[:, 0, 0]
    node_samples = tree.weighted_n_node_samples

    def _extend(
        m: list[list[float]],
        unique_depth: int,
        p_z: float,
        p_o: float,
        p_i: int,
    ) -> list[list[float]]:
        out = [list(row) for row in m]
        out.append([float(p_i), p_z, p_o, 1.0 if unique_depth == 0 else 0.0])
        for i in range(unique_depth - 1, -1, -1):
            out[i + 1][3] += p_o * out[i][3] * (i + 1) / (unique_depth + 1)
            out[i][3] = p_z * out[i][3] * (unique_depth - i) / (unique_depth + 1)
        return out

    def _unwind(m: list[list[float]], unique_depth: int, path_index: int) -> list[list[float]]:
        pz = m[path_index][1]
        po = m[path_index][2]
        n_val = m[unique_depth][3]
        out = [[m[j][0], m[j][1], m[j][2], m[j][3]] for j in range(unique_depth)]
        if po != 0.0:
            for i in range(unique_depth - 1, -1, -1):
                t = out[i][3]
                out[i][3] = n_val * (unique_depth + 1) / ((i + 1) * po)
                n_val = t - out[i][3] * pz * (unique_depth - i) / (unique_depth + 1)
        else:
            for i in range(unique_depth - 1, -1, -1):
                out[i][3] = (out[i][3] * (unique_depth + 1)) / (pz * (unique_depth - i))
        for i in range(path_index, unique_depth):
            out[i][0] = m[i + 1][0]
            out[i][1] = m[i + 1][1]
            out[i][2] = m[i + 1][2]
        return out

    def _unwound_sum(m: list[list[float]], unique_depth: int, path_index: int) -> float:
        pz = m[path_index][1]
        po = m[path_index][2]
        n_val = m[unique_depth][3]
        total = 0.0
        if po != 0.0:
            for i in range(unique_depth - 1, -1, -1):
                t = n_val * (unique_depth + 1) / ((i + 1) * po)
                total += t
                n_val = m[i][3] - t * pz * (unique_depth - i) / (unique_depth + 1)
        else:
            for i in range(unique_depth - 1, -1, -1):
                total += (m[i][3] * (unique_depth + 1)) / (pz * (unique_depth - i))
        return total

    def _recurse(
        node: int,
        unique_depth: int,
        parent_unique_path: list[list[float]],
        p_z: float,
        p_o: float,
        p_i: int,
    ) -> None:
        m_cur = _extend(parent_unique_path, unique_depth, p_z, p_o, p_i)
        if children_left[node] < 0:  # Leaf
            v = float(values[node])
            for idx in range(1, unique_depth + 1):
                w = _unwound_sum(m_cur, unique_depth, idx)
                f_idx = int(m_cur[idx][0])
                fz, fo = m_cur[idx][1], m_cur[idx][2]
                phi[f_idx] += w * (fo - fz) * v
            return

        feat = int(features[node])
        thresh = float(thresholds[node])
        left = int(children_left[node])
        right = int(children_right[node])
        hot, cold = (left, right) if x[feat] <= thresh else (right, left)
        r_tot = float(node_samples[node])
        r_hot = float(node_samples[hot])
        r_cold = float(node_samples[cold])

        iz, io = 1.0, 1.0
        k_idx = next((idx for idx in range(1, unique_depth + 1) if int(m_cur[idx][0]) == feat), -1)
        next_depth = unique_depth
        if k_idx >= 0:
            iz, io = m_cur[k_idx][1], m_cur[k_idx][2]
            m_next = _unwind(m_cur, unique_depth, k_idx)
            next_depth -= 1
        else:
            m_next = m_cur

        _recurse(hot, next_depth + 1, m_next, iz * (r_hot / r_tot), io, feat)
        _recurse(cold, next_depth + 1, m_next, iz * (r_cold / r_tot), 0.0, feat)

    _recurse(0, 0, [], 1.0, 1.0, -1)
    base_val = float(values[0])
    return base_val, phi


def compute_tree_shap_values(
    model: Any,
    X: np.ndarray,
    *,
    max_samples: int = 200,
) -> tuple[float, np.ndarray]:
    """Compute exact Tree SHAP values for RandomForestRegressor or GradientBoostingRegressor."""
    X_arr = np.asarray(X, dtype=float)
    if len(X_arr) > max_samples:
        step = max(1, len(X_arr) // max_samples)
        X_sub = X_arr[::step][:max_samples]
    else:
        X_sub = X_arr

    n_samples, n_features = X_sub.shape
    shap_matrix = np.zeros((n_samples, n_features), dtype=float)
    base_total = 0.0

    # RandomForestRegressor
    if hasattr(model, "estimators_") and isinstance(model.estimators_, list) and not isinstance(model.estimators_[0], np.ndarray):
        trees = model.estimators_
        weight = 1.0 / len(trees)
        for est in trees:
            for row_i in range(n_samples):
                b, phi = _tree_shap_single(est.tree_, X_sub[row_i])
                if row_i == 0:
                    base_total += weight * b
                shap_matrix[row_i] += weight * phi
        return float(base_total), shap_matrix

    # GradientBoostingRegressor (array of shape (n_estimators, 1))
    if hasattr(model, "estimators_") and hasattr(model, "learning_rate"):
        lr = float(model.learning_rate)
        init_pred = float(model.init_.predict(X_sub[:1])[0]) if hasattr(model, "init_") else 0.0
        base_total = init_pred
        for stage in model.estimators_:
            est = stage[0]
            for row_i in range(n_samples):
                b, phi = _tree_shap_single(est.tree_, X_sub[row_i])
                if row_i == 0:
                    base_total += lr * b
                shap_matrix[row_i] += lr * phi
        return float(base_total), shap_matrix

    raise TypeError(f"Unsupported model type for Tree SHAP: {type(model)!r}")


def summarize_shap_global(
    shap_values: np.ndarray,
    feature_names: list[str],
) -> dict[str, dict[str, float]]:
    """Summarize mean |SHAP| and signed correlation direction per feature."""
    mean_abs = np.mean(np.abs(shap_values), axis=0)
    total = float(np.sum(mean_abs)) or 1.0
    summary: dict[str, dict[str, float]] = {}
    for fname, abs_v, col_vals in zip(feature_names, mean_abs, shap_values.T):
        summary[fname] = {
            "mean_abs_shap": round(float(abs_v), 4),
            "normalized_share": round(float(abs_v / total), 4),
            "mean_signed_shap": round(float(np.mean(col_vals)), 4),
        }
    return dict(sorted(summary.items(), key=lambda kv: kv[1]["mean_abs_shap"], reverse=True))
