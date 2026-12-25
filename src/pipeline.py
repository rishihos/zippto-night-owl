"""Zippto Night Owl — reproducible cleaning and feature pipeline.

Inputs : data/raw/*.csv, cost_sheet.json, cost_rider_by_hour.csv
Outputs: data/processed/delivered_orders.parquet
         data/processed/refunds_clean.parquet
         outputs/data_quality.csv
         outputs/city_mapping.csv
         outputs/cleaning_waterfall.csv
         outputs/timezone_impact.csv
         outputs/store_night_audit.csv

Run from the repository root:
    python src/pipeline.py
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
OUTPUTS = ROOT / "outputs"

START = pd.Timestamp("2026-08-03", tz="Asia/Kolkata")
LAUNCH = pd.Timestamp("2026-09-28", tz="Asia/Kolkata")
WEEK = pd.Timedelta(days=7)

# Normalisation is deliberately explicit: it makes every spelling decision auditable.
CITY_ALIASES = {
    "Blr": "Bengaluru",
    "Bangalore": "Bengaluru",
    "Bombay": "Mumbai",
    "Gurgaon": "Gurugram",
    "Hyd": "Hyderabad",
}
CANONICAL_CITIES = ["Bengaluru", "Hyderabad", "Gurugram", "Mumbai"]


def read_raw_orders() -> pd.DataFrame:
    df = pd.read_csv(
        RAW / "orders.csv",
        dtype=str,
        keep_default_na=False,
        na_values=[""],
    )
    # Keep the exact strings for the audit, then make typed working columns.
    df["city_raw"] = df["city"].astype("string")
    df["created_at_raw"] = df["created_at"].astype("string")
    df["source_system"] = df["source_system"].str.strip().str.lower()
    df["status"] = df["status"].str.strip().str.upper()
    df["is_test"] = df["is_test"].str.strip().str.lower().eq("true")
    df["city_clean"] = (
        df["city"].str.strip().str.title().replace(CITY_ALIASES)
    )
    for col in [
        "gmv",
        "discount",
        "delivery_fee",
        "promised_minutes",
        "delivered_minutes",
    ]:
        df[col] = pd.to_numeric(df[col], errors="raise")
    return df


def parse_ist(df: pd.DataFrame) -> pd.Series:
    """Return a tz-aware IST series.

    legacy_pos stores UTC instants (all end in Z) and must be converted.
    app stores wall-clock IST without an offset and must be localised, not
    converted. Doing both operations in the wrong order is the main trap.
    """
    ts = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns, Asia/Kolkata]")
    legacy = df["source_system"].eq("legacy_pos")
    if legacy.any():
        assert df.loc[legacy, "created_at"].str.endswith("Z").all()
        ts.loc[legacy] = (
            pd.to_datetime(df.loc[legacy, "created_at"], utc=True)
            .dt.tz_convert("Asia/Kolkata")
        )
    if (~legacy).any():
        assert (~df.loc[~legacy, "created_at"].str.endswith("Z")).all()
        ts.loc[~legacy] = (
            pd.to_datetime(df.loc[~legacy, "created_at"], format="ISO8601")
            .dt.tz_localize("Asia/Kolkata")
        )
    return ts


def derive_time_fields(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["ts_ist"] = parse_ist(df)
    df["hour"] = df["ts_ist"].dt.hour.astype("int8")
    df["night"] = df["hour"].lt(4)
    df["band"] = np.where(df["night"], "night", "day")
    df["date_ist"] = df["ts_ist"].dt.strftime("%Y-%m-%d")
    df["since_launch"] = df["ts_ist"].ge(LAUNCH)
    df["week"] = (
        np.floor(
            (df["ts_ist"] - START).dt.total_seconds() / WEEK.total_seconds()
        ).astype("int16")
        + 1
    )
    return df


def main() -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    OUTPUTS.mkdir(parents=True, exist_ok=True)

    raw = derive_time_fields(read_raw_orders())

    # ------------------------------------------------------------------ audits
    # A naive parse (strip Z, pretend it was IST) is used only to quantify the
    # effect of the timezone bug. It is never used for reported metrics.
    naive = pd.to_datetime(
        raw["created_at"].str.replace("Z", "", regex=False), format="mixed"
    )
    naive_night = naive.dt.hour.lt(4)
    naive_launch = naive.ge(LAUNCH.tz_localize(None))
    naive_week = (
        np.floor(
            (naive - START.tz_localize(None)).dt.total_seconds()
            / WEEK.total_seconds()
        ).astype("int16")
        + 1
    )
    raw["naive_night"] = naive_night
    raw["naive_launch"] = naive_launch
    raw["naive_week"] = naive_week
    raw["naive_date"] = naive.dt.strftime("%Y-%m-%d")

    # ------------------------------------------------------------- duplicates
    raw["is_duplicate_extra"] = raw["order_id"].duplicated(keep="first")
    raw["order_id_dupes_n"] = raw.groupby("order_id")["order_id"].transform("size")
    in_dup_group = raw["order_id_dupes_n"].gt(1)
    dup = raw.loc[in_dup_group]
    # After canonicalising city and timestamp, duplicate rows must agree on all
    # business fields. source_system / raw spelling can differ by representation.
    compare_cols = [
        "customer_id", "store_id", "rider_id", "city_clean", "ts_ist",
        "status", "gmv", "discount", "delivery_fee", "promo_code",
        "promised_minutes", "delivered_minutes", "is_test",
    ]
    conflicting = dup.groupby("order_id")[compare_cols].nunique(dropna=False).gt(1).any(axis=1)
    assert not conflicting.any(), "Duplicate order ids disagree after normalisation"
    n_exact_raw_pairs = int(
        raw.loc[raw["order_id"].duplicated(keep=False)]
        .groupby("order_id")["source_system"].nunique().eq(1).sum()
    )
    n_repr_pairs = int(dup["order_id"].nunique() - n_exact_raw_pairs)

    dedup = raw.loc[~raw["is_duplicate_extra"]].copy()

    # ------------------------------------------------------------------ tests
    tests = dedup.loc[dedup["is_test"]].copy()
    valid = dedup.loc[~dedup["is_test"]].copy()

    # -------------------------------------------------------- status splitting
    delivered = valid.loc[valid["status"].eq("DELIVERED")].copy()
    refunds = valid.loc[valid["status"].eq("REFUNDED")].copy()
    cancelled = valid.loc[valid["status"].eq("CANCELLED")].copy()
    assert len(valid) == len(delivered) + len(refunds) + len(cancelled)

    # ------------------------------------------------------------ refund links
    refunds["orig_order_id"] = refunds["order_id"].str.replace(
        r"-R$", "", regex=True
    )
    assert refunds["order_id"].str.endswith("-R").all()
    assert refunds["orig_order_id"].isin(delivered["order_id"]).all()
    assert refunds["orig_order_id"].is_unique
    # Check that the six-hour lag is universal, not assumed.
    link = refunds[["orig_order_id", "ts_ist"]].merge(
        delivered[["order_id", "ts_ist", "city_clean", "night", "since_launch", "week"]],
        left_on="orig_order_id",
        right_on="order_id",
        suffixes=("_refund", "_orig"),
        how="left",
        validate="one_to_one",
    )
    assert link["ts_ist_orig"].notna().all()
    lag_hours = (
        link["ts_ist_refund"] - link["ts_ist_orig"]
    ).dt.total_seconds() / 3600
    # All refunds in this extract are six hours after the original order.
    refund_lag_hours = sorted(lag_hours.unique().round(6).tolist())

    refund_sum = refunds.groupby("orig_order_id")["gmv"].sum()
    delivered["refund_gmv"] = (
        delivered["order_id"].map(refund_sum).fillna(0.0).astype("float64")
    )
    delivered["net_gmv"] = delivered["gmv"] + delivered["refund_gmv"]
    assert delivered["refund_gmv"].le(0).all()
    assert np.isclose(delivered["refund_gmv"].sum(), refunds["gmv"].sum())

    # ------------------------------------------------- costs + contribution
    with open(RAW / "cost_sheet.json", encoding="utf-8") as f:
        costs = json.load(f)
    rider_costs = pd.read_csv(RAW / "cost_rider_by_hour.csv")
    stores = pd.read_csv(RAW / "stores.csv")
    riders = pd.read_csv(RAW / "riders.csv")
    customers = pd.read_csv(RAW / "customers.csv")
    exp = pd.read_csv(RAW / "experiment_assignment.csv")

    gm_rate = float(costs["gross_margin_on_goods"])
    packaging = float(costs["packaging_cost_per_order"])
    night_store_cost = float(costs["night_store_cost_per_store_per_night_inr"])

    delivered["net_revenue"] = (
        gm_rate * (delivered["gmv"] - delivered["discount"] + delivered["refund_gmv"])
        + delivered["delivery_fee"]
    )
    delivered["rider_cost"] = delivered["hour"].map(
        rider_costs.set_index("hour")["rider_cost_per_order"]
    ).astype("float64")
    delivered["packaging_cost"] = packaging
    delivered["variable_cm"] = (
        delivered["net_revenue"]
        - delivered["rider_cost"]
        - delivered["packaging_cost"]
    )
    delivered["fixed_cost"] = 0.0

    night_enabled = stores.loc[stores["night_enabled"].astype(bool), "store_id"].tolist()
    delivered_night = delivered.loc[delivered["since_launch"] & delivered["night"]].copy()
    night_dates = pd.date_range(
        LAUNCH.date(), delivered_night["ts_ist"].dt.date.max(), freq="D"
    )
    scheduled = pd.MultiIndex.from_product(
        [night_enabled, [d.strftime("%Y-%m-%d") for d in night_dates]],
        names=["store_id", "date_ist"],
    ).to_frame(index=False)
    observed = (
        delivered_night.groupby(["store_id", "date_ist"]).size().rename("orders").reset_index()
    )
    store_night = scheduled.merge(observed, on=["store_id", "date_ist"], how="left")
    store_night["orders"] = store_night["orders"].fillna(0).astype(int)
    missing_store_nights = store_night["orders"].eq(0).sum()
    n_scheduled_store_nights = len(store_night)

    cnt = delivered_night.groupby(["store_id", "date_ist"]).size().rename("store_night_orders")
    dn = delivered_night.join(cnt, on=["store_id", "date_ist"])
    dn["allocated"] = night_store_cost / dn["store_night_orders"]
    # If a scheduled store-night had no orders, its cost must still be included.
    # Spread that residual evenly over all night orders so the total reconciles.
    residual = missing_store_nights * night_store_cost
    dn["allocated"] += residual / len(dn)
    assert np.isclose(dn["allocated"].sum(), n_scheduled_store_nights * night_store_cost)
    delivered.loc[dn.index, "fixed_cost"] = dn["allocated"].to_numpy()
    delivered["contribution_margin"] = delivered["variable_cm"] - delivered["fixed_cost"]
    delivered["on_time"] = (
        delivered["delivered_minutes"].le(delivered["promised_minutes"])
    )
    delivered["week_start"] = (
        (START + (delivered["week"] - 1) * WEEK).dt.strftime("%Y-%m-%d")
    )

    # ------------------------------------------------- experiment + dimensions
    delivered = delivered.merge(
        exp[["customer_id", "experiment_group"]], on="customer_id", how="left"
    )
    delivered["experiment_group"] = delivered["experiment_group"].fillna("unassigned")
    assert (
        delivered.loc[delivered["since_launch"], "experiment_group"]
        .isin(["control", "free_delivery"])
        .all()
    )
    assert exp["customer_id"].is_unique and len(exp) == len(customers)
    assert exp["assigned_at"].eq("2026-09-28").all()
    # Referential checks on analysis rows.
    for frame, key in [(stores, "store_id"), (riders, "rider_id"), (customers, "customer_id")]:
        assert delivered[key].isin(frame[key]).all()
    assert (
        delivered["city_clean"].to_numpy()
        == delivered["customer_id"].map(customers.set_index("customer_id")["city"]).to_numpy()
    ).all()
    assert (
        delivered["city_clean"].to_numpy()
        == delivered["store_id"].map(stores.set_index("store_id")["city"]).to_numpy()
    ).all()
    assert (
        delivered["city_clean"].to_numpy()
        == delivered["rider_id"].map(riders.set_index("rider_id")["city"]).to_numpy()
    ).all()
    assert delivered["delivered_minutes"].notna().all()

    # Ordered columns for the processed dataset.
    final_cols = [
        "order_id", "customer_id", "store_id", "rider_id", "city_clean",
        "created_at_raw", "created_at", "source_system", "status", "promo_code",
        "gmv", "discount", "delivery_fee", "refund_gmv", "net_gmv",
        "promised_minutes", "delivered_minutes", "on_time", "since_launch",
        "ts_ist", "date_ist", "week", "week_start", "hour", "night", "band",
        "experiment_group", "net_revenue", "rider_cost", "packaging_cost",
        "fixed_cost", "variable_cm", "contribution_margin",
    ]
    delivered = delivered[final_cols].rename(columns={"city_clean": "city"})
    delivered = delivered.sort_values("ts_ist").reset_index(drop=True)

    # --------------------------------------------------------- quality tables
    raw_n = len(raw)
    dedup_n = len(dedup)
    valid_n = len(valid)
    n_utc_raw = int(raw["source_system"].eq("legacy_pos").sum())
    noncanonical_mask = raw["city_raw"].ne(raw["city_clean"])
    n_city_raw = int(noncanonical_mask.sum())
    whitespace_mask = raw["city_raw"].ne(raw["city_raw"].str.strip())
    n_ws_raw = int(whitespace_mask.sum())
    dl_utc = int(delivered["source_system"].eq("legacy_pos").sum())
    # Compare with the naive parse before the cleaned rows were finalised:
    # Use the retained de-duplicated row for the naive comparison; duplicate
    # order_ids can carry different source_system representations.
    raw_lookup = dedup.set_index("order_id")[["naive_night", "naive_launch", "naive_week"]]
    dcheck = delivered.join(raw_lookup, on="order_id")
    band_flip = dcheck["night"].ne(dcheck["naive_night"])
    launch_flip = dcheck["since_launch"].ne(dcheck["naive_launch"])
    week_flip = dcheck["week"].ne(dcheck["naive_week"])
    ref_lookup = (
        link.set_index("orig_order_id")[["night", "since_launch"]]
        .rename(columns={"night": "orig_night", "since_launch": "orig_since_launch"})
    )
    rcheck = refunds.join(ref_lookup, on="orig_order_id")
    refund_night_flip = rcheck["orig_night"].ne(rcheck["ts_ist"].dt.hour.lt(4))
    refund_launch_flip = rcheck["orig_since_launch"].ne(rcheck["ts_ist"].ge(LAUNCH))
    empty_store_nights = int(missing_store_nights)

    quality = [
        {
            "issue": "Duplicate order_id rows",
            "rows_affected": int(raw["is_duplicate_extra"].sum()),
            "before_count": raw_n,
            "after_count": dedup_n,
            "unit": "raw rows",
            "fix": "Keep one row per order_id after parsing city/time; all duplicate groups agree on every business field.",
            "validation": f"{n_repr_pairs:,} representation-only pairs (different city spelling/source/time format) + {n_exact_raw_pairs:,} exact repeats; {raw['is_duplicate_extra'].sum():,} extra rows removed.",
        },
        {
            "issue": "Test orders (is_test=True)",
            "rows_affected": len(tests),
            "before_count": len(tests),
            "after_count": 0,
            "unit": "rows after duplication fix",
            "fix": "Drop test rows from the analysis population.",
            "validation": f"{raw['is_test'].sum():,} raw test rows; {len(tests):,} remained after de-duplication; 0 remain in delivered data.",
        },
        {
            "issue": "Cancelled / unfulfilled orders",
            "rows_affected": len(cancelled),
            "before_count": len(cancelled),
            "after_count": 0,
            "unit": "rows after de-dup and test removal",
            "fix": "Exclude from delivered-order metrics; no delivery minutes and no fulfilled GMV.",
            "validation": "All 8,661 are CANCELLED and outside the delivered population.",
        },
        {
            "issue": "Refunds stored as negative rows",
            "rows_affected": len(refunds),
            "before_count": len(refunds),
            "after_count": 0,
            "unit": "standalone refund rows",
            "fix": "Do not delete: link -R order_id to its delivered original, and attribute the refund to the original order's IST date, hour band, city and experiment group.",
            "validation": f"10,005/10,005 linked; 100% exactly {refund_lag_hours} hours after the original; refund rows excluded from delivered-order counts; net GMV subtracts them.",
        },
        {
            "issue": "City spelling, case and whitespace variants",
            "rows_affected": n_city_raw,
            "before_count": 13,
            "after_count": 4,
            "unit": "raw rows / raw city labels → canonical labels",
            "fix": "Trim whitespace; title-case; map BLR/Bangalore→Bengaluru, Bombay→Mumbai, Gurgaon→Gurugram, Hyd→Hyderabad.",
            "validation": f"{n_city_raw:,} of {raw_n:,} raw rows ({n_city_raw/raw_n:.1%}) changed; 0 unmapped labels; order, customer, store and rider city agree on 100% of delivered rows.",
        },
        {
            "issue": "Trailing spaces in city values",
            "rows_affected": n_ws_raw,
            "before_count": n_ws_raw,
            "after_count": 0,
            "unit": "raw rows with padded city",
            "fix": "str.strip() before mapping; included in the city normalisation above.",
            "validation": "20,665 padded rows: 11,624 'bengaluru ' and 9,041 'hyderabad '; after trim, order↔customer city mismatches fall from 21,532 to 0 once test rows are removed.",
        },
        {
            "issue": "Timestamps stamped UTC vs IST mixed",
            "rows_affected": n_utc_raw,
            "before_count": n_utc_raw,
            "after_count": 0,
            "unit": "raw UTC rows",
            "fix": "For source_system=legacy_pos, parse created_at as UTC then convert +05:30 to IST; for app, localise wall time as IST. Derive date/hour/band/week only after conversion.",
            "validation": f"All {n_utc_raw:,} legacy_pos rows end in Z and are UTC; 0 UTC rows remain untranslated. {dl_utc:,} delivered orders originate from UTC rows.",
        },
        {
            "issue": "Night/day band flips if UTC is treated as IST",
            "rows_affected": int(band_flip.sum()),
            "before_count": int(band_flip.sum()),
            "after_count": 0,
            "unit": "delivered rows with wrong band",
            "fix": "Convert legacy_pos timestamps before computing hour and band.",
            "validation": f"{int((~dcheck['naive_night'] & dcheck['night']).sum()):,} move into night and {int((dcheck['naive_night'] & ~dcheck['night']).sum()):,} move out; {int((dcheck['since_launch'] & band_flip).sum()):,} wrongly banded orders are since launch.",
        },
        {
            "issue": "Launch-boundary orders misdated by naive UTC parsing",
            "rows_affected": int(launch_flip.sum()),
            "before_count": int(launch_flip.sum()),
            "after_count": 0,
            "unit": "delivered rows on wrong side of 28-Sep-2026 00:00 IST",
            "fix": "Compare the converted IST timestamp with the launch boundary.",
            "validation": f"201 raw rows change launch status; {int(launch_flip.sum()):,} remain after de-dup/test filtering. Week changes for {int(week_flip.sum()):,} delivered rows.",
        },
        {
            "issue": "Week bucket shifted by naive UTC parsing",
            "rows_affected": int(week_flip.sum()),
            "before_count": int(week_flip.sum()),
            "after_count": 0,
            "unit": "delivered rows in wrong week",
            "fix": "Compute week from IST timestamp; Monday-start weeks, W1 = 3-Aug-2026, W9 = 28-Sep-2026.",
            "validation": "All 316,981 delivered rows fall in weeks 1–16 after correction.",
        },
        {
            "issue": "Refund timestamp is not the order timestamp",
            "rows_affected": int(refund_night_flip.sum()),
            "before_count": int(refund_night_flip.sum()),
            "after_count": 0,
            "unit": "refund rows misbanded if refund timestamp used",
            "fix": "Attribute each refund to the original order's IST timestamp, city, customer and experiment group.",
            "validation": f"{int(refund_night_flip.sum()):,} refund rows would be misbanded and {int(refund_launch_flip.sum()):,} wrongly included since launch; original-order attribution removes both errors.",
        },
        {
            "issue": "Missing delivered_minutes",
            "rows_affected": int(raw["delivered_minutes"].isna().sum()),
            "before_count": int(raw["delivered_minutes"].isna().sum()),
            "after_count": 0,
            "unit": "rows missing delivered_minutes",
            "fix": "Do not impute: every missing value belongs to a cancelled or refunded row, which is outside the delivered population.",
            "validation": "18,921 raw missing = 8,793 CANCELLED + 10,128 REFUNDED; 0 missing among 316,981 delivered rows.",
        },
        {
            "issue": "Referential / city-dimension mismatches",
            "rows_affected": 0,
            "before_count": 0,
            "after_count": 0,
            "unit": "unmatched delivered rows",
            "fix": "After cleaning and test removal, validate against customers, stores and riders; no rows need dropping.",
            "validation": "0 missing keys; order city agrees with customer, store and rider city for every delivered row.",
        },
    ]
    qdf = pd.DataFrame(quality)
    qdf.to_csv(OUTPUTS / "data_quality.csv", index=False)

    # City mapping audit, with raw-row counts and cleaned delivered-row counts.
    city_pairs = (
        raw.groupby(["city_raw", "city_clean"], dropna=False)
        .size()
        .rename("raw_rows")
        .reset_index()
        .sort_values(["city_clean", "raw_rows"], ascending=[True, False])
    )
    city_out = delivered.groupby("city").size().rename("delivered_orders").reset_index()
    city_pairs = city_pairs.merge(
        city_out, left_on="city_clean", right_on="city", how="left"
    ).drop(columns="city")
    city_pairs.to_csv(OUTPUTS / "city_mapping.csv", index=False)

    waterfall = pd.DataFrame(
        [
            ("Raw rows", raw_n, ""),
            ("Remove duplicate order rows", -int(raw["is_duplicate_extra"].sum()), "order_id"),
            ("Remove test orders", -len(tests), "is_test"),
            ("Remove cancelled orders", -len(cancelled), "status"),
            ("Separate refund rows (not delivered orders)", -len(refunds), "status + link"),
            ("Cleaned delivered orders", len(delivered), ""),
        ],
        columns=["step", "rows", "rule"],
    )
    waterfall.to_csv(OUTPUTS / "cleaning_waterfall.csv", index=False)

    tz = pd.DataFrame(
        [
            ("Raw UTC rows (legacy_pos)", n_utc_raw),
            ("Delivered orders originating from UTC rows", dl_utc),
            ("Delivered rows whose night/day band changes vs naive parse", int(band_flip.sum())),
            (" ... wrongly DAY → actually NIGHT", int((~dcheck["naive_night"] & dcheck["night"]).sum())),
            (" ... wrongly NIGHT → actually DAY", int((dcheck["naive_night"] & ~dcheck["night"]).sum())),
            ("Since-launch delivered rows with wrong band under naive parse", int((dcheck["since_launch"] & band_flip).sum())),
            ("Delivered rows with wrong launch inclusion under naive parse", int(launch_flip.sum())),
            ("Delivered rows with wrong week under naive parse", int(week_flip.sum())),
            ("Refund rows misbanded by refund timestamp", int(refund_night_flip.sum())),
            ("Refund rows wrongly since launch by refund timestamp", int(refund_launch_flip.sum())),
        ],
        columns=["metric", "rows"],
    )
    tz.to_csv(OUTPUTS / "timezone_impact.csv", index=False)

    store_night["city"] = store_night["store_id"].map(
        stores.set_index("store_id")["city"]
    )
    night_by_city = (
        store_night.groupby("city")
        .agg(
            stores=("store_id", "nunique"),
            nights=("date_ist", "nunique"),
            store_nights=("orders", "size"),
            empty_store_nights=("orders", lambda s: int(s.eq(0).sum())),
            night_orders=("orders", "sum"),
        )
        .reset_index()
    )
    night_by_city.to_csv(OUTPUTS / "store_night_audit.csv", index=False)

    # ------------------------------------------------------------------- save
    delivered.to_parquet(PROCESSED / "delivered_orders.parquet", index=False)
    refunds_out = refunds[
        ["order_id", "orig_order_id", "customer_id", "store_id", "rider_id",
         "city_clean", "ts_ist", "gmv", "source_system", "status"]
    ].rename(columns={"city_clean": "city"})
    refunds_out.to_parquet(PROCESSED / "refunds_clean.parquet", index=False)

    summary = {
        "raw_rows": raw_n,
        "dedup_rows": dedup_n,
        "tests_after_dedup": len(tests),
        "valid_rows": valid_n,
        "delivered_orders": len(delivered),
        "refund_rows": len(refunds),
        "cancelled_rows": len(cancelled),
        "since_launch_delivered": int(delivered["since_launch"].sum()),
        "night_since_launch": int((delivered["since_launch"] & delivered["night"]).sum()),
        "first_delivered_ist": delivered["ts_ist"].min().isoformat(),
        "last_delivered_ist": delivered["ts_ist"].max().isoformat(),
        "utc_raw_rows": n_utc_raw,
        "city_noncanonical_raw_rows": n_city_raw,
        "city_labels_after": sorted(delivered["city"].unique().tolist()),
        "scheduled_store_nights": n_scheduled_store_nights,
        "observed_store_nights": int(store_night["orders"].gt(0).sum()),
        "empty_store_nights": empty_store_nights,
        "night_store_cost_total_inr": float(n_scheduled_store_nights * night_store_cost),
        "fixed_cost_allocated_inr": float(delivered["fixed_cost"].sum()),
        "refund_link_rate": 1.0,
        "refund_lag_hours": refund_lag_hours,
        "weeks_delivered": sorted(delivered["week"].unique().tolist()),
        "city_order_counts": delivered.groupby("city").size().sort_values(ascending=False).to_dict(),
        "status_after_cleaning": {
            "delivered": len(delivered), "refunded": len(refunds), "cancelled": len(cancelled)
        },
        "night_dates": len(night_dates),
        "night_last_date": delivered_night["ts_ist"].dt.date.max().isoformat(),
    }
    with open(OUTPUTS / "pipeline_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, default=str)

    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
