# Zippto Night Owl — answer table

All answers use cleaned delivered orders only. Full executable SQL is in [`sql/queries.sql`](../sql/queries.sql); the same SQL is reproduced beside each answer below and in `outputs/answer_table.csv`.

| # | Question | Answer |
|---:|---|---|
| 1 | How many delivered orders are there after cleaning (all 16 weeks)? | 316,981 delivered orders after cleaning. |
| 2 | What is the net GMV (GMV minus refunds) by city since launch? Rank the cities. | Net GMV since launch, ranked: Bengaluru ₹3,21,23,771.74; Mumbai ₹2,91,64,027.49; Gurugram ₹1,70,17,372.66; Hyderabad ₹1,68,15,852.52. Total ₹9,51,21,024.41. |
| 3 | What share of orders since launch are night orders (%)? | 16.89% (29,343 of 173,726 delivered orders). |
| 4 | What is the average order value (GMV) of night orders and of day orders since launch? | Night ₹475.08; day ₹575.30. Night AOV is ₹100.22 lower. |
| 5 | What is the on-time % (delivered within the promised minutes) for night and for day orders since launch? | Night 80.31%; day 66.58% (night is 13.73 pp higher). |
| 6 | What is the contribution margin per order for night and for day orders since launch (net revenue after discounts, minus rider, packaging and night store cost, including store-nights with no orders)? | Night −₹24.36 per order; day +₹94.88 per order. Night variable contribution is +₹45.87 before ₹70.23 of store fixed cost per order. |
| 7 | Which city has the most negative contribution margin per night order? | Hyderabad: −₹54.67 per night order (total night contribution −₹2,76,700.42 on 5,061 orders). Gurugram is the close runner-up at −₹53.49. |
| 8 | What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more? | 85.72% (7,687 of 8,968 night customers placed 2 or more night orders). |
| 9 | What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch? | Night 2.72%; day 1.81% (refunded GMV attributed to the original delivered order). |
| 10 | How many duplicate order rows did you remove? | 3,702 duplicate rows removed (340,249 raw rows → 336,547 unique order_id rows). |
| 11 | How many raw rows have timestamps stamped in UTC? | 102,224 raw rows (30.04% of all raw rows; all legacy_pos rows end in Z). |
| 12 | Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift? | Free delivery: 0.7467 night orders per assigned user (15,754 / 21,098). Control: 0.6501 (13,589 / 20,902). Lift: +14.85%. |

## Queries used

### Q1 — How many delivered orders are there after cleaning (all 16 weeks)?

**Answer:** 316,981 delivered orders after cleaning.

<details><summary>SQL used for Q1</summary>

```sql
SELECT COUNT(*) AS delivered_orders
FROM read_parquet('data/processed/delivered_orders.parquet');
```

</details>

### Q2 — What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.

**Answer:** Net GMV since launch, ranked: Bengaluru ₹3,21,23,771.74; Mumbai ₹2,91,64,027.49; Gurugram ₹1,70,17,372.66; Hyderabad ₹1,68,15,852.52. Total ₹9,51,21,024.41.

<details><summary>SQL used for Q2</summary>

```sql
SELECT
    city,
    ROUND(SUM(net_gmv), 2) AS net_gmv_inr,
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank
FROM read_parquet('data/processed/delivered_orders.parquet')
WHERE since_launch
GROUP BY city
ORDER BY net_gmv_inr DESC;
```

</details>

### Q3 — What share of orders since launch are night orders (%)?

**Answer:** 16.89% (29,343 of 173,726 delivered orders).

<details><summary>SQL used for Q3</summary>

```sql
SELECT
    COUNT(*) AS delivered_orders_since_launch,
    COUNT(*) FILTER (WHERE night) AS night_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night) / COUNT(*), 2) AS night_share_pct
FROM read_parquet('data/processed/delivered_orders.parquet')
WHERE since_launch;
```

</details>

### Q4 — What is the average order value (GMV) of night orders and of day orders since launch?

**Answer:** Night ₹475.08; day ₹575.30. Night AOV is ₹100.22 lower.

<details><summary>SQL used for Q4</summary>

```sql
SELECT
    band,
    COUNT(*) AS delivered_orders,
    ROUND(AVG(gmv), 2) AS aov_gmv_inr,
    ROUND(SUM(gmv), 2) AS gmv_inr
FROM read_parquet('data/processed/delivered_orders.parquet')
WHERE since_launch
GROUP BY band
ORDER BY CASE band WHEN 'night' THEN 1 ELSE 2 END;
```

</details>

### Q5 — What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?

**Answer:** Night 80.31%; day 66.58% (night is 13.73 pp higher).

<details><summary>SQL used for Q5</summary>

```sql
SELECT
    band,
    COUNT(*) AS delivered_orders,
    COUNT(*) FILTER (WHERE on_time) AS on_time_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE on_time) / COUNT(*), 2) AS on_time_pct
FROM read_parquet('data/processed/delivered_orders.parquet')
WHERE since_launch
GROUP BY band
ORDER BY CASE band WHEN 'night' THEN 1 ELSE 2 END;
```

</details>

### Q6 — What is the contribution margin per order for night and for day orders since launch (net revenue after discounts, minus rider, packaging and night store cost, including store-nights with no orders)?

**Answer:** Night −₹24.36 per order; day +₹94.88 per order. Night variable contribution is +₹45.87 before ₹70.23 of store fixed cost per order.

<details><summary>SQL used for Q6</summary>

```sql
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
```

</details>

### Q7 — Which city has the most negative contribution margin per night order?

**Answer:** Hyderabad: −₹54.67 per night order (total night contribution −₹2,76,700.42 on 5,061 orders). Gurugram is the close runner-up at −₹53.49.

<details><summary>SQL used for Q7</summary>

```sql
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
```

</details>

### Q8 — What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more?

**Answer:** 85.72% (7,687 of 8,968 night customers placed 2 or more night orders).

<details><summary>SQL used for Q8</summary>

```sql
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
```

</details>

### Q9 — What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?

**Answer:** Night 2.72%; day 1.81% (refunded GMV attributed to the original delivered order).

<details><summary>SQL used for Q9</summary>

```sql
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
```

</details>

### Q10 — How many duplicate order rows did you remove?

**Answer:** 3,702 duplicate rows removed (340,249 raw rows → 336,547 unique order_id rows).

<details><summary>SQL used for Q10</summary>

```sql
SELECT
    COUNT(*) AS raw_rows,
    COUNT(DISTINCT order_id) AS unique_order_ids,
    COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_removed
FROM read_csv_auto('data/raw/orders.csv', all_varchar = true);
```

</details>

### Q11 — How many raw rows have timestamps stamped in UTC?

**Answer:** 102,224 raw rows (30.04% of all raw rows; all legacy_pos rows end in Z).

<details><summary>SQL used for Q11</summary>

```sql
SELECT
    COUNT(*) AS raw_rows_stamped_utc
FROM read_csv_auto('data/raw/orders.csv', all_varchar = true)
WHERE source_system = 'legacy_pos'
  AND created_at LIKE '%Z';
```

</details>

### Q12 — Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift?

**Answer:** Free delivery: 0.7467 night orders per assigned user (15,754 / 21,098). Control: 0.6501 (13,589 / 20,902). Lift: +14.85%.

<details><summary>SQL used for Q12</summary>

```sql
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
```

</details>
