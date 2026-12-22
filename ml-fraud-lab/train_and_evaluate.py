"""End-to-End Payment Fraud Detection Pipeline (PayPal-Domain ML Portfolio Lab).

Steps:
1. Generates a realistic, imbalanced 30,000-tx synthetic digital payments dataset into SQLite
   with non-linear fraud risk interactions (device novelty x cross-border, velocity bursts,
   new-account high-amount spikes) and label noise.
2. Runs point-in-time SQL window-function feature engineering (`feature_engineering.sql`).
3. Performs strict TEMPORAL split (70% train / 15% validation / 15% future test — zero leakage).
4. Compares 3 model families:
   - Logistic Regression (class-weighted linear baseline)
   - HistGradientBoostingClassifier (regularized boosting model)
   - MLPClassifier (feed-forward Neural Network trained with train-only minority oversampling)
5. Tunes decision threshold on VALIDATION set to minimize Expected Business Cost:
   Total Cost = sum(tx_amount for FN) + count(FP) * review_friction_cost
6. Evaluates on held-out FUTURE TEST set + computes Permutation Feature Importance.
7. Saves JSON + Markdown evaluation reports under `ml-fraud-lab/reports/`.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "data" / "payments.db"
SQL_PATH = ROOT / "feature_engineering.sql"
REPORTS_DIR = ROOT / "reports"

FP_FRICTION_COST_USD = 8.0


def generate_payments_db(n_tx: int = 30000, n_users: int = 1800, seed: int = 42) -> None:
    rng = np.random.default_rng(seed)
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    user_ids = rng.integers(1, n_users + 1, size=n_tx)
    user_base_spend = rng.lognormal(mean=4.0, sigma=0.65, size=n_users + 1)
    user_account_age = rng.integers(3, 1400, size=n_users + 1)

    base_ts = 1760000000
    deltas = rng.exponential(scale=180.0, size=n_tx).astype(int)
    timestamps = base_ts + np.cumsum(deltas)
    hours = ((timestamps // 3600) % 24).astype(int)

    merchant_cats = rng.choice(
        ["groceries", "ecommerce", "travel", "crypto_giftcard", "utilities", "digital_goods"],
        size=n_tx,
        p=[0.27, 0.27, 0.12, 0.09, 0.15, 0.10],
    )
    pay_methods = rng.choice(
        ["card", "upi_bank", "wallet", "bnpl"],
        size=n_tx,
        p=[0.42, 0.30, 0.20, 0.08],
    )

    is_cross_border = rng.binomial(1, 0.11, size=n_tx)
    is_new_device = rng.binomial(1, 0.10, size=n_tx)
    geo_distance = np.where(
        is_cross_border == 1,
        rng.gamma(shape=3.0, scale=480.0, size=n_tx),
        rng.gamma(shape=1.4, scale=18.0, size=n_tx),
    )

    amount_mult = rng.lognormal(mean=0.0, sigma=0.55, size=n_tx)
    high_risk_spike = (rng.random(size=n_tx) < 0.06).astype(float) * rng.uniform(3.5, 9.0, size=n_tx)
    tx_amount = np.round(user_base_spend[user_ids] * (amount_mult + high_risk_spike), 2)
    account_age = user_account_age[user_ids]

    amt_ratio = tx_amount / np.maximum(user_base_spend[user_ids], 1.0)
    is_night = ((hours >= 0) & (hours <= 5)).astype(float)
    is_risky_cat = np.isin(merchant_cats, ["crypto_giftcard", "digital_goods"]).astype(float)
    is_new_acct = (account_age < 45).astype(float)

    # Non-linear fraud risk interactions realistic for card-not-present / wallet fraud
    logit = (
        -5.60
        + 1.35 * is_new_device
        + 1.10 * is_cross_border
        + 1.55 * (is_new_device * is_cross_border)       # Non-linear account takeover signal
        + 0.70 * is_night
        + 1.05 * is_risky_cat
        + 0.90 * (is_risky_cat * (amt_ratio > 2.5))      # High-value crypto/digital spike
        + 0.85 * is_new_acct
        + 0.55 * np.clip(np.log1p(amt_ratio), 0, 3.5)
        + 0.0005 * np.clip(geo_distance, 0, 2500)
        + rng.normal(0.0, 0.55, size=n_tx)
    )
    prob = 1.0 / (1.0 + np.exp(-logit))
    is_fraud = (rng.random(size=n_tx) < prob).astype(int)

    df = pd.DataFrame({
        "tx_id": np.arange(1, n_tx + 1),
        "user_id": user_ids,
        "merchant_category": merchant_cats,
        "payment_method": pay_methods,
        "tx_amount": tx_amount,
        "tx_timestamp": timestamps,
        "hour_of_day": hours,
        "is_cross_border": is_cross_border,
        "is_new_device": is_new_device,
        "geo_distance_km": np.round(geo_distance, 2),
        "account_age_days": account_age,
        "is_fraud": is_fraud,
    })

    with sqlite3.connect(str(DB_PATH)) as conn:
        df.to_sql("transactions", conn, if_exists="replace", index=False)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_user_ts ON transactions(user_id, tx_timestamp)")


def load_sql_features() -> pd.DataFrame:
    sql = SQL_PATH.read_text(encoding="utf-8")
    with sqlite3.connect(str(DB_PATH)) as conn:
        return pd.read_sql_query(sql, conn)


def oversample_minority_train(X: pd.DataFrame, y: np.ndarray, target_pos_ratio: float = 0.25, seed: int = 42) -> tuple[pd.DataFrame, np.ndarray]:
    """Train-only minority oversampling so MLP learns fraud boundary without val/test leakage."""
    rng = np.random.default_rng(seed)
    pos_idx = np.where(y == 1)[0]
    neg_idx = np.where(y == 0)[0]
    desired_pos = int(len(neg_idx) * target_pos_ratio / (1.0 - target_pos_ratio))
    sampled_pos = rng.choice(pos_idx, size=max(len(pos_idx), desired_pos), replace=True)
    all_idx = np.concatenate([neg_idx, sampled_pos])
    rng.shuffle(all_idx)
    return X.iloc[all_idx], y[all_idx]


def find_optimal_cost_threshold(y_true: np.ndarray, probs: np.ndarray, amounts: np.ndarray) -> tuple[float, float]:
    best_thr = 0.5
    best_cost = float("inf")
    for thr in np.linspace(0.05, 0.90, 86):
        preds = (probs >= thr).astype(int)
        fn_cost = float(amounts[(y_true == 1) & (preds == 0)].sum())
        fp_cost = float(((y_true == 0) & (preds == 1)).sum() * FP_FRICTION_COST_USD)
        total_cost = fn_cost + fp_cost
        if total_cost < best_cost:
            best_cost = total_cost
            best_thr = float(thr)
    return round(best_thr, 3), round(best_cost, 2)


def run_pipeline() -> dict[str, Any]:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    generate_payments_db()
    df = load_sql_features()

    num_features = [
        "tx_amount",
        "hour_of_day",
        "is_night_tx",
        "is_cross_border",
        "is_new_device",
        "geo_distance_km",
        "account_age_days",
        "user_prior_tx_count",
        "amount_to_user_avg_ratio",
        "user_last5_spend",
        "mins_since_last_tx",
    ]
    cat_features = ["merchant_category", "payment_method"]
    feature_cols = num_features + cat_features

    n = len(df)
    i_train = int(n * 0.70)
    i_val = int(n * 0.85)

    train_df = df.iloc[:i_train]
    val_df = df.iloc[i_train:i_val]
    test_df = df.iloc[i_val:]

    X_train, y_train = train_df[feature_cols], train_df["is_fraud"].to_numpy()
    X_val, y_val = val_df[feature_cols], val_df["is_fraud"].to_numpy()
    X_test, y_test = test_df[feature_cols], test_df["is_fraud"].to_numpy()
    val_amt = val_df["tx_amount"].to_numpy()
    test_amt = test_df["tx_amount"].to_numpy()

    def make_preprocessor(scale_numeric: bool = True) -> ColumnTransformer:
        return ColumnTransformer([
            ("num", StandardScaler() if scale_numeric else "passthrough", num_features),
            ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), cat_features),
        ])

    X_train_os, y_train_os = oversample_minority_train(X_train, y_train)

    model_specs = [
        (
            "logistic_regression",
            Pipeline([
                ("prep", make_preprocessor(scale_numeric=True)),
                ("clf", LogisticRegression(max_iter=800, class_weight="balanced", C=0.5)),
            ]),
            X_train,
            y_train,
        ),
        (
            "hist_gradient_boosting",
            Pipeline([
                ("prep", make_preprocessor(scale_numeric=False)),
                ("clf", HistGradientBoostingClassifier(
                    max_depth=4,
                    learning_rate=0.05,
                    max_iter=200,
                    min_samples_leaf=40,
                    l2_regularization=2.5,
                    class_weight="balanced",
                    random_state=42,
                )),
            ]),
            X_train,
            y_train,
        ),
        (
            "mlp_neural_net",
            Pipeline([
                ("prep", make_preprocessor(scale_numeric=True)),
                ("clf", MLPClassifier(
                    hidden_layer_sizes=(64, 32),
                    activation="relu",
                    alpha=1e-2,
                    max_iter=50,
                    early_stopping=True,
                    n_iter_no_change=6,
                    random_state=42,
                )),
            ]),
            X_train_os,
            y_train_os,
        ),
    ]

    results: dict[str, dict[str, Any]] = {}
    best_model_name = ""
    best_pr_auc = -1.0
    best_pipe: Pipeline | None = None

    baseline_no_model_loss = round(float(test_amt[y_test == 1].sum()), 2)

    for name, pipe, fit_X, fit_y in model_specs:
        pipe.fit(fit_X, fit_y)
        val_probs = pipe.predict_proba(X_val)[:, 1]
        test_probs = pipe.predict_proba(X_test)[:, 1]

        opt_thr, _ = find_optimal_cost_threshold(y_val, val_probs, val_amt)
        preds_05 = (test_probs >= 0.5).astype(int)
        preds_opt = (test_probs >= opt_thr).astype(int)

        roc_auc = float(roc_auc_score(y_test, test_probs))
        pr_auc = float(average_precision_score(y_test, test_probs))
        tn, fp, fn, tp = confusion_matrix(y_test, preds_opt).ravel()

        fn_loss_05 = float(test_amt[(y_test == 1) & (preds_05 == 0)].sum())
        fp_loss_05 = float(((y_test == 0) & (preds_05 == 1)).sum() * FP_FRICTION_COST_USD)
        fn_loss_opt = float(test_amt[(y_test == 1) & (preds_opt == 0)].sum())
        fp_loss_opt = float(((y_test == 0) & (preds_opt == 1)).sum() * FP_FRICTION_COST_USD)

        results[name] = {
            "roc_auc": round(roc_auc, 4),
            "pr_auc": round(pr_auc, 4),
            "default_thr_0_5_f1": round(float(f1_score(y_test, preds_05, zero_division=0)), 4),
            "default_thr_0_5_cost_usd": round(fn_loss_05 + fp_loss_05, 2),
            "optimal_cost_threshold": opt_thr,
            "precision_at_opt": round(float(precision_score(y_test, preds_opt, zero_division=0)), 4),
            "recall_at_opt": round(float(recall_score(y_test, preds_opt, zero_division=0)), 4),
            "f1_at_opt": round(float(f1_score(y_test, preds_opt, zero_division=0)), 4),
            "fpr_at_opt": round(float(fp / max(1, fp + tn)), 4),
            "cost_at_opt_usd": round(fn_loss_opt + fp_loss_opt, 2),
            "savings_vs_no_model_pct": round(100.0 * (baseline_no_model_loss - (fn_loss_opt + fp_loss_opt)) / max(1.0, baseline_no_model_loss), 1),
            "confusion_opt": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        }

        if pr_auc > best_pr_auc:
            best_pr_auc = pr_auc
            best_model_name = name
            best_pipe = pipe

    assert best_pipe is not None
    perm = permutation_importance(
        best_pipe, X_test, y_test,
        scoring="average_precision", n_repeats=5, random_state=42,
    )
    importance = sorted(
        [
            {"feature": col, "pr_auc_drop": round(float(imp), 5)}
            for col, imp in zip(feature_cols, perm.importances_mean)
        ],
        key=lambda x: -x["pr_auc_drop"],
    )

    report = {
        "dataset": {
            "total_transactions": int(n),
            "fraud_rate_pct": round(100.0 * float(df["is_fraud"].mean()), 2),
            "split": {"train": int(len(train_df)), "val": int(len(val_df)), "test": int(len(test_df))},
            "test_fraud_count": int(y_test.sum()),
            "test_no_model_fraud_loss_usd": baseline_no_model_loss,
            "fp_friction_cost_usd": FP_FRICTION_COST_USD,
        },
        "best_model": best_model_name,
        "models": results,
        "top_feature_importances": importance[:8],
    }

    (REPORTS_DIR / "fraud_eval_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    md = [
        "# FinTech Fraud Detection ML Report (SQL Window Features + Cost-Sensitive Thresholding)",
        "",
        f"- **Dataset:** `{n:,}` chronological digital payment transactions (`{report['dataset']['fraud_rate_pct']}%` fraud rate)",
        f"- **Temporal Split (No Leakage):** Train `{len(train_df):,}` / Val `{len(val_df):,}` / Test `{len(test_df):,}` (`{int(y_test.sum())}` test frauds)",
        f"- **Baseline Loss (No Fraud Model):** `${baseline_no_model_loss:,.2f}` | **FP Review Friction:** `${FP_FRICTION_COST_USD:.2f}`/alert",
        f"- **Best Model (by PR-AUC):** `{best_model_name}` (`PR-AUC = {best_pr_auc:.4f}`)",
        "",
        "## Model Comparison (Held-Out Future Test Set)",
        "",
        "| Model | ROC-AUC | PR-AUC | F1 @0.5 | Cost @0.5 ($) | Opt Thr | Recall @Opt | Precision @Opt | FPR @Opt | Cost @Opt ($) | Savings vs None |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for m_name, m in results.items():
        md.append(
            f"| `{m_name}` | {m['roc_auc']:.4f} | {m['pr_auc']:.4f} | {m['default_thr_0_5_f1']:.4f} | "
            f"${m['default_thr_0_5_cost_usd']:,.2f} | {m['optimal_cost_threshold']:.3f} | "
            f"{m['recall_at_opt']:.4f} | {m['precision_at_opt']:.4f} | {m['fpr_at_opt']:.4f} | "
            f"${m['cost_at_opt_usd']:,.2f} | {m['savings_vs_no_model_pct']:.1f}% |"
        )
    md += [
        "",
        f"## Top Feature Importances (Permutation PR-AUC Drop on `{best_model_name}`)",
        "",
        "| Feature | PR-AUC Drop |",
        "| --- | ---: |",
    ]
    for item in importance[:8]:
        md.append(f"| `{item['feature']}` | {item['pr_auc_drop']:.5f} |")

    (REPORTS_DIR / "fraud_eval_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    out = run_pipeline()
    print(f"Fraud ML Lab Complete — Best Model: {out['best_model']}")
    print(f"Dataset: {out['dataset']['total_transactions']} tx, fraud_rate={out['dataset']['fraud_rate_pct']}%, test_frauds={out['dataset']['test_fraud_count']}, no_model_loss=${out['dataset']['test_no_model_fraud_loss_usd']:.2f}")
    for m_name, m in out["models"].items():
        print(
            f"  {m_name:<24} ROC={m['roc_auc']:.4f} PR-AUC={m['pr_auc']:.4f} "
            f"OptThr={m['optimal_cost_threshold']:.3f} Recall={m['recall_at_opt']:.3f} "
            f"Prec={m['precision_at_opt']:.3f} Cost0.5=${m['default_thr_0_5_cost_usd']:.2f} "
            f"CostOpt=${m['cost_at_opt_usd']:.2f} Save={m['savings_vs_no_model_pct']:.1f}%"
        )
    print("Top Features:")
    for item in out["top_feature_importances"][:6]:
        print(f"  - {item['feature']}: {item['pr_auc_drop']:.5f}")
