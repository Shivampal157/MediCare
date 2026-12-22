# FinTech Fraud Detection ML Report (SQL Window Features + Cost-Sensitive Thresholding)

- **Dataset:** `30,000` chronological digital payment transactions (`2.73%` fraud rate)
- **Temporal Split (No Leakage):** Train `21,000` / Val `4,500` / Test `4,500` (`126` test frauds)
- **Baseline Loss (No Fraud Model):** `$21,340.36` | **FP Review Friction:** `$8.00`/alert
- **Best Model (by PR-AUC):** `logistic_regression` (`PR-AUC = 0.2609`)

## Model Comparison (Held-Out Future Test Set)

| Model | ROC-AUC | PR-AUC | F1 @0.5 | Cost @0.5 ($) | Opt Thr | Recall @Opt | Precision @Opt | FPR @Opt | Cost @Opt ($) | Savings vs None |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `logistic_regression` | 0.8008 | 0.2609 | 0.1448 | $11,357.18 | 0.740 | 0.4286 | 0.2134 | 0.0455 | $9,818.87 | 54.0% |
| `hist_gradient_boosting` | 0.7941 | 0.2009 | 0.1620 | $9,594.15 | 0.590 | 0.5000 | 0.1329 | 0.0940 | $9,894.29 | 53.6% |
| `mlp_neural_net` | 0.6778 | 0.1449 | 0.1818 | $15,156.86 | 0.500 | 0.2302 | 0.1503 | 0.0375 | $15,156.86 | 29.0% |

## Top Feature Importances (Permutation PR-AUC Drop on `logistic_regression`)

| Feature | PR-AUC Drop |
| --- | ---: |
| `is_cross_border` | 0.14562 |
| `is_new_device` | 0.12561 |
| `merchant_category` | 0.06753 |
| `tx_amount` | 0.04660 |
| `is_night_tx` | 0.04019 |
| `geo_distance_km` | 0.01870 |
| `account_age_days` | 0.01417 |
| `amount_to_user_avg_ratio` | 0.00656 |
