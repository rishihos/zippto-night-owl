-- Zippto Night Owl — the 12 required answers
-- Dialect: DuckDB. Run from the repository root after `python src/pipeline.py`.
-- Every query reads the cleaned, costed, experiment-tagged delivered-order table
-- at data/processed/delivered_orders.parquet, except Q10 and Q11 which
-- deliberately read the raw file so that the cleaning counts are auditable.
--
-- Definition anchors used below:
--   night        = hour in (0,1,2,3), i.e. [00:00, 04:00) IST
--   since_launch = timestamp >= 2026-09-28 00:00:00 IST (week 9)
--   refund_gmv   = negative refund attributed to the original delivered order
--   net_gmv      = gmv + refund_gmv
--   contribution_margin = net_revenue - rider_cost - packaging_cost - fixed_cost

-- @q 1
-- question: How many delivered orders are there after cleaning (all 16 weeks)?
SELECT COUNT(*) AS delivered_orders
FROM read_parquet('data/processed/delivered_orders.parquet');

-- @q 2
-- question: What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
SELECT
    city,
    ROUND(SUM(net_gmv), 2) AS net_gmv_inr,
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank
FROM read_parquet('data/processed/delivered_orders.parquet')
WHERE since_launch
GROUP BY city
ORDER BY net_gmv_inr DESC;

-- @q 3
-- question: What share of orders since launch are night orders (%)?
SELECT
    COUNT(*) AS delivered_orders_since_launch,
    COUNT(*) FILTER (WHERE night) AS night_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night) / COUNT(*), 2) AS night_share_pct
FROM read_parquet('data/processed/delivered_orders.parquet')
WHERE since_launch;

-- @q 4
-- question: What is the average order value (GMV) of night orders and of day orders since launch?
SELECT
    band,
    COUNT(*) AS delivered_orders,
    ROUND(AVG(gmv), 2) AS aov_gmv_inr,
    ROUND(SUM(gmv), 2) AS gmv_inr
FROM read_parquet('data/processed/delivered_orders.parquet')
WHERE since_launch
GROUP BY band
ORDER BY CASE band WHEN 'night' THEN 1 ELSE 2 END;

-- @q 5
-- question: What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?
SELECT
    band,
    COUNT(*) AS delivered_orders,
    COUNT(*) FILTER (WHERE on_time) AS on_time_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE on_time) / COUNT(*), 2) AS on_time_pct
FROM read_parquet('data/processed/delivered_orders.parquet')
WHERE since_launch
GROUP BY band
ORDER BY CASE band WHEN 'night' THEN 1 ELSE 2 END;

-- @q 6
-- question: What is the contribution margin per order for night and for day orders since launch (net revenue after discounts, minus rider cost, packaging and night store cost, including store-nights with no orders)?
SELECT
    band,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(net_revenue), 2) AS net_revenue_inr,
    ROUND(SUM(rider_cost), 2) AS rider_cost_inr,
    ROUND(SUM(packaging_cost), 2) AS packaging_cost_inr,
    ROUND(SUM(fixed_cost), 2) AS night_store_cost_inr,
    ROUND(SUM(contribution_margin), 2) AS contribution_margin_inr,
    ROUND(SUM(contribution_margin) / COUNT(*), 2) AS contribution_margin_per_order_inr
FROM read_parquet('data/processed/delivered_orders.parquet')
WHERE since_launch
GROUP BY band
ORDER BY CASE band WHEN 'night' THEN 1 ELSE 2 END;

-- @q 7
-- question: Which city has the most negative contribution margin per night order?
SELECT
    city,
    COUNT(*) AS night_orders,
    ROUND(SUM(contribution_margin), 2) AS contribution_margin_inr,
    ROUND(SUM(contribution_margin) / COUNT(*), 2) AS contribution_margin_per_night_order_inr
FROM read_parquet('data/processed/delivered_orders.parquet')
WHERE since_launch AND night
GROUP BY city
ORDER BY contribution_margin_per_night_order_inr ASC, city ASC
LIMIT 1;

-- @q 8
-- question: What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more?
WITH night_buyers AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM read_parquet('data/processed/delivered_orders.parquet')
    WHERE since_launch AND night
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_customers,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*), 2) AS repeat_rate_pct
FROM night_buyers;

-- @q 9
-- question: What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?
SELECT
    band,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(gmv), 2) AS gmv_inr,
    ROUND(-SUM(refund_gmv), 2) AS refunded_gmv_inr,
    ROUND(100.0 * -SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct
FROM read_parquet('data/processed/delivered_orders.parquet')
WHERE since_launch
GROUP BY band
ORDER BY CASE band WHEN 'night' THEN 1 ELSE 2 END;

-- @q 10
-- question: How many duplicate order rows did you remove?
SELECT
    COUNT(*) AS raw_rows,
    COUNT(DISTINCT order_id) AS unique_order_ids,
    COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_removed
FROM read_csv_auto('data/raw/orders.csv', all_varchar = true);

-- @q 11
-- question: How many raw rows have timestamps stamped in UTC?
SELECT
    COUNT(*) AS raw_rows_stamped_utc
FROM read_csv_auto('data/raw/orders.csv', all_varchar = true)
WHERE source_system = 'legacy_pos'
  AND created_at LIKE '%Z';

-- @q 12
-- question: Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift?
WITH assigned AS (
    SELECT experiment_group, COUNT(*) AS assigned_users
    FROM read_csv_auto('data/raw/experiment_assignment.csv')
    GROUP BY experiment_group
),
night_orders AS (
    SELECT a.experiment_group, COUNT(*) AS night_orders
    FROM read_parquet('data/processed/delivered_orders.parquet') AS d
    JOIN read_csv_auto('data/raw/experiment_assignment.csv') AS a
      ON d.customer_id = a.customer_id
    WHERE d.since_launch AND d.night
    GROUP BY a.experiment_group
),
calc AS (
    SELECT
        a.experiment_group,
        a.assigned_users,
        COALESCE(n.night_orders, 0) AS night_orders,
        COALESCE(n.night_orders, 0) * 1.0 / a.assigned_users AS orders_per_assigned_user
    FROM assigned AS a
    LEFT JOIN night_orders AS n USING (experiment_group)
)
SELECT
    experiment_group,
    assigned_users,
    night_orders,
    ROUND(orders_per_assigned_user, 6) AS orders_per_assigned_user,
    ROUND(
        100.0 * (
            (SELECT orders_per_assigned_user FROM calc WHERE experiment_group = 'free_delivery')
            / (SELECT orders_per_assigned_user FROM calc WHERE experiment_group = 'control')
            - 1
        ),
        2
    ) AS lift_pct
FROM calc
ORDER BY experiment_group;
