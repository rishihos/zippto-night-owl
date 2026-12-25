"""Write the compact, browser-loadable order data for the static dashboard."""

from __future__ import annotations

import gzip
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dashboard" / "data"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    df = pd.read_parquet(ROOT / "data" / "processed" / "delivered_orders.parquet")
    export = pd.DataFrame(
        {
            "order_id": df["order_id"],
            "customer_id": df["customer_id"],
            "store_id": df["store_id"],
            "rider_id": df["rider_id"],
            "city": df["city"],
            "week": df["week"].astype(int),
            "week_start": df["week_start"],
            "hour": df["hour"].astype(int),
            "hour_band": df["band"],
            "experiment_group": df["experiment_group"],
            "gmv": df["gmv"].round(2),
            "discount": df["discount"].round(2),
            "delivery_fee": df["delivery_fee"].round(2),
            "refund_gmv": df["refund_gmv"].round(2),
            "net_gmv": df["net_gmv"].round(2),
            "net_revenue": df["net_revenue"].round(4),
            "rider_cost": df["rider_cost"].round(2),
            "packaging_cost": df["packaging_cost"].astype(float),
            "fixed_cost": df["fixed_cost"].round(4),
            "variable_cm": df["variable_cm"].round(4),
            "contribution_margin": df["contribution_margin"].round(4),
            "promised_minutes": df["promised_minutes"].astype(int),
            "delivered_minutes": df["delivered_minutes"].astype(int),
            "on_time": df["on_time"].astype(int),
            "ts_ist": df["ts_ist"].astype(str),
            "since_launch": df["since_launch"].astype(int),
        }
    )
    target = OUT / "orders.csv.gz"
    with gzip.open(target, "wt", encoding="utf-8", newline="", compresslevel=9) as f:
        export.to_csv(f, index=False)
    print(f"Wrote {target} : {target.stat().st_size/1024/1024:.2f} MB; {len(export):,} rows, {len(export.columns)} cols")


if __name__ == "__main__":
    main()
