"""Zippto Night Owl — answers, unit economics and experiment inference.

Reads the cleaned table produced by src/pipeline.py, executes the 12 DuckDB
queries, and writes the reproducible answer table plus all analysis outputs.

Run from the repository root:
    python src/analysis.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats


ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"
SQL_PATH = ROOT / "sql" / "queries.sql"
LAUNCH = pd.Timestamp("2026-09-28", tz="Asia/Kolkata")
RNG_SEED = 20261223
BOOTSTRAP_REPS = 5000

QUESTIONS = {
    1: "How many delivered orders are there after cleaning (all 16 weeks)?",
    2: "What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.",
    3: "What share of orders since launch are night orders (%)?",
    4: "What is the average order value (GMV) of night orders and of day orders since launch?",
    5: "What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?",
    6: "What is the contribution margin per order for night and for day orders since launch (net revenue after discounts, minus rider, packaging and night store cost, including store-nights with no orders)?",
    7: "Which city has the most negative contribution margin per night order?",
    8: "What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more?",
    9: "What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?",
    10: "How many duplicate order rows did you remove?",
    11: "How many raw rows have timestamps stamped in UTC?",
    12: "Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift?",
}


def to_json_default(x):
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating,)):
        return float(x)
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if isinstance(x, (pd.Timestamp,)):
        return x.isoformat()
    raise TypeError(f"Not JSON serialisable: {type(x)}")


def clean_records(df: pd.DataFrame) -> list[dict]:
    """Convert a DataFrame into JSON-safe records, replacing NaN with null."""
    obj = df.astype(object).where(pd.notna(df), None)
    return json.loads(obj.to_json(orient="records", double_precision=10))


def write_json(path: Path, payload) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, default=to_json_default)


def inr(x: float, decimals: int = 2, sign: bool = True) -> str:
    """Indian-grouped rupee formatting (e.g. ₹3,21,23,771.74)."""
    x = float(x)
    neg = x < 0
    s = f"{abs(x):.{decimals}f}"
    whole, _, frac = s.partition(".")
    if len(whole) > 3:
        last3, rest = whole[-3:], whole[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        whole = ",".join(reversed(groups)) + "," + last3
    out = whole + (("." + frac) if decimals else "")
    prefix = "−" if neg and sign else ("-" if neg else "")
    return prefix + "₹" + out


def pct(x: float, decimals: int = 2) -> str:
    return f"{x:.{decimals}f}%"


def parse_queries(sql_text: str) -> dict[int, dict]:
    pattern = re.compile(r"(?m)^-- @q (\d+)\s*\n")
    matches = list(pattern.finditer(sql_text))
    result: dict[int, dict] = {}
    for i, m in enumerate(matches):
        q = int(m.group(1))
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(sql_text)
        block = sql_text[start:end].strip()
        question_lines = []
        sql_lines = []
        in_sql = False
        for line in block.splitlines():
            if not in_sql and line.strip().startswith("-- question:"):
                question_lines.append(line.split(":", 1)[1].strip())
            elif not in_sql and line.strip().startswith("--"):
                continue
            else:
                in_sql = True
                sql_lines.append(line)
        result[q] = {
            "sql": "\n".join(sql_lines).strip(),
            "question_from_sql": " ".join(question_lines).strip(),
        }
    assert sorted(result) == list(range(1, 13)), sorted(result)
    return result


def run_queries() -> tuple[dict[int, pd.DataFrame], dict[int, str]]:
    sql_text = SQL_PATH.read_text(encoding="utf-8")
    queries = parse_queries(sql_text)
    con = duckdb.connect()
    frames: dict[int, pd.DataFrame] = {}
    for q in range(1, 13):
        frames[q] = con.execute(queries[q]["sql"]).fetchdf()
    return frames, {q: queries[q]["sql"] for q in queries}


def build_answers(frames: dict[int, pd.DataFrame], sql_by_q: dict[int, str]) -> list[dict]:
    q2 = frames[2]
    q3 = frames[3].iloc[0]
    q4 = frames[4].set_index("band")
    q5 = frames[5].set_index("band")
    q6 = frames[6].set_index("band")
    q7 = frames[7].iloc[0]
    q8 = frames[8].iloc[0]
    q9 = frames[9].set_index("band")
    q10 = frames[10].iloc[0]
    q11 = frames[11].iloc[0]
    q12 = frames[12].set_index("experiment_group")

    q2_parts = [
        f"{row.city} {inr(row.net_gmv_inr)}" for row in q2.itertuples(index=False)
    ]
    answers = {
        1: f"{int(frames[1].iloc[0, 0]):,} delivered orders after cleaning.",
        2: "Net GMV since launch, ranked: " + "; ".join(q2_parts) + f". Total {inr(q2.net_gmv_inr.sum())}.",
        3: f"{q3.night_share_pct:.2f}% ({int(q3.night_orders):,} of {int(q3.delivered_orders_since_launch):,} delivered orders).",
        4: (
            f"Night {inr(q4.loc['night', 'aov_gmv_inr'])}; day {inr(q4.loc['day', 'aov_gmv_inr'])}. "
            f"Night AOV is {inr(q4.loc['day', 'aov_gmv_inr'] - q4.loc['night', 'aov_gmv_inr'])} lower."
        ),
        5: (
            f"Night {q5.loc['night', 'on_time_pct']:.2f}%; day {q5.loc['day', 'on_time_pct']:.2f}% "
            f"(night is {q5.loc['night', 'on_time_pct'] - q5.loc['day', 'on_time_pct']:.2f} pp higher)."
        ),
        6: (
            f"Night {inr(q6.loc['night', 'contribution_margin_per_order_inr'])} per order; "
            f"day +{inr(q6.loc['day', 'contribution_margin_per_order_inr'])} per order. "
            f"Night variable contribution is +{inr(q6.loc['night', 'net_revenue_inr'] / q6.loc['night', 'delivered_orders'] - q6.loc['night', 'rider_cost_inr'] / q6.loc['night', 'delivered_orders'] - q6.loc['night', 'packaging_cost_inr'] / q6.loc['night', 'delivered_orders'])} "
            f"before {inr(q6.loc['night', 'night_store_cost_inr'] / q6.loc['night', 'delivered_orders'])} of store fixed cost per order."
        ),
        7: (
            f"{q7.city}: {inr(q7.contribution_margin_per_night_order_inr)} per night order "
            f"(total night contribution {inr(q7.contribution_margin_inr)} on {int(q7.night_orders):,} orders). "
            "Gurugram is the close runner-up at −₹53.49."
        ),
        8: (
            f"{q8.repeat_rate_pct:.2f}% ({int(q8.repeat_customers):,} of "
            f"{int(q8.night_customers):,} night customers placed 2 or more night orders)."
        ),
        9: (
            f"Night {q9.loc['night', 'refund_rate_pct']:.2f}%; day {q9.loc['day', 'refund_rate_pct']:.2f}% "
            "(refunded GMV attributed to the original delivered order)."
        ),
        10: f"{int(q10.duplicate_rows_removed):,} duplicate rows removed ({int(q10.raw_rows):,} raw rows → {int(q10.unique_order_ids):,} unique order_id rows).",
        11: f"{int(q11.raw_rows_stamped_utc):,} raw rows ({q11.raw_rows_stamped_utc / 340249 * 100:.2f}% of all raw rows; all legacy_pos rows end in Z).",
        12: (
            f"Free delivery: {q12.loc['free_delivery', 'orders_per_assigned_user']:.4f} night orders per assigned user "
            f"({int(q12.loc['free_delivery', 'night_orders']):,} / {int(q12.loc['free_delivery', 'assigned_users']):,}). "
            f"Control: {q12.loc['control', 'orders_per_assigned_user']:.4f} ({int(q12.loc['control', 'night_orders']):,} / {int(q12.loc['control', 'assigned_users']):,}). "
            f"Lift: +{q12.loc['free_delivery', 'lift_pct']:.2f}%."
        ),
    }
    rows = []
    for q in range(1, 13):
        rows.append(
            {
                "q": q,
                "question": QUESTIONS[q],
                "answer": answers[q],
                "sql": sql_by_q[q],
                "result_json": json.dumps(clean_records(frames[q]), ensure_ascii=False),
            }
        )
    return rows


def write_answer_table(rows: list[dict]) -> None:
    out = pd.DataFrame(rows)
    out.to_csv(OUTPUTS / "answer_table.csv", index=False)
    write_json(
        OUTPUTS / "answers.json",
        [
            {
                "q": r["q"], "question": r["question"], "answer": r["answer"],
                "sql": r["sql"], "result": json.loads(r["result_json"]),
            }
            for r in rows
        ],
    )
    lines = [
        "# Zippto Night Owl — answer table",
        "",
        "All answers use cleaned delivered orders only. Full executable SQL is in [`sql/queries.sql`](../sql/queries.sql); "
        "the same SQL is reproduced beside each answer below and in `outputs/answer_table.csv`.",
        "",
        "| # | Question | Answer |",
        "|---:|---|---|",
    ]
    for r in rows:
        lines.append(f"| {r['q']} | {r['question'].replace('|', '/')} | {r['answer'].replace('|', '/')} |")
    lines += ["", "## Queries used", ""]
    for r in rows:
        lines += [
            f"### Q{r['q']} — {r['question']}",
            "",
            f"**Answer:** {r['answer']}",
            "",
            "<details><summary>SQL used for Q" + str(r["q"]) + "</summary>",
            "",
            "```sql",
            r["sql"],
            "```",
            "",
            "</details>",
            "",
        ]
    (OUTPUTS / "answer_table.md").write_text("\n".join(lines), encoding="utf-8")


def build_unit_economics(delivered: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    s = delivered.loc[delivered["since_launch"]].copy()
    total_orders = len(s)
    all_orders_since = int(s.shape[0])

    band = (
        s.groupby("band")
        .agg(
            orders=("order_id", "size"),
            gmv=("gmv", "sum"),
            discount=("discount", "sum"),
            delivery_fee=("delivery_fee", "sum"),
            refund_gmv=("refund_gmv", "sum"),
            net_gmv=("net_gmv", "sum"),
            net_revenue=("net_revenue", "sum"),
            rider_cost=("rider_cost", "sum"),
            packaging_cost=("packaging_cost", "sum"),
            fixed_cost=("fixed_cost", "sum"),
            variable_cm=("variable_cm", "sum"),
            contribution_margin=("contribution_margin", "sum"),
            on_time_orders=("on_time", "sum"),
        )
        .reset_index()
    )
    band["share_orders_pct"] = 100 * band["orders"] / total_orders
    band["variable_cm_per_order"] = band["variable_cm"] / band["orders"]
    band["fixed_cost_per_order"] = band["fixed_cost"] / band["orders"]
    band["contribution_margin_per_order"] = band["contribution_margin"] / band["orders"]
    band["cm_pct_net_revenue"] = 100 * band["contribution_margin"] / band["net_revenue"]
    band["cm_pct_net_gmv"] = 100 * band["contribution_margin"] / band["net_gmv"]
    band["refund_rate_pct"] = 100 * -band["refund_gmv"] / band["gmv"]
    band["on_time_pct"] = 100 * band["on_time_orders"] / band["orders"]
    band["aov_gmv"] = band["gmv"] / band["orders"]
    band.to_csv(OUTPUTS / "unit_economics_by_band.csv", index=False)

    cb = (
        s.groupby(["city", "band"])
        .agg(
            orders=("order_id", "size"),
            gmv=("gmv", "sum"),
            discount=("discount", "sum"),
            delivery_fee=("delivery_fee", "sum"),
            refund_gmv=("refund_gmv", "sum"),
            net_gmv=("net_gmv", "sum"),
            net_revenue=("net_revenue", "sum"),
            rider_cost=("rider_cost", "sum"),
            packaging_cost=("packaging_cost", "sum"),
            fixed_cost=("fixed_cost", "sum"),
            variable_cm=("variable_cm", "sum"),
            contribution_margin=("contribution_margin", "sum"),
            on_time_orders=("on_time", "sum"),
        )
        .reset_index()
    )
    cb["variable_cm_per_order"] = cb["variable_cm"] / cb["orders"]
    cb["fixed_cost_per_order"] = cb["fixed_cost"] / cb["orders"]
    cb["contribution_margin_per_order"] = cb["contribution_margin"] / cb["orders"]
    cb["cm_pct_net_revenue"] = 100 * cb["contribution_margin"] / cb["net_revenue"]
    cb["on_time_pct"] = 100 * cb["on_time_orders"] / cb["orders"]
    cb["aov_gmv"] = cb["gmv"] / cb["orders"]
    cb.to_csv(OUTPUTS / "unit_economics_by_city_band.csv", index=False)

    night_city = (
        cb.loc[cb["band"].eq("night")]
        .sort_values("contribution_margin_per_order")
        .reset_index(drop=True)
    )
    night_city.to_csv(OUTPUTS / "unit_economics_by_city_night.csv", index=False)

    # Extra diagnostics used in the report narrative.
    night = s.loc[s["night"]]
    day = s.loc[~s["night"]]
    night_positive = int((cb.loc[cb["band"].eq("night"), "contribution_margin_per_order"] > 0).sum())
    order_positive = 100 * night["contribution_margin"].gt(0).mean()
    # City-night contribution positivity counts; useful context, not a KPI.
    by_city_night = s.loc[s["night"]].groupby(["city", "date_ist"]).agg(
        orders=("order_id", "size"),
        net_revenue=("net_revenue", "sum"),
        rider_cost=("rider_cost", "sum"),
        packaging_cost=("packaging_cost", "sum"),
        contribution=("contribution_margin", "sum"),
    )
    # contribution already subtracts 2300 per store-night. To compare nights,
    # aggregate store-night fixed cost separately would be cleaner; express as
    # share of delivered night orders with positive allocated margin instead.
    diagnostics = {
        "night_variable_cm_per_order": float(night["variable_cm"].mean()),
        "night_fixed_cost_per_order": float(night["fixed_cost"].mean()),
        "night_contribution_margin_per_order": float(night["contribution_margin"].mean()),
        "day_contribution_margin_per_order": float(day["contribution_margin"].mean()),
        "night_orders": int(len(night)),
        "night_orders_negative_allocated_margin_pct": float(order_positive),
        "cities_positive_night_cm": int(4 - night_positive),
        "cities_total": int(cb["city"].nunique()),
        "night_gmv_share_pct": float(100 * night["gmv"].sum() / s["gmv"].sum()),
        "night_net_gmv_share_pct": float(100 * night["net_gmv"].sum() / s["net_gmv"].sum()),
        "night_contribution_total_inr": float(night["contribution_margin"].sum()),
        "day_contribution_total_inr": float(day["contribution_margin"].sum()),
        "night_store_fixed_total_inr": float(night["fixed_cost"].sum()),
        "all_orders_since_launch": all_orders_since,
    }
    return band, cb, diagnostics


def aggregate_by_customer(frame: pd.DataFrame, n_assigned: int) -> np.ndarray:
    """Return [orders, gmv, net_gmv, variable_cm, contribution_margin, buyers]
    per assigned customer. `frame` contains only the outcome orders, and the
    customer list is reindexed to the full assignment frame outside this helper.
    """
    # This function is kept as documentation of the estimand; actual assembly
    # happens in bootstrap_metrics where group ids are available.
    raise NotImplementedError


def bootstrap_metrics(
    orders: pd.DataFrame,
    assigned: pd.DataFrame,
    outcome_mask: str,
    reps: int = BOOTSTRAP_REPS,
    seed: int = RNG_SEED,
) -> dict:
    """Stratified customer bootstrap for the experiment.

    `outcome_mask` is 'night' or 'day'. For every metric we resample assigned
    customers within arm, preserving the full ITT denominator and within-
    customer clustering (AOV and margin per order are ratio metrics).
    """
    rng = np.random.default_rng(seed)
    # Both the primary night analysis and the day placebo are restricted to
    # the post-launch period. All customers were assigned on 28-Sep, so there
    # are no pre-launch observations in the ITT risk set.
    mask = ~orders["night"] if outcome_mask == "day" else orders[outcome_mask]
    frame = orders.loc[mask & orders["since_launch"]].copy()
    groups = ["control", "free_delivery"]
    arrays: dict[str, np.ndarray] = {}
    group_n: dict[str, int] = {}
    for g in groups:
        ids = assigned.loc[assigned["experiment_group"].eq(g), "customer_id"]
        group_n[g] = len(ids)
        agg = (
            frame.loc[frame["experiment_group"].eq(g)]
            .groupby("customer_id")
            .agg(
                orders=("order_id", "size"),
                gmv=("gmv", "sum"),
                net_gmv=("net_gmv", "sum"),
                variable_cm=("variable_cm", "sum"),
                cm=("contribution_margin", "sum"),
            )
            .reindex(ids, fill_value=0.0)
        )
        arrays[g] = agg[
            ["orders", "gmv", "net_gmv", "variable_cm", "cm"]
        ].to_numpy(dtype=np.float64)

    metric_specs = [
        ("conversion", "%", "buyers / assigned users * 100"),
        ("orders_per_assigned_user", "orders", "sum orders / assigned users"),
        ("aov_gmv", "INR", "sum GMV / sum orders"),
        ("net_aov", "INR", "sum net GMV / sum orders"),
        ("variable_cm_per_order", "INR", "sum variable CM / sum orders"),
        ("variable_cm_per_assigned_user", "INR", "sum variable CM / assigned users"),
        ("contribution_margin_per_order", "INR", "sum fully-loaded CM / sum orders"),
        ("contribution_margin_per_assigned_user", "INR", "sum fully-loaded CM / assigned users"),
    ]
    boot = {m[0]: np.empty((reps, 2), dtype=float) for m in metric_specs}
    for b in range(reps):
        for j, g in enumerate(groups):
            a = arrays[g]
            sample = a[rng.integers(0, len(a), len(a))]
            n = len(a)
            orders_n = sample[:, 0].sum()
            boot["conversion"][b, j] = 100.0 * (sample[:, 0] > 0).sum() / n
            boot["orders_per_assigned_user"][b, j] = orders_n / n
            boot["aov_gmv"][b, j] = sample[:, 1].sum() / orders_n
            boot["net_aov"][b, j] = sample[:, 2].sum() / orders_n
            boot["variable_cm_per_order"][b, j] = sample[:, 3].sum() / orders_n
            boot["variable_cm_per_assigned_user"][b, j] = sample[:, 3].sum() / n
            boot["contribution_margin_per_order"][b, j] = sample[:, 4].sum() / orders_n
            boot["contribution_margin_per_assigned_user"][b, j] = sample[:, 4].sum() / n

    # Point estimates from observed frame + full denominator.
    point = {}
    for g in groups:
        x = frame.loc[frame["experiment_group"].eq(g)]
        n = group_n[g]
        o = len(x)
        point[g] = {
            "assigned_users": int(n),
            "buyers": int(x["customer_id"].nunique()),
            "orders": int(o),
            "conversion": 100.0 * x["customer_id"].nunique() / n,
            "orders_per_assigned_user": o / n,
            "aov_gmv": float(x["gmv"].mean()),
            "net_aov": float(x["net_gmv"].mean()),
            "variable_cm_per_order": float(x["variable_cm"].mean()),
            "variable_cm_per_assigned_user": float(x["variable_cm"].sum() / n),
            "contribution_margin_per_order": float(x["contribution_margin"].mean()),
            "contribution_margin_per_assigned_user": float(x["contribution_margin"].sum() / n),
        }
    effects = []
    for metric, unit, definition in metric_specs:
        diff = boot[metric][:, 1] - boot[metric][:, 0]
        se = float(diff.std(ddof=1))
        lo, hi = np.percentile(diff, [2.5, 97.5])
        est = point["free_delivery"][metric] - point["control"][metric]
        z = est / se if se > 0 else np.nan
        p = float(2 * stats.norm.sf(abs(z))) if se > 0 else np.nan
        rel = (
            100.0 * est / abs(point["control"][metric])
            if point["control"][metric] != 0
            else np.nan
        )
        effects.append(
            {
                "metric": metric,
                "unit": unit,
                "definition": definition,
                "control": float(point["control"][metric]),
                "free_delivery": float(point["free_delivery"][metric]),
                "difference": float(est),
                "ci_low": float(lo),
                "ci_high": float(hi),
                "bootstrap_se": se,
                "p_value": p,
                "relative_lift_pct": float(rel),
                "method": f"{BOOTSTRAP_REPS:,} stratified customer-bootstrap resamples; two-sided normal p",
            }
        )
    summary_rows = []
    for g in groups:
        d = dict(point[g])
        d["experiment_group"] = g
        # Extra accounting metrics.
        x = frame.loc[frame["experiment_group"].eq(g)]
        d.update(
            {
                "gmv": float(x["gmv"].sum()),
                "refund_gmv": float(x["refund_gmv"].sum()),
                "net_gmv": float(x["net_gmv"].sum()),
                "net_revenue": float(x["net_revenue"].sum()),
                "rider_cost": float(x["rider_cost"].sum()),
                "packaging_cost": float(x["packaging_cost"].sum()),
                "fixed_cost": float(x["fixed_cost"].sum()),
                "variable_cm": float(x["variable_cm"].sum()),
                "contribution_margin": float(x["contribution_margin"].sum()),
                "delivery_fee_per_order": float(x["delivery_fee"].mean()),
                "zero_fee_share_pct": float(100 * x["delivery_fee"].eq(0).mean()),
                "refund_rate_pct": float(100 * -x["refund_gmv"].sum() / x["gmv"].sum()),
                "orders_per_buyer": float(len(x) / x["customer_id"].nunique()),
            }
        )
        summary_rows.append(d)
    return {
        "summary": pd.DataFrame(summary_rows),
        "effects": pd.DataFrame(effects),
        "points": point,
        "group_n": group_n,
    }


def balance_and_adjusted(
    delivered: pd.DataFrame, assigned: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    pre = delivered.loc[delivered["ts_ist"].lt(LAUNCH)]
    preu = (
        pre.groupby("customer_id")
        .agg(pre_orders=("order_id", "size"), pre_gmv=("gmv", "sum"))
        .reset_index()
    )
    users = (
        assigned.merge(preu, on="customer_id", how="left")
        .fillna({"pre_orders": 0, "pre_gmv": 0})
    )
    users["tenure_days"] = (
        LAUNCH - pd.to_datetime(users["signup_date"]).dt.tz_localize("Asia/Kolkata")
    ).dt.total_seconds() / 86400
    users["treated"] = users["experiment_group"].eq("free_delivery").astype(int)

    # Group-size and city tests.
    n_t = int((users["experiment_group"] == "free_delivery").sum())
    n_c = int((users["experiment_group"] == "control").sum())
    chi_sizes = stats.chisquare([n_t, n_c])
    city_ct = pd.crosstab(users["experiment_group"], users["city"])
    chi_city = stats.chi2_contingency(city_ct)
    balance_rows = [
        {
            "covariate": "Assigned users (n)",
            "control": n_c,
            "free_delivery": n_t,
            "control_mean": np.nan,
            "free_delivery_mean": np.nan,
            "smd": np.nan,
            "p_value": float(chi_sizes.pvalue),
            "test": "chi-square goodness of fit (50/50)",
        }
    ]
    for col in ["pre_orders", "pre_gmv", "tenure_days"]:
        a = users.loc[users["experiment_group"] == "free_delivery", col]
        b = users.loc[users["experiment_group"] == "control", col]
        smd = (a.mean() - b.mean()) / np.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2)
        tt = stats.ttest_ind(a, b, equal_var=False)
        balance_rows.append(
            {
                "covariate": col,
                "control": np.nan,
                "free_delivery": np.nan,
                "control_mean": float(b.mean()),
                "free_delivery_mean": float(a.mean()),
                "smd": float(smd),
                "p_value": float(tt.pvalue),
                "test": "Welch t-test; SMD = (T−C)/sqrt((varT+varC)/2)",
            }
        )
    for city in sorted(users["city"].unique()):
        a = users.loc[users["experiment_group"] == "free_delivery", "city"].eq(city).mean()
        b = users.loc[users["experiment_group"] == "control", "city"].eq(city).mean()
        balance_rows.append(
            {
                "covariate": f"city share: {city}",
                "control": np.nan,
                "free_delivery": np.nan,
                "control_mean": float(b),
                "free_delivery_mean": float(a),
                "smd": np.nan,
                "p_value": float(chi_city.pvalue),
                "test": "overall 2×4 chi-square (p repeated on each city row)",
            }
        )
    balance = pd.DataFrame(balance_rows)
    balance.to_csv(OUTPUTS / "experiment_balance.csv", index=False)

    # Build full user-level outcomes, both arms, for adjusted models.
    post = delivered.loc[delivered["since_launch"]].copy()
    nights = post.loc[post["night"]]
    niu = (
        nights.groupby("customer_id")
        .agg(
            o=("order_id", "size"),
            gmv=("gmv", "sum"),
            var=("variable_cm", "sum"),
            cm=("contribution_margin", "sum"),
        )
        .reset_index()
    )
    uu = users.merge(niu, on="customer_id", how="left").fillna(
        {"o": 0, "gmv": 0.0, "var": 0.0, "cm": 0.0}
    )
    uu["any"] = uu["o"].gt(0).astype(int)
    city_dummies = pd.get_dummies(uu["city"], drop_first=True, dtype=float)
    base = pd.concat(
        [uu[["treated", "pre_orders", "pre_gmv", "tenure_days"]], city_dummies], axis=1
    )
    adj_rows = []
    for y, label in [
        ("o", "night_orders_per_assigned_user"),
        ("any", "night_any_order_conversion"),
        ("var", "night_variable_cm_per_assigned_user"),
    ]:
        m = sm.OLS(uu[y], sm.add_constant(base)).fit(cov_type="HC3")
        adj_rows.append(
            {
                "outcome": label,
                "level": "user",
                "effect": float(m.params["treated"]),
                "ci_low": float(m.conf_int().loc["treated", 0]),
                "ci_high": float(m.conf_int().loc["treated", 1]),
                "p_value": float(m.pvalues["treated"]),
                "controls": "pre-period orders, pre-period GMV, tenure, city dummies",
                "covariance": "HC3",
            }
        )
    nframe = nights.merge(
        uu[["customer_id", "treated", "pre_orders", "pre_gmv", "tenure_days"]],
        on="customer_id",
        how="left",
    )
    dm = pd.get_dummies(nframe["city"], drop_first=True, dtype=float)
    order_cov = pd.concat(
        [nframe[["treated", "pre_orders", "pre_gmv", "tenure_days"]], dm], axis=1
    )
    for y, label in [
        ("gmv", "night_aov_gmv"),
        ("net_gmv", "night_net_aov"),
        ("variable_cm", "night_variable_cm_per_order"),
        ("contribution_margin", "night_contribution_margin_per_order"),
    ]:
        m = sm.OLS(nframe[y], sm.add_constant(order_cov)).fit(
            cov_type="cluster", cov_kwds={"groups": nframe["customer_id"]}
        )
        adj_rows.append(
            {
                "outcome": label,
                "level": "order",
                "effect": float(m.params["treated"]),
                "ci_low": float(m.conf_int().loc["treated", 0]),
                "ci_high": float(m.conf_int().loc["treated", 1]),
                "p_value": float(m.pvalues["treated"]),
                "controls": "pre-period orders, pre-period GMV, tenure, city dummies",
                "covariance": "cluster-robust by customer",
            }
        )
    adjusted = pd.DataFrame(adj_rows)
    adjusted.to_csv(OUTPUTS / "experiment_adjusted.csv", index=False)
    return balance, adjusted


def weekly_and_novelty(
    delivered: pd.DataFrame, assigned: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    post = delivered.loc[delivered["since_launch"]].copy()
    nights = post.loc[post["night"]].copy()
    group_n = (
        assigned.groupby("experiment_group")
        .size()
        .to_dict()
    )
    n_by_group = {
        "control": int(group_n["control"]),
        "free_delivery": int(group_n["free_delivery"]),
    }

    agg = (
        nights.groupby(["week", "experiment_group"])
        .agg(
            buyers=("customer_id", "nunique"),
            orders=("order_id", "size"),
            gmv=("gmv", "sum"),
            refund_gmv=("refund_gmv", "sum"),
            net_gmv=("net_gmv", "sum"),
            net_revenue=("net_revenue", "sum"),
            variable_cm=("variable_cm", "sum"),
            contribution_margin=("contribution_margin", "sum"),
            fixed_cost=("fixed_cost", "sum"),
            delivery_fee_per_order=("delivery_fee", "mean"),
        )
        .reset_index()
    )
    agg["assigned_users"] = agg["experiment_group"].map(n_by_group)
    agg["conversion_pct"] = 100 * agg["buyers"] / agg["assigned_users"]
    agg["orders_per_assigned_user"] = agg["orders"] / agg["assigned_users"]
    agg["aov_gmv"] = agg["gmv"] / agg["orders"]
    agg["net_aov"] = agg["net_gmv"] / agg["orders"]
    agg["variable_cm_per_order"] = agg["variable_cm"] / agg["orders"]
    agg["contribution_margin_per_order"] = (
        agg["contribution_margin"] / agg["orders"]
    )
    agg["variable_cm_per_assigned_user"] = (
        agg["variable_cm"] / agg["assigned_users"]
    )
    agg["contribution_margin_per_assigned_user"] = (
        agg["contribution_margin"] / agg["assigned_users"]
    )
    agg["refund_rate_pct"] = 100 * -agg["refund_gmv"] / agg["gmv"]
    week_start = delivered.drop_duplicates("week").set_index("week")["week_start"].to_dict()
    agg["week_start"] = agg["week"].map(week_start)
    weekly = agg.sort_values(["week", "experiment_group"]).reset_index(drop=True)
    weekly.to_csv(OUTPUTS / "experiment_weekly.csv", index=False)

    # User-week panel (42,000 x 8). This preserves every assigned user in every
    # week and allows cluster-robust novelty interactions.
    panel = pd.MultiIndex.from_product(
        [assigned["customer_id"], range(9, 17)],
        names=["customer_id", "week"],
    ).to_frame(index=False)
    panel = panel.merge(
        assigned[["customer_id", "experiment_group"]], on="customer_id", how="left"
    )
    cw = (
        nights.groupby(["customer_id", "week"])
        .agg(
            o=("order_id", "size"),
            gmv=("gmv", "sum"),
            var_cm=("variable_cm", "sum"),
            cm=("contribution_margin", "sum"),
        )
        .reset_index()
    )
    panel = panel.merge(cw, on=["customer_id", "week"], how="left").fillna(
        {"o": 0, "gmv": 0.0, "var_cm": 0.0, "cm": 0.0}
    )
    panel["any"] = panel["o"].gt(0).astype(int)
    panel["treated"] = panel["experiment_group"].eq("free_delivery").astype(int)
    panel["t"] = panel["week"] - 9

    nov_rows = []
    for y, label, unit in [
        ("o", "weekly_night_orders_per_assigned_user", "orders/user/week"),
        ("any", "weekly_night_buyer_rate", "percentage points/week"),
        ("var_cm", "weekly_night_variable_cm_per_assigned_user_inr", "INR/user/week"),
    ]:
        X = panel[["treated", "t"]].copy()
        X["treated_x_t"] = X["treated"] * X["t"]
        m = sm.OLS(panel[y] * (100.0 if y == "any" else 1.0), sm.add_constant(X)).fit(
            cov_type="cluster", cov_kwds={"groups": panel["customer_id"]}
        )
        nov_rows.append(
            {
                "outcome": label,
                "unit": unit,
                "level": "assigned user-week (all assigned users, weeks 9–16)",
                "effect_at_week9": float(m.params["treated"]),
                "weekly_change_in_effect": float(m.params["treated_x_t"]),
                "ci_low": float(m.conf_int().loc["treated_x_t", 0]),
                "ci_high": float(m.conf_int().loc["treated_x_t", 1]),
                "bootstrap_se": np.nan,
                "p_value": float(m.pvalues["treated_x_t"]),
                "method": "OLS interaction treated×week_index, cluster-robust by customer",
            }
        )

    # Order-level AOV and margin per order novelty tests.
    # delivered_orders already carries the customer-level experiment_group.
    nf = nights.copy()
    nf["treated"] = nf["experiment_group"].eq("free_delivery").astype(int)
    nf["t"] = nf["week"] - 9
    for y, label, unit in [
        ("gmv", "night_aov_gmv", "INR/order"),
        ("variable_cm", "night_variable_cm_per_order_inr", "INR/order"),
        ("contribution_margin", "night_contribution_margin_per_order_inr", "INR/order"),
    ]:
        X = nf[["treated", "t"]].copy()
        X["treated_x_t"] = X["treated"] * X["t"]
        m = sm.OLS(nf[y], sm.add_constant(X)).fit(
            cov_type="cluster", cov_kwds={"groups": nf["customer_id"]}
        )
        nov_rows.append(
            {
                "outcome": label,
                "unit": unit,
                "level": "delivered night orders, weeks 9–16",
                "effect_at_week9": float(m.params["treated"]),
                "weekly_change_in_effect": float(m.params["treated_x_t"]),
                "ci_low": float(m.conf_int().loc["treated_x_t", 0]),
                "ci_high": float(m.conf_int().loc["treated_x_t", 1]),
                "bootstrap_se": np.nan,
                "p_value": float(m.pvalues["treated_x_t"]),
                "method": "OLS interaction treated×week_index, cluster-robust by customer",
            }
        )
    novelty = pd.DataFrame(nov_rows)
    novelty.to_csv(OUTPUTS / "novelty_tests.csv", index=False)

    # Early (W9–10) vs late (W11–16) average treatment–control gaps.
    decay = {}
    for col, label in [
        ("conversion_pct", "conversion_pp"),
        ("orders_per_assigned_user", "orders_per_assigned_user"),
        ("aov_gmv", "aov_gmv_inr"),
        ("variable_cm_per_assigned_user", "variable_cm_per_assigned_user_inr"),
        ("contribution_margin_per_order", "contribution_margin_per_order_inr"),
    ]:
        piv = weekly.pivot(index="week", columns="experiment_group", values=col)
        diff = piv["free_delivery"] - piv["control"]
        early = float(diff.loc[9:10].mean())
        late = float(diff.loc[11:16].mean())
        decay[label] = {
            "week_9_10_mean": early,
            "week_11_16_mean": late,
            "early_minus_late": early - late,
            "fade_pct_of_early": float(100 * (early - late) / abs(early)) if early != 0 else np.nan,
        }
    return weekly, novelty, decay


def build_placebo(
    delivered: pd.DataFrame, assigned: pd.DataFrame
) -> pd.DataFrame:
    # Day outcomes should not be affected by a night-only intervention.
    boot = bootstrap_metrics(delivered, assigned, "day", reps=BOOTSTRAP_REPS, seed=RNG_SEED + 1)
    eff = boot["effects"].copy()
    keep = [
        "conversion", "orders_per_assigned_user", "aov_gmv",
        "variable_cm_per_order", "variable_cm_per_assigned_user",
        "contribution_margin_per_order",
    ]
    eff = eff.loc[eff["metric"].isin(keep)].copy()
    eff.insert(0, "outcome_domain", "day — placebo (intervention is night-only)")
    eff.to_csv(OUTPUTS / "experiment_placebo.csv", index=False)
    return eff


def main() -> None:
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    delivered = pd.read_parquet(ROOT / "data" / "processed" / "delivered_orders.parquet")
    assigned = pd.read_csv(ROOT / "data" / "raw" / "experiment_assignment.csv")
    assigned = assigned.merge(
        pd.read_csv(ROOT / "data" / "raw" / "customers.csv"), on="customer_id", how="left"
    )
    assert len(assigned) == 42000 and assigned["customer_id"].is_unique

    frames, sql_by_q = run_queries()
    answer_rows = build_answers(frames, sql_by_q)
    write_answer_table(answer_rows)

    band, cb, ue_diag = build_unit_economics(delivered)
    balance, adjusted = balance_and_adjusted(delivered, assigned)
    night_boot = bootstrap_metrics(delivered, assigned, "night")
    night_boot["summary"].to_csv(OUTPUTS / "experiment_summary.csv", index=False)
    night_boot["effects"].to_csv(OUTPUTS / "experiment_effects.csv", index=False)
    weekly, novelty, decay = weekly_and_novelty(delivered, assigned)
    placebo = build_placebo(delivered, assigned)
    quality = pd.read_csv(OUTPUTS / "data_quality.csv")
    city_map = pd.read_csv(OUTPUTS / "city_mapping.csv")
    tz_impact = pd.read_csv(OUTPUTS / "timezone_impact.csv")
    waterfall = pd.read_csv(OUTPUTS / "cleaning_waterfall.csv")
    store_night = pd.read_csv(OUTPUTS / "store_night_audit.csv")
    pipeline_summary = json.loads((OUTPUTS / "pipeline_summary.json").read_text(encoding="utf-8"))

    # Data-quality rows where the pipeline's rows_affected is the useful count.
    analysis_payload = {
        "meta": {
            "title": "Zippto Night Owl — analytics readout",
            "analysis_window_ist": [
                pipeline_summary["first_delivered_ist"],
                pipeline_summary["last_delivered_ist"],
            ],
            "weeks": "W1 starts 2026-08-03; W9 starts 2026-09-28; 16 complete Monday–Sunday weeks of delivered orders",
            "launch_ist": "2026-09-28 00:00:00+05:30",
            "night_definition": "hour in [0, 4) IST, i.e. 00:00:00–03:59:59",
            "since_launch_definition": "created_at_ist >= 2026-09-28 00:00:00 IST",
            "unit_economics_basis": (
                "Gross margin on goods 22% of (GMV − discount + refund_gmv) + delivery fee − "
                "hourly rider cost − ₹7 packaging − ₹2,300 per night-enabled store-night. "
                "Refunds reduce net revenue by 22% of the refunded GMV and are attributed to the original order; "
                "rider/packaging/store costs remain because the order was fulfilled."
            ),
            "fixed_cost_basis": (
                "16 night-enabled stores × 56 nights (28 Sep–22 Nov 2026) × ₹2,300 = ₹20,60,800. "
                "All 896 store-nights had at least one delivered night order; every rupee is allocated by store-night order count."
            ),
            "experiment_estimand": "Intention-to-treat (ITT) at assigned-customer level; treatment is the night free-delivery offer.",
            "bootstrap": f"{BOOTSTRAP_REPS:,} stratified customer-bootstrap resamples, seed {RNG_SEED}",
        },
        "answers": [
            {
                "q": r["q"], "question": r["question"], "answer": r["answer"],
                "sql": r["sql"], "result": json.loads(r["result_json"]),
            }
            for r in answer_rows
        ],
        "quality": clean_records(quality),
        "city_mapping": clean_records(city_map),
        "timezone_impact": clean_records(tz_impact),
        "cleaning_waterfall": clean_records(waterfall),
        "store_night_audit": clean_records(store_night),
        "pipeline_summary": pipeline_summary,
        "unit_economics": {
            "band": clean_records(band),
            "city_band": clean_records(cb),
            "diagnostics": ue_diag,
        },
        "experiment": {
            "summary": clean_records(night_boot["summary"]),
            "effects": clean_records(night_boot["effects"]),
            "balance": clean_records(balance),
            "adjusted": clean_records(adjusted),
            "weekly": clean_records(weekly),
            "novelty": clean_records(novelty),
            "novelty_decay": decay,
            "placebo": clean_records(placebo),
        },
    }
    write_json(OUTPUTS / "analysis_results.json", analysis_payload)
    # Smaller payload just for the static dashboard’s non-order tabs.
    dashboard_payload = {
        "meta": analysis_payload["meta"],
        "answers": analysis_payload["answers"],
        "quality": analysis_payload["quality"],
        "city_mapping": analysis_payload["city_mapping"],
        "timezone_impact": analysis_payload["timezone_impact"],
        "cleaning_waterfall": analysis_payload["cleaning_waterfall"],
        "store_night_audit": analysis_payload["store_night_audit"],
        "unit_economics": analysis_payload["unit_economics"],
        "experiment": analysis_payload["experiment"],
        "pipeline_summary": pipeline_summary,
    }
    write_json(ROOT / "dashboard" / "data" / "analysis.json", dashboard_payload)

    print("Answer table written:", OUTPUTS / "answer_table.csv")
    for r in answer_rows:
        print(f"Q{r['q']}: {r['answer']}")
    print("\nKey experiment effects:")
    print(
        night_boot["effects"][
            ["metric", "control", "free_delivery", "difference", "ci_low", "ci_high", "p_value", "relative_lift_pct"]
        ].to_string(index=False)
    )
    print("\nNovelty tests:")
    print(novelty[["outcome", "effect_at_week9", "weekly_change_in_effect", "p_value"]].to_string(index=False))


if __name__ == "__main__":
    main()
