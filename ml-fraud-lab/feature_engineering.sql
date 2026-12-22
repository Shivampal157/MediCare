-- SQL Window-Function Feature Engineering for Digital Payments Fraud Detection
-- Computes point-in-time behavioral, velocity, and risk-ratio features with NO future leakage.

WITH tx_ordered AS (
    SELECT
        tx_id,
        user_id,
        merchant_category,
        payment_method,
        tx_amount,
        tx_timestamp,
        hour_of_day,
        is_cross_border,
        is_new_device,
        geo_distance_km,
        account_age_days,
        is_fraud,

        -- Previous transaction timestamp & amount for velocity calculation
        LAG(tx_timestamp) OVER (
            PARTITION BY user_id ORDER BY tx_timestamp ASC, tx_id ASC
        ) AS prev_tx_ts,

        -- Expanding user baseline (ONLY prior transactions -> prevents target/future leakage)
        COALESCE(
            AVG(tx_amount) OVER (
                PARTITION BY user_id
                ORDER BY tx_timestamp ASC, tx_id ASC
                ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
            ),
            tx_amount
        ) AS user_prior_avg_amount,

        COUNT(*) OVER (
            PARTITION BY user_id
            ORDER BY tx_timestamp ASC, tx_id ASC
            ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
        ) AS user_prior_tx_count,

        -- Rolling count of transactions in prior 5 events for burst detection
        SUM(tx_amount) OVER (
            PARTITION BY user_id
            ORDER BY tx_timestamp ASC, tx_id ASC
            ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING
        ) AS user_last5_spend
    FROM transactions
)
SELECT
    tx_id,
    user_id,
    merchant_category,
    payment_method,
    tx_amount,
    tx_timestamp,
    hour_of_day,
    CASE WHEN hour_of_day BETWEEN 0 AND 5 THEN 1 ELSE 0 END AS is_night_tx,
    is_cross_border,
    is_new_device,
    geo_distance_km,
    account_age_days,
    user_prior_tx_count,
    ROUND(tx_amount / CASE WHEN user_prior_avg_amount < 1.0 THEN 1.0 ELSE user_prior_avg_amount END, 4) AS amount_to_user_avg_ratio,
    ROUND(COALESCE(user_last5_spend, 0.0), 2) AS user_last5_spend,
    CASE
        WHEN prev_tx_ts IS NULL THEN 999999.0
        ELSE ROUND((tx_timestamp - prev_tx_ts) / 60.0, 2)
    END AS mins_since_last_tx,
    is_fraud
FROM tx_ordered
ORDER BY tx_timestamp ASC, tx_id ASC;
