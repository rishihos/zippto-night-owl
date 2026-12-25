"""Zippto Night Owl — Decision Room (Streamlit Python edition).

Reproduces the static HTML/CSS/JS dashboard interface in pure Python for
local execution and Streamlit Community Cloud deployment.
"""

from __future__ import annotations

import html
import json
import math
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

# --------------------------------------------------------------------- config
ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "dashboard" / "data"
ANALYSIS_PATH = DATA_DIR / "analysis.json"
ORDERS_CSV_PATH = DATA_DIR / "orders.csv"
ORDERS_GZ_PATH = DATA_DIR / "orders.csv.gz"
ORDERS_PARQUET_PATH = ROOT / "data" / "processed" / "delivered_orders.parquet"
REPORT_PDF_PATH = ROOT / "report" / "Zippto_Night_Owl_Report.pdf"
MEMO_PDF_PATH = ROOT / "report" / "Zippto_CFO_Memo_1page.pdf"

REPO_URL = "https://github.com/rishihos/zippto-night-owl"
REPORT_URL = f"{REPO_URL}/blob/main/report/Zippto_Night_Owl_Report.pdf"
MEMO_URL = f"{REPO_URL}/blob/main/report/Zippto_CFO_Memo_1page.pdf"
SQL_URL = f"{REPO_URL}/blob/main/sql/queries.sql"

CITIES = ["Bengaluru", "Gurugram", "Hyderabad", "Mumbai"]
BAND_OPTIONS = {
    "all": "Day + night",
    "night": "Night · 00:00–04:00",
    "day": "Day · 04:00–24:00",
}
GROUP_OPTIONS = {
    "all": "All customers",
    "free_delivery": "Free delivery",
    "control": "Control",
    "unassigned": "Unassigned · pre-launch",
}
SORT_OPTIONS = {
    "ts_ist": "Timestamp (IST)",
    "order_id": "Order ID",
    "city": "City",
    "week": "Week",
    "experiment_group": "Group",
    "gmv": "GMV",
    "contribution_margin": "Contribution margin",
}
METRIC_LABELS = {
    "conversion": "Night conversion · any night order",
    "orders_per_assigned_user": "Night orders per assigned user",
    "aov_gmv": "AOV · gross GMV per night order",
    "net_aov": "Net AOV · after refunds",
    "variable_cm_per_order": "Variable CM per night order",
    "variable_cm_per_assigned_user": "Variable CM per assigned user",
    "contribution_margin_per_order": "Fully-loaded CM per night order",
    "contribution_margin_per_assigned_user": "Fully-loaded CM per assigned user",
}
FAVICON_SVG = (
    "data:image/svg+xml,"
    "%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E"
    "%3Crect width='64' height='64' rx='16' fill='%23102a43'/%3E"
    "%3Ctext x='32' y='46' font-family='Georgia' font-size='42' font-weight='700' "
    "text-anchor='middle' fill='%23e79a1a'%3EZ%3C/text%3E%3C/svg%3E"
)
PAGE_SIZE = 25

st.set_page_config(
    page_title="Zippto Night Owl · Decision Room",
    page_icon=FAVICON_SVG,
    layout="wide",
    initial_sidebar_state="collapsed",
)


# ----------------------------------------------------------------- formatters
def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def is_finite(x: Any) -> bool:
    return isinstance(x, (int, float, np.integer, np.floating)) and math.isfinite(float(x))


def _indian_group(int_str: str) -> str:
    if len(int_str) <= 3:
        return int_str
    last3 = int_str[-3:]
    rest = int_str[:-3]
    groups = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    groups.reverse()
    return ",".join(groups) + "," + last3


def fmt_int(n: Any) -> str:
    if not is_finite(n):
        return "—"
    v = int(round(float(n)))
    sign = "−" if v < 0 else ""
    return sign + _indian_group(str(abs(v)))


def fmt_inr(n: Any, decimals: int = 0, explicit_sign: bool = False) -> str:
    if not is_finite(n):
        return "—"
    val = float(n)
    formatted = f"{abs(val):.{decimals}f}"
    if "." in formatted:
        whole, frac = formatted.split(".", 1)
        s = _indian_group(whole) + "." + frac
    else:
        s = _indian_group(formatted)
    if val < 0 and float(formatted) > 0:
        return "−₹" + s
    if explicit_sign and val > 0:
        return "+₹" + s
    return "₹" + s


def fmt_signed_inr(n: Any, decimals: int = 2) -> str:
    if not is_finite(n):
        return "—"
    val = float(n)
    if val < 0:
        return fmt_inr(val, decimals, False)
    return "+" + fmt_inr(val, decimals, False)


def fmt_compact_inr(n: Any) -> str:
    if not is_finite(n):
        return "—"
    val = float(n)
    sign = "−" if val < 0 else ""
    a = abs(val)
    if a >= 1e7:
        return f"{sign}₹{a / 1e7:.2f} Cr"
    if a >= 1e5:
        return f"{sign}₹{a / 1e5:.1f} L"
    return fmt_inr(val, 0)


def fmt_pct(n: Any, decimals: int = 1, explicit_sign: bool = False) -> str:
    if not is_finite(n):
        return "—"
    val = float(n)
    sign = "+" if explicit_sign and val > 0 else ""
    if val < 0:
        return f"−{abs(val):.{decimals}f}%"
    return f"{sign}{val:.{decimals}f}%"


def fmt_number(n: Any, decimals: int = 2, explicit_sign: bool = False) -> str:
    if not is_finite(n):
        return "—"
    val = float(n)
    sign = "+" if explicit_sign and val > 0 else ("−" if val < 0 else "")
    return f"{sign}{abs(val):.{decimals}f}"


def fmt_p(p: Any) -> str:
    if not is_finite(p):
        return "—"
    val = float(p)
    if val < 0.001:
        return "<0.001"
    return f"{val:.3f}"


def fmt_gap(x: Any, decimals: int = 4) -> str:
    if not is_finite(x):
        return "—"
    val = float(x)
    if abs(val) < 0.5 * (10 ** (-decimals)):
        return "≈0." + "0" * decimals
    sign = "+" if val >= 0 else "−"
    return f"{sign}{abs(val):.{decimals}f}"


def week_label(w: int) -> str:
    start = date(2026, 8, 3) + timedelta(days=7 * (int(w) - 1))
    end = start + timedelta(days=6)
    m1 = start.strftime("%b")
    m2 = end.strftime("%b")
    if m1 == m2:
        return f"Week {int(w)} · {start.day} {m1}–{end.day} {m2}"
    return f"Week {int(w)} · {start.day} {m1}– {end.day} {m2}"


def short_week(w: int | str) -> str:
    return f"Week {w}"


def group_label(g: str) -> str:
    if g == "free_delivery":
        return "Free delivery"
    if g == "control":
        return "Control"
    if g == "unassigned":
        return "Unassigned"
    return str(g)


def group_pill_class(g: str) -> str:
    if g == "free_delivery":
        return "pill-group-free"
    if g == "control":
        return "pill-group-control"
    return "pill-group-unassigned"


def render_html(markup: str) -> None:
    """Render HTML cleanly without Markdown code-block indentation issues."""
    if hasattr(st, "html"):
        st.html(markup)
    else:
        compact = "\n".join(line.lstrip() for line in markup.splitlines())
        st.markdown(compact, unsafe_allow_html=True)


# ------------------------------------------------------------------ load data
@st.cache_data(show_spinner=False)
def load_analysis() -> dict[str, Any]:
    with ANALYSIS_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


@st.cache_data(show_spinner="Loading 316,981 cleaned delivered orders…")
def load_orders() -> pd.DataFrame:
    dtype_map = {
        "order_id": "string",
        "customer_id": "string",
        "store_id": "string",
        "rider_id": "string",
        "city": "category",
        "week_start": "category",
        "hour_band": "category",
        "experiment_group": "category",
        "ts_ist": "string",
    }
    if ORDERS_CSV_PATH.exists():
        df = pd.read_csv(ORDERS_CSV_PATH, dtype=dtype_map)
    elif ORDERS_GZ_PATH.exists():
        df = pd.read_csv(ORDERS_GZ_PATH, compression="gzip", dtype=dtype_map)
    elif ORDERS_PARQUET_PATH.exists():
        raw = pd.read_parquet(ORDERS_PARQUET_PATH)
        df = pd.DataFrame(
            {
                "order_id": raw["order_id"].astype("string"),
                "customer_id": raw["customer_id"].astype("string"),
                "store_id": raw["store_id"].astype("string"),
                "rider_id": raw["rider_id"].astype("string"),
                "city": raw["city"].astype("category"),
                "week": raw["week"].astype("int16"),
                "week_start": raw["week_start"].astype("category"),
                "hour": raw["hour"].astype("int8"),
                "hour_band": raw["band"].astype("category"),
                "experiment_group": raw["experiment_group"].astype("category"),
                "gmv": raw["gmv"].round(2),
                "discount": raw["discount"].round(2),
                "delivery_fee": raw["delivery_fee"].round(2),
                "refund_gmv": raw["refund_gmv"].round(2),
                "net_gmv": raw["net_gmv"].round(2),
                "net_revenue": raw["net_revenue"].round(4),
                "rider_cost": raw["rider_cost"].round(2),
                "packaging_cost": raw["packaging_cost"].astype(float),
                "fixed_cost": raw["fixed_cost"].round(4),
                "variable_cm": raw["variable_cm"].round(4),
                "contribution_margin": raw["contribution_margin"].round(4),
                "promised_minutes": raw["promised_minutes"].astype("int16"),
                "delivered_minutes": raw["delivered_minutes"].astype("int16"),
                "on_time": raw["on_time"].astype("int8"),
                "ts_ist": raw["ts_ist"].astype(str),
                "since_launch": raw["since_launch"].astype("int8"),
            }
        )
    else:
        raise FileNotFoundError(
            "Could not find dashboard/data/orders.csv, dashboard/data/orders.csv.gz, "
            "or data/processed/delivered_orders.parquet."
        )

    df["week"] = df["week"].astype("int16")
    df["hour"] = df["hour"].astype("int8")
    df["promised_minutes"] = df["promised_minutes"].astype("int16")
    df["delivered_minutes"] = df["delivered_minutes"].astype("int16")
    df["on_time"] = df["on_time"].astype("int8")
    df["since_launch"] = df["since_launch"].astype("int8")
    df["ts_short"] = df["ts_ist"].str.slice(0, 16).str.replace("T", " ", regex=False)
    df["city_str"] = df["city"].astype(str)
    df["band_str"] = df["hour_band"].astype(str)
    df["group_str"] = df["experiment_group"].astype(str)
    return df


# ------------------------------------------------------------------------ css
def inject_css() -> None:
    css = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Newsreader:ital,opsz,wght@0,6..72,400..700;1,6..72,400..700&display=swap');

:root {
  --ink: #122131;
  --ink-soft: #2e4053;
  --muted: #6c7580;
  --faint: #9299a1;
  --paper: #f4f0e7;
  --paper-deep: #ebe4d6;
  --card: #fffdf9;
  --navy: #102a43;
  --navy-2: #1d425f;
  --amber: #e79a1a;
  --amber-soft: #fff1d3;
  --coral: #c9554a;
  --coral-soft: #fbe5e1;
  --teal: #167c69;
  --teal-soft: #dff1ec;
  --line: #ded7c9;
  --line-soft: #ece6db;
  --shadow: 0 12px 35px rgba(20, 35, 52, 0.06);
  --radius: 18px;
  --sans: "Aptos", "Segoe UI Variable", "Segoe UI", system-ui, -apple-system, sans-serif;
  --serif: Georgia, "Newsreader", "Times New Roman", serif;
}

/* Strip Streamlit chrome and match warm paper canvas */
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"],
[data-testid="stStatusWidget"], [data-testid="stHeader"] {
  display: none !important;
  visibility: hidden !important;
  height: 0 !important;
}
html, body, .stApp, [data-testid="stAppViewContainer"] {
  background:
    radial-gradient(circle at 88% 4%, rgba(231,154,26,.10), transparent 24rem),
    var(--paper) !important;
  color: var(--ink) !important;
  font-family: var(--sans) !important;
  font-size: 15px;
  line-height: 1.5;
  -webkit-font-smoothing: antialiased;
}
.block-container {
  max-width: 1500px !important;
  padding: 66px clamp(16px, 3.4vw, 54px) 34px !important;
  margin: 0 auto !important;
}
[data-testid="stVerticalBlock"] > div { gap: 0.75rem; }
div[data-testid="stHtml"] { margin: 0 !important; }
[data-testid="stElementContainer"] { margin-bottom: 0 !important; }

/* Sticky top navigation bar */
.z-topbar {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  height: 66px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 clamp(18px, 4vw, 56px);
  background: var(--navy);
  color: #fff;
  z-index: 999;
  box-shadow: 0 2px 0 rgba(255,255,255,.06), 0 10px 25px rgba(8,22,36,.14);
}
.z-brand { display: inline-flex; align-items: center; gap: 11px; text-decoration: none; color: #fff; }
.z-brand-mark {
  width: 35px; height: 35px; border-radius: 10px; background: var(--amber);
  color: var(--navy); display: grid; place-items: center; font-weight: 900; font-size: 21px;
  box-shadow: inset 0 -3px 0 rgba(0,0,0,.12); font-family: var(--serif);
}
.z-brand-text { display: flex; flex-direction: column; line-height: 1.15; }
.z-brand-text strong { font-size: 19px; letter-spacing: .01em; color: #fff; }
.z-brand-text small { font-size: 10.5px; text-transform: uppercase; letter-spacing: .13em; color: #b8c7d5; }
.z-top-links { display: flex; align-items: center; gap: 24px; font-size: 13px; }
.z-top-links a { color: #dce6ed; text-decoration: none; border-bottom: 1px solid transparent; padding: 4px 0; }
.z-top-links a:hover { color: #fff; border-color: var(--amber); }

/* Hero */
div[class*="st-key-hero_grid"] {
  padding: clamp(28px, 4.4vw, 56px) 0 18px !important;
}
.eyebrow {
  margin: 0 0 11px; text-transform: uppercase; letter-spacing: .14em;
  font-size: 10.5px; font-weight: 800; color: #92702c;
}
.z-hero-copy h1 {
  font-family: var(--serif); font-weight: 600; letter-spacing: -.035em;
  font-size: clamp(38px, 5vw, 72px); line-height: .98; margin: 0 0 18px; color: var(--navy);
  max-width: 900px;
}
.z-hero-copy h1 em { color: var(--coral); font-weight: 600; font-style: italic; }
.z-hero-lede {
  max-width: 700px; font-size: clamp(15px, 1.25vw, 18px); color: var(--ink-soft);
  margin: 0; line-height: 1.58;
}
div[class*="st-key-hero_decision_card"] {
  background: var(--navy) !important; color: #eef4f7 !important; border-radius: 20px !important;
  padding: 24px 25px 20px !important; border: 1px solid rgba(255,255,255,.09) !important;
  box-shadow: 0 22px 45px rgba(16,42,67,.2) !important;
  position: relative !important; overflow: hidden !important;
}
div[class*="st-key-hero_decision_card"]::after {
  content: ""; position: absolute; width: 150px; height: 150px; border-radius: 50%;
  background: rgba(231,154,26,.18); right: -55px; top: -60px; pointer-events: none;
}
.z-decision-label {
  display: block; font-size: 10px; letter-spacing: .15em; text-transform: uppercase;
  color: #f6bd56; font-weight: 800; margin-bottom: 8px;
}
.z-decision-inner strong {
  display: block; font-family: var(--serif); font-size: 24px; line-height: 1.15;
  font-weight: 500; margin-bottom: 9px; position: relative; z-index: 1; color: #fff;
}
.z-decision-inner p {
  color: #b9c9d6; font-size: 13px; line-height: 1.55; margin: 0 0 6px;
  position: relative; z-index: 1;
}
.z-decision-inner p b { color: #fff; }

/* Custom Streamlit button styles via container keys */
div[class*="st-key-tab_bar"] {
  border-bottom: 1px solid var(--line);
  padding-bottom: 0;
  margin: 4px 0 18px;
}
div[class*="st-key-tab_btn_"] button {
  background: transparent !important;
  border: 0 !important;
  border-bottom: 3px solid transparent !important;
  border-radius: 0 !important;
  box-shadow: none !important;
  color: var(--muted) !important;
  font-weight: 700 !important;
  font-size: 13px !important;
  padding: 11px 16px 12px !important;
  min-height: 0 !important;
  white-space: nowrap !important;
  margin-bottom: -1px !important;
}
div[class*="st-key-tab_btn_"] button:hover {
  color: var(--ink) !important;
  background: transparent !important;
}
div[class*="st-key-tab_btn_active_"] button {
  color: var(--navy) !important;
  border-bottom-color: var(--amber) !important;
}

div[class*="st-key-hero_cta"] button,
div[class*="st-key-exp_snap_cta"] button {
  background: transparent !important;
  border: 0 !important;
  padding: 2px 0 !important;
  min-height: 0 !important;
  box-shadow: none !important;
  color: #9a6414 !important;
  font-size: 12px !important;
  font-weight: 800 !important;
}
div[class*="st-key-hero_cta"] button:hover,
div[class*="st-key-exp_snap_cta"] button:hover {
  text-decoration: underline !important;
  background: transparent !important;
}
div[class*="st-key-hero_cta"] {
  position: relative;
  z-index: 5;
  margin-top: 4px !important;
}
div[class*="st-key-hero_cta"] button {
  color: #f6bd56 !important;
  font-size: 13px !important;
  font-weight: 700 !important;
}
div[class*="st-key-dl_report_pdf"] button,
div[class*="st-key-dl_memo_pdf"] button {
  background: #fffdf8 !important;
  border: 1px solid #cfc6b6 !important;
  border-radius: 9px !important;
  color: var(--ink-soft) !important;
  font-weight: 700 !important;
  font-size: 11.5px !important;
  padding: 7px 12px !important;
}
div[class*="st-key-dl_report_pdf"] button:hover,
div[class*="st-key-dl_memo_pdf"] button:hover {
  border-color: var(--amber) !important;
  color: #7a5312 !important;
}

/* Filter bar card */
div[class*="st-key-filter_bar"] {
  background: rgba(255,253,249,.92) !important;
  border: 1px solid var(--line) !important;
  border-radius: 16px !important;
  padding: 13px 16px 12px !important;
  box-shadow: 0 5px 18px rgba(30,42,55,.04) !important;
}
div[class*="st-key-filter_bar"] label p,
div[class*="st-key-order_tools"] label p {
  font-size: 10px !important;
  text-transform: uppercase !important;
  letter-spacing: .1em !important;
  color: var(--muted) !important;
  font-weight: 800 !important;
  margin-bottom: 2px !important;
}
div[class*="st-key-filter_bar"] [data-baseweb="select"] > div {
  background-color: #fffdf8 !important;
  border: 1px solid #d9d2c4 !important;
  border-radius: 9px !important;
  font-size: 13px !important;
  font-weight: 600 !important;
  color: var(--ink) !important;
  min-height: 38px !important;
}
div[class*="st-key-filter_bar"] [data-baseweb="select"] > div:hover {
  border-color: #bdb39e !important;
}
div[class*="st-key-reset_filters"] button,
div[class*="st-key-export_csv"] button,
div[class*="st-key-prev_page"] button,
div[class*="st-key-next_page"] button,
div[class*="st-key-open_order_btn"] button,
div[class*="st-key-sort_dir_btn"] button {
  background: transparent !important;
  border: 1px solid #cfc6b6 !important;
  border-radius: 9px !important;
  color: var(--ink-soft) !important;
  font-weight: 700 !important;
  font-size: 12px !important;
  padding: 7px 13px !important;
  min-height: 38px !important;
}
div[class*="st-key-reset_filters"] button:hover,
div[class*="st-key-export_csv"] button:hover,
div[class*="st-key-prev_page"] button:hover,
div[class*="st-key-next_page"] button:hover,
div[class*="st-key-open_order_btn"] button:hover,
div[class*="st-key-sort_dir_btn"] button:hover {
  background: #f5efe3 !important;
  color: var(--ink) !important;
  border-color: #bdb39e !important;
}
div[class*="st-key-reset_filters"] { padding-top: 22px; }
div[class*="st-key-sort_dir_btn"] { padding-top: 22px; }
div[class*="st-key-open_order_btn"] { padding-top: 22px; }

/* Card shells wrapping Streamlit charts / widgets */
div[class*="st-key-card_weekly"],
div[class*="st-key-card_city"],
div[class*="st-key-card_orders"],
div[class*="st-key-card_novelty"],
div[class*="st-key-card_exp_snap"] {
  background: var(--card) !important;
  border: 1px solid var(--line) !important;
  border-radius: var(--radius) !important;
  padding: 20px 21px 16px !important;
  box-shadow: var(--shadow) !important;
}
div[class*="st-key-card_orders"] [data-testid="stTextInput"] input {
  background: #fffdf8 !important;
  border: 1px solid #d5ccbc !important;
  border-radius: 9px !important;
  font-size: 12px !important;
  color: var(--ink) !important;
}
div[class*="st-key-card_orders"] [data-baseweb="select"] > div {
  background: #fffdf8 !important;
  border: 1px solid #d5ccbc !important;
  border-radius: 9px !important;
  font-size: 12px !important;
  color: var(--ink) !important;
  min-height: 38px !important;
}

/* Filter summary strip */
.filter-summary {
  display: flex; flex-wrap: wrap; align-items: center; gap: 7px; min-height: 34px;
  padding: 6px 4px 2px; color: var(--muted); font-size: 12px;
}
.filter-summary .slice-label { color: var(--ink); font-weight: 700; }
.dot { color: var(--faint); }
.drill-hint { margin-left: auto; color: #8b7350; font-size: 11.5px; }

/* KPI grid */
.kpi-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); grid-auto-rows: 1fr; gap: 12px; margin: 2px 0 6px; }
.kpi {
  background: var(--card); border: 1px solid var(--line); border-radius: 15px;
  padding: 15px 16px 13px; box-shadow: 0 5px 18px rgba(30,42,55,.035);
  position: relative; overflow: hidden; min-height: 120px; height: 100%; box-sizing: border-box;
}
.kpi::before { content: ""; position: absolute; left: 0; top: 0; width: 100%; height: 3px; background: var(--amber); opacity: .92; }
.kpi-margin::before { background: var(--coral); }
.kpi-label { margin: 0 0 8px; font-size: 10.5px; letter-spacing: .075em; text-transform: uppercase; color: var(--muted); font-weight: 800; }
.kpi-label small { text-transform: none; letter-spacing: 0; font-weight: 600; color: var(--faint); }
.kpi-value { margin: 0; font-family: var(--serif); font-size: clamp(21px, 2vw, 29px); line-height: 1.1; letter-spacing: -.025em; color: var(--navy); white-space: nowrap; }
.kpi-margin .kpi-value.negative { color: var(--coral); }
.kpi-margin .kpi-value.positive { color: var(--teal); }
.kpi-foot { margin: 8px 0 0; font-size: 11px; color: var(--muted); line-height: 1.35; }

/* Editorial cards */
.card {
  background: var(--card); border: 1px solid var(--line); border-radius: var(--radius);
  padding: 20px 21px; box-shadow: var(--shadow); min-width: 0; width: 100%; box-sizing: border-box;
}
.card-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; margin-bottom: 10px; }
.card-kicker { margin: 0 0 4px; font-size: 9.5px; letter-spacing: .13em; text-transform: uppercase; color: #91712f; font-weight: 800; }
.card-title { margin: 0; font-family: var(--serif); font-size: 22px; font-weight: 600; line-height: 1.18; letter-spacing: -.015em; color: var(--navy); }
.card-note { margin: 6px 0 0; font-size: 11px; color: var(--muted); line-height: 1.5; }
.legend { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; font-size: 10.5px; color: var(--muted); white-space: nowrap; padding-top: 3px; }
.swatch { display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 4px; vertical-align: -1px; }
.swatch-orders { background: var(--amber); }
.swatch-margin { background: var(--navy-2); }
.swatch-day { background: #8ea4b4; }
.swatch-night { background: var(--coral); }
.swatch-control { background: #456078; }

/* Bridge */
.bridge { display: flex; flex-direction: column; }
.bridge-row {
  display: grid; grid-template-columns: minmax(150px, 1.4fr) minmax(80px, .6fr) 1.25fr;
  align-items: center; gap: 12px; padding: 7px 0; border-bottom: 1px dashed var(--line-soft); font-size: 12.5px;
}
.bridge-row:last-child { border-bottom: 0; }
.bridge-row .bridge-label { color: var(--ink-soft); }
.bridge-row .bridge-label small { color: var(--faint); display: block; font-size: 10px; }
.bridge-row .bridge-value { text-align: right; font-variant-numeric: tabular-nums; font-weight: 700; white-space: nowrap; color: var(--ink); }
.bridge-track { height: 8px; border-radius: 8px; background: #f2ede3; overflow: hidden; position: relative; }
.bridge-fill { height: 100%; border-radius: 8px; background: var(--navy-2); min-width: 2px; }
.bridge-row.negative .bridge-fill { background: var(--coral); }
.bridge-row.positive .bridge-fill { background: var(--teal); }
.bridge-row.total { border-top: 2px solid var(--line); border-bottom: 0; margin-top: 4px; padding-top: 11px; font-weight: 800; color: var(--navy); }
.bridge-row.total .bridge-value { font-family: var(--serif); font-size: 18px; color: var(--navy); }
.bridge-row.drawer-row { grid-template-columns: 1.5fr .8fr; }
.bridge-row.drawer-row .bridge-track { display: none; }

/* Experiment snapshot */
.exp-snapshot { display: grid; grid-template-columns: 1fr 1fr; gap: 9px; margin-top: 6px; }
.exp-tile { border: 1px solid var(--line-soft); border-radius: 12px; padding: 12px 13px; background: #fbf7ee; min-width: 0; }
.exp-tile .label { color: var(--muted); font-size: 10px; text-transform: uppercase; letter-spacing: .07em; font-weight: 800; margin: 0 0 5px; }
.exp-tile .vals { display: flex; flex-wrap: wrap; align-items: baseline; gap: 5px; margin-bottom: 4px; color: var(--muted); font-size: 12px; }
.exp-tile .vals strong { font-family: var(--serif); color: var(--navy); font-size: 21px; font-weight: 600; }
.exp-tile .delta { font-size: 12px; font-weight: 800; color: var(--coral); }
.exp-tile .delta.up { color: var(--teal); }
.exp-tile .delta.down { color: var(--coral); }
.exp-tile .delta.neutral { color: var(--muted); }
.exp-tile .ci { font-size: 10.5px; color: var(--muted); }

/* Orders table */
.count-badge {
  display: inline-block; font-family: var(--sans); font-size: 11px; letter-spacing: 0;
  background: var(--amber-soft); color: #7a5312; border-radius: 100px; padding: 3px 9px;
  vertical-align: 3px; font-weight: 800; margin-left: 6px;
}
.table-wrap { overflow: auto; max-height: 540px; margin-top: 6px; border: 1px solid var(--line-soft); border-radius: 11px; background: var(--card); }
.orders-table { width: 100%; border-collapse: collapse; min-width: 960px; font-size: 12px; }
.orders-table th {
  text-align: left; background: #f8f3e9; color: var(--muted); font-size: 9.5px; text-transform: uppercase;
  letter-spacing: .07em; padding: 10px 10px; position: sticky; top: 0; z-index: 3; white-space: nowrap;
  border-bottom: 1px solid var(--line); font-weight: 800;
}
.orders-table td { padding: 8px 10px; border-bottom: 1px solid #f0eadf; white-space: nowrap; color: var(--ink-soft); }
.orders-table tr:last-child td { border-bottom: 0; }
.orders-table tbody tr:hover td { background: #fcf6e9; }
.orders-table .num { text-align: right; font-variant-numeric: tabular-nums; }
.orders-table td.negative { color: var(--coral); font-weight: 700; }
.orders-table td.positive { color: var(--teal); font-weight: 700; }
.order-id-strong { color: #8d5f12; font-weight: 800; font-size: 12px; }
.order-cust { font-size: 10px; color: #9299a1; display: block; }
.pill { display: inline-block; border-radius: 100px; padding: 3px 8px; font-size: 9.5px; font-weight: 800; letter-spacing: .01em; white-space: nowrap; }
.pill-night { background: var(--coral-soft); color: #99382f; }
.pill-day { background: #edf1f4; color: #536a7c; }
.pill-on { background: var(--teal-soft); color: #0e6454; }
.pill-late { background: var(--coral-soft); color: #99382f; }
.pill-group-free { background: var(--amber-soft); color: #7a5312; }
.pill-group-control { background: #e8eef3; color: #456078; }
.pill-group-unassigned { background: #f0ece5; color: #7d7569; }
.empty-row { text-align: center !important; padding: 40px 16px !important; color: var(--muted) !important; }
.page-info { color: var(--muted); font-size: 11.5px; padding-top: 10px; }

/* Dialog drawer styling */
.tag-row { display: flex; flex-wrap: wrap; gap: 6px; margin: 6px 0 18px; }
.drawer-kpis { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-bottom: 18px; }
.drawer-kpi { background: #faf5ec; border: 1px solid var(--line-soft); border-radius: 10px; padding: 10px; min-width: 0; }
.drawer-kpi span { display: block; color: var(--muted); font-size: 9px; text-transform: uppercase; letter-spacing: .08em; margin-bottom: 3px; font-weight: 800; }
.drawer-kpi strong { display: block; font-size: 15px; font-variant-numeric: tabular-nums; white-space: nowrap; color: var(--navy); }
.drawer-sec-title { margin: 16px 0 8px; font-size: 10px; letter-spacing: .13em; text-transform: uppercase; color: #91712f; font-weight: 800; }
.drawer-meta { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 18px; font-size: 12px; border-top: 1px solid var(--line); padding-top: 15px; margin-top: 6px; }
.drawer-meta div span { display: block; color: var(--muted); font-size: 10px; margin-bottom: 2px; }
.drawer-meta div b { font-weight: 650; color: var(--ink-soft); word-break: break-all; }

/* Experiment tab */
.section-intro { max-width: 950px; padding: 10px 0 18px; }
.section-intro h2 { font-family: var(--serif); font-weight: 600; font-size: clamp(30px, 3.8vw, 50px); line-height: 1.04; letter-spacing: -.025em; color: var(--navy); margin: 0 0 12px; }
.section-intro > p:last-child { color: var(--ink-soft); max-width: 800px; margin: 0; font-size: 15px; }
.verdict-banner {
  display: grid; grid-template-columns: 1.25fr 1fr 1fr 1fr; gap: 0;
  border-radius: var(--radius); overflow: hidden; border: 1px solid var(--line); background: var(--navy); color: #fff;
  box-shadow: 0 18px 36px rgba(16,42,67,.15); margin-bottom: 14px;
}
.verdict-main { padding: 25px 26px; }
.verdict-main .eyebrow { color: #f5b84e; }
.verdict-main h3 { font-family: var(--serif); font-size: 28px; font-weight: 500; line-height: 1.1; margin: 0 0 8px; color: #fff; }
.verdict-main p { margin: 0; color: #b8c9d6; font-size: 12.5px; line-height: 1.55; }
.verdict-stat { padding: 25px 21px; border-left: 1px solid rgba(255,255,255,.13); }
.verdict-stat span { display: block; font-size: 9.5px; letter-spacing: .11em; text-transform: uppercase; color: #9eb2c3; font-weight: 800; margin-bottom: 12px; }
.verdict-stat strong { display: block; font-family: var(--serif); font-size: 31px; font-weight: 500; line-height: 1.05; margin-bottom: 5px; color: #fff; }
.verdict-stat strong.bad { color: #ff9c8d; }
.verdict-stat strong.good { color: #88dfc9; }
.verdict-stat small { display: block; color: #b4c5d4; font-size: 10.5px; line-height: 1.4; }

.table-card { padding: 0; overflow: hidden; margin-bottom: 14px; }
.table-card .card-head { padding: 20px 21px 10px; margin-bottom: 0; }
.table-scroll { overflow-x: auto; }
.readout-table { width: 100%; border-collapse: collapse; font-size: 12px; min-width: 850px; }
.readout-table th { background: #f8f3e9; border-top: 1px solid var(--line-soft); border-bottom: 1px solid var(--line); padding: 10px 13px; text-align: left; font-size: 9.5px; letter-spacing: .055em; text-transform: uppercase; color: var(--muted); font-weight: 800; white-space: nowrap; }
.readout-table th.num, .readout-table td.num { text-align: right; font-variant-numeric: tabular-nums; }
.readout-table td { padding: 10px 13px; border-bottom: 1px solid var(--line-soft); color: var(--ink-soft); }
.readout-table tr:last-child td { border-bottom: 0; }
.readout-table tr.highlight td { background: #fff8ea; }
.readout-table .metric-name { font-weight: 700; color: var(--ink); }
.readout-table .effect { font-weight: 800; white-space: nowrap; }
.readout-table .effect.neg { color: var(--coral); }
.readout-table .effect.pos { color: var(--teal); }
.readout-table .ns { color: var(--muted); font-weight: 600; }
.readout-table .sig { color: #6f531d; font-weight: 700; }
.readout-note { padding: 12px 21px 15px; font-size: 11px; color: var(--muted); border-top: 1px solid var(--line-soft); margin: 0; }

.decay-list { display: flex; flex-direction: column; gap: 10px; }
.decay-item { border: 1px solid var(--line-soft); background: #fbf7ee; border-radius: 12px; padding: 13px 14px; }
.decay-item .d-label { margin: 0 0 7px; font-size: 10px; letter-spacing: .07em; text-transform: uppercase; color: #91712f; font-weight: 800; }
.decay-flow { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 13px; color: var(--muted); }
.decay-flow strong { font-family: var(--serif); font-size: 21px; color: var(--navy); font-weight: 600; }
.decay-flow b { color: var(--coral); font-size: 19px; }
.decay-item p { margin: 6px 0 0; color: var(--muted); font-size: 11px; line-height: 1.45; }

.check-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px 28px; }
.check-item h4 { margin: 0 0 5px; font-size: 12px; color: var(--navy); font-weight: 700; }
.check-item p { margin: 0; font-size: 12px; color: var(--ink-soft); line-height: 1.55; }
.check-ok { display: inline-block; color: var(--teal); font-weight: 800; margin-right: 5px; }
.check-warn { display: inline-block; color: #967022; font-weight: 800; margin-right: 5px; }

/* Answers */
.answers-list { display: flex; flex-direction: column; gap: 9px; }
.answer-card { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 0; box-shadow: 0 5px 18px rgba(30,42,55,.035); overflow: hidden; }
.answer-card summary { cursor: pointer; list-style: none; display: grid; grid-template-columns: 37px 1fr; gap: 10px; padding: 15px 18px; align-items: start; }
.answer-card summary::-webkit-details-marker { display: none; }
.answer-card summary:hover { background: #fcf7ec; }
.answer-num { width: 30px; height: 30px; display: grid; place-items: center; border-radius: 9px; background: var(--navy); color: var(--amber); font-family: var(--serif); font-weight: 700; font-size: 17px; }
.answer-q { display: block; margin: 0 0 3px; font-size: 10px; letter-spacing: .05em; text-transform: uppercase; color: var(--muted); font-weight: 800; }
.answer-text { display: block; margin: 0; font-size: 14px; color: var(--ink); line-height: 1.5; }
.answer-body { border-top: 1px solid var(--line-soft); padding: 0 18px 17px 65px; }
.answer-body p { color: var(--muted); font-size: 11px; margin: 12px 0 7px; }
.answer-body pre { margin: 0; padding: 15px 16px; overflow-x: auto; background: var(--navy); color: #dce9ee; border-radius: 10px; font-size: 11px; line-height: 1.55; }
.answer-body code { font-family: "Cascadia Code", "SFMono-Regular", Consolas, monospace; color: #dce9ee; background: transparent; }
.answer-body p code { color: var(--navy); background: #efe9dc; padding: 1px 5px; border-radius: 4px; }

/* Method */
.def-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 13px; }
.def-card { background: #fbf7ee; border: 1px solid var(--line-soft); border-radius: 13px; padding: 15px 16px; }
.def-card h4 { margin: 0 0 5px; font-size: 12px; color: var(--navy); font-weight: 700; }
.def-card p { margin: 0; color: var(--ink-soft); font-size: 12px; line-height: 1.55; }
.formula { background: var(--navy); color: #e4edf2; border-radius: 13px; padding: 16px 19px; font-size: 12px; line-height: 1.75; overflow-x: auto; font-family: "Cascadia Code", "SFMono-Regular", Consolas, monospace; }
.formula b { color: #f7bb53; }
.quality-table { width: 100%; border-collapse: collapse; min-width: 960px; font-size: 11.5px; }
.quality-table th { text-align: left; background: #f8f3e9; padding: 9px 11px; font-size: 9px; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); border-bottom: 1px solid var(--line); }
.quality-table td { border-bottom: 1px solid var(--line-soft); padding: 9px 11px; color: var(--ink-soft); vertical-align: top; }
.quality-table tr:last-child td { border-bottom: 0; }
.quality-table td:first-child { font-weight: 700; color: var(--ink); min-width: 170px; }
.quality-table td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.quality-table code { font-family: "Cascadia Code", "SFMono-Regular", Consolas, monospace; background: #f2ece0; padding: 1px 4px; border-radius: 4px; color: var(--ink); }
.ai-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 13px; }
.ai-card { border-radius: 13px; padding: 17px 18px; border: 1px solid var(--line-soft); background: #fbf7ee; }
.ai-card h4 { margin: 0 0 7px; color: var(--navy); font-family: var(--serif); font-size: 21px; }
.ai-card p { margin: 0; color: var(--ink-soft); font-size: 12px; line-height: 1.58; }
.ai-card.wrong { background: var(--coral-soft); border-color: #efc9c1; }
.ai-card code { background: rgba(16,42,67,.08); padding: 1px 4px; border-radius: 4px; color: var(--navy); }
.repo-links { display: flex; flex-wrap: wrap; gap: 9px; margin-top: 14px; }
.repo-links a { text-decoration: none; border: 1px solid #cfc6b6; border-radius: 9px; padding: 8px 11px; font-size: 11.5px; font-weight: 700; color: var(--ink-soft); background: #fffdf8; }
.repo-links a:hover { border-color: var(--amber); color: #7a5312; }
.grid-2-html { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-bottom: 14px; }

/* Footer */
.page-footer { margin-top: 30px; padding-top: 16px; border-top: 1px solid var(--line); display: flex; justify-content: space-between; gap: 16px; flex-wrap: wrap; color: var(--muted); font-size: 10.5px; }
.page-footer p { margin: 0; }

/* Responsive */
@media (max-width: 1180px) {
  .kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .verdict-banner { grid-template-columns: 1fr 1fr; }
  .verdict-main { grid-column: 1 / -1; }
  .verdict-stat:nth-child(2), .verdict-stat:nth-child(3) { border-top: 1px solid rgba(255,255,255,.13); }
}
@media (max-width: 900px) {
  .def-grid, .ai-grid, .grid-2-html { grid-template-columns: 1fr; }
  .drill-hint { margin-left: 0; width: 100%; }
}
@media (max-width: 640px) {
  .z-topbar { padding: 0 16px; height: 58px; }
  .block-container { padding-top: 58px !important; }
  .z-top-links { gap: 12px; font-size: 11px; }
  .z-top-links a:first-child { display: none; }
  .z-brand-text small { font-size: 8.5px; }
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .kpi { padding: 13px; min-height: 112px; }
  .verdict-banner { grid-template-columns: 1fr; }
  .verdict-stat { border-left: 0; border-top: 1px solid rgba(255,255,255,.13) !important; }
  .check-grid { grid-template-columns: 1fr; }
  .exp-snapshot { grid-template-columns: 1fr 1fr; }
  .answer-body { padding: 0 13px 15px 13px; }
}
</style>
"""
    render_html(css)


# -------------------------------------------------------------- state helpers
def init_state() -> None:
    defaults = {
        "active_tab": "overview",
        "f_city": "all",
        "f_band": "all",
        "f_week": "all",
        "f_group": "all",
        "search": "",
        "sort_key": "ts_ist",
        "sort_dir": "desc",
        "page": 1,
        "last_week_event": None,
        "last_city_event": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def switch_tab(tab: str) -> None:
    st.session_state["active_tab"] = tab


def reset_filters() -> None:
    st.session_state["f_city"] = "all"
    st.session_state["f_band"] = "all"
    st.session_state["f_week"] = "all"
    st.session_state["f_group"] = "all"
    st.session_state["search"] = ""
    st.session_state["page"] = 1
    st.session_state["last_week_event"] = None
    st.session_state["last_city_event"] = None
    st.toast("Filters reset")


def apply_filters(df: pd.DataFrame, ignore: str | None = None) -> pd.DataFrame:
    mask = np.ones(len(df), dtype=bool)
    if ignore != "city" and st.session_state["f_city"] != "all":
        mask &= df["city_str"].to_numpy() == st.session_state["f_city"]
    if ignore != "band" and st.session_state["f_band"] != "all":
        mask &= df["band_str"].to_numpy() == st.session_state["f_band"]
    if ignore != "week" and st.session_state["f_week"] != "all":
        mask &= df["week"].to_numpy() == int(st.session_state["f_week"])
    if ignore != "group" and st.session_state["f_group"] != "all":
        mask &= df["group_str"].to_numpy() == st.session_state["f_group"]
    return df.loc[mask]


def slice_label() -> str:
    parts = []
    if st.session_state["f_city"] != "all":
        parts.append(st.session_state["f_city"])
    if st.session_state["f_band"] == "night":
        parts.append("Night · 00:00–04:00 IST")
    elif st.session_state["f_band"] == "day":
        parts.append("Day · 04:00–24:00 IST")
    if st.session_state["f_week"] != "all":
        parts.append(short_week(st.session_state["f_week"]))
    if st.session_state["f_group"] != "all":
        g = st.session_state["f_group"]
        parts.append(group_label(g) + (" · pre-launch" if g == "unassigned" else " group"))
    return " · ".join(parts) if parts else "All cleaned delivered orders"


def aggregate_slice(df: pd.DataFrame) -> dict[str, float]:
    n = len(df)
    if n == 0:
        return {
            "orders": 0, "gmv": 0.0, "net_gmv": 0.0, "discount": 0.0, "delivery_fee": 0.0,
            "refund_gmv": 0.0, "net_revenue": 0.0, "rider": 0.0, "packaging": 0.0, "fixed": 0.0,
            "variable_cm": 0.0, "cm": 0.0, "on_time": 0, "night_orders": 0, "buyers": 0,
            "repeat_buyers": 0, "aov": math.nan, "cm_per_order": math.nan,
            "net_gmv_per_order": math.nan, "on_time_pct": math.nan, "repeat_rate": math.nan,
            "refund_rate": math.nan,
        }
    gmv = float(df["gmv"].sum())
    net_gmv = float(df["net_gmv"].sum())
    discount = float(df["discount"].sum())
    delivery_fee = float(df["delivery_fee"].sum())
    refund_gmv = float(df["refund_gmv"].sum())
    net_revenue = float(df["net_revenue"].sum())
    rider = float(df["rider_cost"].sum())
    packaging = float(df["packaging_cost"].sum())
    fixed = float(df["fixed_cost"].sum())
    variable_cm = float(df["variable_cm"].sum())
    cm = float(df["contribution_margin"].sum())
    on_time = int(df["on_time"].sum())
    night_orders = int((df["band_str"] == "night").sum())
    cust_counts = df["customer_id"].value_counts()
    buyers = int(len(cust_counts))
    repeat_buyers = int((cust_counts >= 2).sum())
    return {
        "orders": n,
        "gmv": gmv,
        "net_gmv": net_gmv,
        "discount": discount,
        "delivery_fee": delivery_fee,
        "refund_gmv": refund_gmv,
        "net_revenue": net_revenue,
        "rider": rider,
        "packaging": packaging,
        "fixed": fixed,
        "variable_cm": variable_cm,
        "cm": cm,
        "on_time": on_time,
        "night_orders": night_orders,
        "buyers": buyers,
        "repeat_buyers": repeat_buyers,
        "aov": gmv / n,
        "cm_per_order": cm / n,
        "net_gmv_per_order": net_gmv / n,
        "on_time_pct": 100.0 * on_time / n,
        "repeat_rate": 100.0 * repeat_buyers / buyers if buyers else math.nan,
        "refund_rate": 100.0 * (-refund_gmv) / gmv if gmv else math.nan,
    }


# ------------------------------------------------------------------ top + hero
def render_header() -> None:
    render_html(
        f"""
        <header class="z-topbar">
          <a class="z-brand" href="#top" aria-label="Zippto Night Owl home">
            <span class="z-brand-mark" aria-hidden="true">Z</span>
            <span class="z-brand-text">
              <strong>Zippto</strong>
              <small>Night Owl · Decision Room</small>
            </span>
          </a>
          <nav class="z-top-links" aria-label="Deliverables">
            <a href="{esc(REPORT_URL)}" target="_blank" rel="noopener">Report</a>
            <a href="{esc(MEMO_URL)}" target="_blank" rel="noopener">CFO memo</a>
            <a href="{esc(REPO_URL)}" target="_blank" rel="noopener">GitHub ↗</a>
          </nav>
        </header>
        """
    )


def render_hero() -> None:
    with st.container(key="hero_grid"):
        hc_left, hc_right = st.columns([1.65, 0.72], gap="large", vertical_alignment="bottom")
        with hc_left:
            render_html(
                """
                <div class="z-hero-copy">
                  <p class="eyebrow">India AI Open · Round 2 · Data Analyst (Build)</p>
                  <h1>The midnight window is a <em>margin problem.</em></h1>
                  <p class="z-hero-lede">Night delivery is fast and increasingly frequent, but it does not pay for its own store-night. Blanket free delivery buys frequency, not profit.</p>
                </div>
                """
            )
        with hc_right:
            with st.container(key="hero_decision_card"):
                render_html(
                    """
                    <div class="z-decision-inner">
                      <span class="z-decision-label">Recommendation</span>
                      <strong>Do not scale blanket night free delivery.</strong>
                      <p>Frequency rises <b>+14.9%</b>, yet variable contribution falls <b>−₹12.73</b> per assigned user. The lift fades to zero by week 16.</p>
                    </div>
                    """
                )
                st.button(
                    "Read the experiment →",
                    key="hero_cta",
                    on_click=switch_tab,
                    args=("experiment",),
                )


def render_tabs() -> str:
    tabs = [
        ("overview", "Overview"),
        ("experiment", "Experiment"),
        ("answers", "12 answers"),
        ("method", "Method & quality"),
    ]
    active = st.session_state["active_tab"]
    with st.container(key="tab_bar"):
        cols = st.columns([0.9, 1.0, 1.0, 1.45, 5.65], gap="small")
        for idx, (tid, label) in enumerate(tabs):
            key = f"tab_btn_active_{tid}" if active == tid else f"tab_btn_{tid}"
            with cols[idx]:
                st.button(label, key=key, on_click=switch_tab, args=(tid,))
    return st.session_state["active_tab"]


# --------------------------------------------------------------------- charts
def build_weekly_figure(df_no_week: pd.DataFrame, selected_week: str) -> go.Figure:
    grp = (
        df_no_week.groupby("week", observed=True)["contribution_margin"]
        .agg(orders="count", cm="sum")
        .reindex(range(1, 17))
    )
    weeks = list(range(1, 17))
    orders_vals = [int(grp.loc[w, "orders"]) if pd.notna(grp.loc[w, "orders"]) else 0 for w in weeks]
    cm_vals = [
        float(grp.loc[w, "cm"]) / float(grp.loc[w, "orders"])
        if pd.notna(grp.loc[w, "orders"]) and grp.loc[w, "orders"] > 0
        else None
        for w in weeks
    ]
    colors = [
        "#c9810e" if selected_week == str(w) else "#e79a1a"
        for w in weeks
    ]
    opacities = [0.95 if o > 0 else 0.25 for o in orders_vals]
    hover_text = [
        f"<b>{week_label(w)}</b><br>Orders: {fmt_int(o)}<br>Fully-loaded CM/order: "
        f"{'—' if c is None else fmt_inr(c, 2)}<br><i>Click bar to filter</i>"
        for w, o, c in zip(weeks, orders_vals, cm_vals)
    ]

    valid_cm = [c for c in cm_vals if c is not None]
    cmin = min(valid_cm) if valid_cm else 0.0
    cmax = max(valid_cm) if valid_cm else 100.0
    pad = max(5.0, (cmax - cmin) * 0.18)
    lo = cmin - pad if cmin < 0 else 0.0
    hi = max(cmax + pad, 20.0)
    max_orders = max(orders_vals) if max(orders_vals) > 0 else 1

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Bar(
            x=[f"W{w}" for w in weeks],
            y=orders_vals,
            customdata=weeks,
            name="Orders",
            marker=dict(color=colors, opacity=opacities, cornerradius=4),
            hovertemplate="%{text}<extra></extra>",
            text=hover_text,
            textposition="none",
            width=0.56,
        ),
        secondary_y=False,
    )
    fig.add_trace(
        go.Scatter(
            x=[f"W{w}" for w in weeks],
            y=cm_vals,
            mode="lines+markers",
            name="CM / order",
            line=dict(color="#1d425f", width=2.5),
            marker=dict(color="#fffdf9", size=7.5, line=dict(color="#1d425f", width=2)),
            hovertemplate="%{x}: <b>₹%{y:,.2f}</b> per order<extra></extra>",
            connectgaps=False,
        ),
        secondary_y=True,
    )

    shapes = []
    if lo < 0:
        shapes.append(
            dict(
                type="line", xref="paper", x0=0, x1=1, yref="y2", y0=0, y1=0,
                line=dict(color="#a8a093", width=1, dash="dash"),
            )
        )
    if selected_week != "all":
        wi = int(selected_week) - 1
        shapes.append(
            dict(
                type="rect",
                xref="x", x0=wi - 0.36, x1=wi + 0.36,
                yref="paper", y0=0, y1=1.02,
                fillcolor="rgba(231,154,26,0.12)",
                line=dict(color="#102a43", width=1.6, dash="dot"),
                layer="below",
            )
        )

    fig.update_layout(
        height=290,
        margin=dict(l=46, r=50, t=26, b=34),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
        hovermode="x",
        clickmode="event+select",
        font=dict(family="Segoe UI, system-ui, sans-serif", color="#6c7580", size=11),
        shapes=shapes,
        annotations=[
            dict(
                x=-0.01, y=1.10, xref="paper", yref="paper", text="ORDERS",
                showarrow=False, font=dict(size=10, color="#9299a1"), xanchor="left",
            ),
            dict(
                x=1.01, y=1.10, xref="paper", yref="paper", text="CM / ORDER (₹)",
                showarrow=False, font=dict(size=10, color="#9299a1"), xanchor="right",
            ),
        ],
    )
    fig.update_xaxes(
        showgrid=False,
        zeroline=False,
        tickfont=dict(size=11, color="#6c7580"),
        fixedrange=True,
    )
    fig.update_yaxes(
        range=[0, max_orders * 1.06],
        gridcolor="#e9e2d6",
        zeroline=False,
        tickformat=",.0f",
        tickfont=dict(size=11, color="#6c7580"),
        fixedrange=True,
        secondary_y=False,
    )
    fig.update_yaxes(
        range=[lo, hi],
        showgrid=False,
        zeroline=False,
        tickprefix="₹",
        tickformat=",.0f",
        tickfont=dict(size=11, color="#6c7580"),
        fixedrange=True,
        secondary_y=True,
    )
    return fig


def build_city_figure(
    df_no_city: pd.DataFrame, selected_city: str, band_filter: str
) -> go.Figure:
    grp = (
        df_no_city.groupby(["city_str", "band_str"], observed=True)["contribution_margin"]
        .agg(orders="count", cm="sum")
    )
    bands = ["day", "night"] if band_filter == "all" else [band_filter]

    fig = go.Figure()
    for band in bands:
        y_vals = []
        txt_vals = []
        hover_vals = []
        for city in CITIES:
            if (city, band) in grp.index and grp.loc[(city, band), "orders"] > 0:
                orders_n = int(grp.loc[(city, band), "orders"])
                val = float(grp.loc[(city, band), "cm"]) / orders_n
                y_vals.append(val)
                txt_vals.append(fmt_inr(val, 0))
                hover_vals.append(
                    f"<b>{city} · {band.title()}</b><br>CM / order: {fmt_inr(val, 2)}"
                    f"<br>Orders: {fmt_int(orders_n)}<br><i>Click bar to filter</i>"
                )
            else:
                y_vals.append(0.0)
                txt_vals.append("—")
                hover_vals.append(f"<b>{city} · {band.title()}</b><br>No delivered orders")
        fig.add_trace(
            go.Bar(
                x=CITIES,
                y=y_vals,
                customdata=CITIES,
                name="Day" if band == "day" else "Night",
                marker=dict(
                    color="#8ea4b4" if band == "day" else "#c9554a",
                    opacity=0.94,
                    cornerradius=4,
                ),
                text=txt_vals,
                textposition="outside",
                textfont=dict(size=11, color="#2e4053"),
                hovertext=hover_vals,
                hovertemplate="%{hovertext}<extra></extra>",
                width=0.28 if len(bands) == 2 else 0.42,
            )
        )

    shapes = [
        dict(
            type="line", xref="paper", x0=0, x1=1, yref="y", y0=0, y1=0,
            line=dict(color="#a8a093", width=1, dash="dash"),
        )
    ]
    if selected_city in CITIES:
        ci = CITIES.index(selected_city)
        shapes.append(
            dict(
                type="rect",
                xref="x", x0=ci - 0.43, x1=ci + 0.43,
                yref="paper", y0=0, y1=1.02,
                fillcolor="rgba(231,154,26,0.12)",
                line=dict(color="#c9810e", width=1.4, dash="dot"),
                layer="below",
            )
        )

    fig.update_layout(
        height=290,
        barmode="group",
        bargap=0.35,
        bargroupgap=0.14,
        margin=dict(l=46, r=16, t=26, b=34),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
        clickmode="event+select",
        font=dict(family="Segoe UI, system-ui, sans-serif", color="#6c7580", size=11),
        shapes=shapes,
    )
    fig.update_xaxes(
        showgrid=False,
        zeroline=False,
        tickfont=dict(size=12, color="#122131"),
        fixedrange=True,
    )
    fig.update_yaxes(
        range=[-82, 128],
        tickvals=[-80, -40, 0, 40, 80, 120],
        ticktext=["−₹80", "−₹40", "₹0", "₹40", "₹80", "₹120"],
        gridcolor="#e9e2d6",
        zeroline=False,
        tickfont=dict(size=11, color="#6c7580"),
        fixedrange=True,
    )
    return fig


def build_novelty_figure(weekly: list[dict[str, Any]]) -> go.Figure:
    wk = []
    for w in range(9, 17):
        c = next(x for x in weekly if x["week"] == w and x["experiment_group"] == "control")
        t = next(x for x in weekly if x["week"] == w and x["experiment_group"] == "free_delivery")
        wk.append(
            {
                "label": f"W{w}",
                "week": w,
                "control": float(c["orders_per_assigned_user"]),
                "free": float(t["orders_per_assigned_user"]),
                "diff": float(t["orders_per_assigned_user"]) - float(c["orders_per_assigned_user"]),
            }
        )
    labels = [d["label"] for d in wk]
    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.17,
        row_heights=[0.74, 0.26],
    )
    fig.add_trace(
        go.Scatter(
            x=labels,
            y=[d["control"] for d in wk],
            mode="lines+markers",
            name="Control",
            line=dict(color="#456078", width=2.4),
            marker=dict(color="#fffdf9", size=8, line=dict(color="#456078", width=2)),
            hovertemplate="%{x} · Control %{y:.4f} orders/user<extra></extra>",
        ),
        row=1,
        col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=labels,
            y=[d["free"] for d in wk],
            mode="lines+markers",
            name="Free delivery",
            line=dict(color="#e79a1a", width=2.7),
            marker=dict(color="#fffdf9", size=8, line=dict(color="#e79a1a", width=2)),
            hovertemplate="%{x} · Free delivery %{y:.4f} orders/user<extra></extra>",
        ),
        row=1,
        col=1,
    )
    fig.add_trace(
        go.Bar(
            x=labels,
            y=[d["diff"] for d in wk],
            name="Gap (free − control)",
            marker=dict(
                color=["#e79a1a" if d["diff"] >= 0 else "#c9554a" for d in wk],
                opacity=0.88,
                cornerradius=3,
            ),
            hovertemplate="%{x} · Gap %{y:+.4f} orders/user<extra></extra>",
            width=0.45,
        ),
        row=2,
        col=1,
    )
    last = wk[-1]
    fig.add_annotation(
        x=last["label"], y=last["control"], text=f"  {last['control']:.3f}",
        showarrow=False, xanchor="left", font=dict(size=11, color="#456078"), row=1, col=1,
    )
    fig.add_annotation(
        x=last["label"], y=last["free"] + 0.008, text=f"  {last['free']:.3f}",
        showarrow=False, xanchor="left", font=dict(size=11, color="#9a6414"), row=1, col=1,
    )
    fig.add_annotation(
        x=0, y=1.16, xref="x domain", yref="y domain", text="ORDERS / ASSIGNED USER",
        showarrow=False, xanchor="left", font=dict(size=9.5, color="#9299a1"), row=1, col=1,
    )
    fig.add_annotation(
        x=0, y=1.32, xref="x domain", yref="y2 domain", text="GAP (FREE − CONTROL)",
        showarrow=False, xanchor="left", font=dict(size=9.5, color="#9299a1"), row=2, col=1,
    )
    fig.update_layout(
        height=320,
        margin=dict(l=46, r=52, t=28, b=30),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
        font=dict(family="Segoe UI, system-ui, sans-serif", color="#6c7580", size=11),
    )
    fig.update_yaxes(
        range=[0, 0.125], tickvals=[0, 0.04, 0.08, 0.12], tickformat=".2f",
        gridcolor="#e9e2d6", zeroline=False, fixedrange=True, row=1, col=1,
    )
    fig.update_yaxes(
        range=[-0.02, 0.036], tickvals=[-0.02, 0, 0.02], tickformat="+.2f",
        gridcolor="#e9e2d6", zeroline=True, zerolinecolor="#9e9586", zerolinewidth=1,
        fixedrange=True, row=2, col=1,
    )
    fig.update_xaxes(showgrid=False, fixedrange=True)
    return fig


# --------------------------------------------------------------- order dialog
@st.dialog("Order drill-down", width="medium")
def show_order_drawer(row: pd.Series) -> None:
    cm = float(row["contribution_margin"])
    band = str(row["hour_band"])
    group = str(row["experiment_group"])
    on_time = bool(int(row["on_time"]))
    gmv = float(row["gmv"])
    discount = float(row["discount"])
    refund_gmv = float(row["refund_gmv"])
    delivery_fee = float(row["delivery_fee"])
    net_revenue = float(row["net_revenue"])
    rider_cost = float(row["rider_cost"])
    packaging_cost = float(row["packaging_cost"])
    fixed_cost = float(row["fixed_cost"])
    gross_margin = 0.22 * (gmv - discount + refund_gmv)

    bridge = [
        ("GMV", gmv, ""),
        ("Less discount", -discount, "negative"),
        ("Less refunded GMV", refund_gmv, "negative"),
        ("Gross margin on goods", gross_margin, "positive"),
        ("Plus delivery fee", delivery_fee, "positive"),
        ("Net revenue", net_revenue, "subtotal"),
        ("Less rider cost", -rider_cost, "negative"),
        ("Less packaging", -packaging_cost, "negative"),
        ("Less night-store fixed cost", -fixed_cost, "negative"),
        ("Contribution margin", cm, "total"),
    ]
    bridge_html = "".join(
        f'<div class="bridge-row drawer-row {cls}">'
        f'<div class="bridge-label">{esc(lbl)}</div>'
        f'<div class="bridge-value">{fmt_inr(val, 2)}</div></div>'
        for lbl, val, cls in bridge
    )
    cm_color = "#c9554a" if cm < 0 else "#167c69"
    render_html(
        f"""
        <div>
          <p class="eyebrow" style="margin-bottom:4px">Order drill-down</p>
          <h2 style="font-family:Georgia,serif;color:#102a43;font-size:30px;margin:0 0 8px;letter-spacing:-.02em">{esc(row['order_id'])}</h2>
          <div class="tag-row">
            <span class="pill pill-{esc(band)}">{'Night · 00:00–04:00' if band == 'night' else 'Day'}</span>
            <span class="pill" style="background:#f0ece5;color:#5c5344">{esc(row['city'])}</span>
            <span class="pill" style="background:#e8eef3;color:#456078">Week {int(row['week'])}</span>
            <span class="pill {group_pill_class(group)}">{esc(group_label(group))}</span>
            <span class="pill {'pill-on' if on_time else 'pill-late'}">{'On time' if on_time else 'Late'}</span>
          </div>
          <div class="drawer-kpis">
            <div class="drawer-kpi"><span>GMV</span><strong>{fmt_inr(gmv, 2)}</strong></div>
            <div class="drawer-kpi"><span>Net revenue</span><strong>{fmt_inr(net_revenue, 2)}</strong></div>
            <div class="drawer-kpi"><span>Contribution margin</span><strong style="color:{cm_color}">{fmt_inr(cm, 2)}</strong></div>
          </div>
          <div class="drawer-sec-title">Order P&amp;L bridge</div>
          <div class="bridge">{bridge_html}</div>
          <div class="drawer-sec-title">Fulfilment &amp; identity</div>
          <div class="drawer-meta">
            <div><span>Created (IST)</span><b>{esc(str(row['ts_ist']).replace('T', ' '))}</b></div>
            <div><span>Order week</span><b>{esc(week_label(int(row['week'])))}</b></div>
            <div><span>Customer</span><b>{esc(row['customer_id'])}</b></div>
            <div><span>Store</span><b>{esc(row['store_id'])}</b></div>
            <div><span>Rider</span><b>{esc(row['rider_id'])}</b></div>
            <div><span>Delivered / promised</span><b>{int(row['delivered_minutes'])} / {int(row['promised_minutes'])} min</b></div>
            <div><span>Delivery fee charged</span><b>{fmt_inr(delivery_fee, 2)}</b></div>
            <div><span>Promo / discount</span><b>{fmt_inr(discount, 2)}</b></div>
          </div>
        </div>
        """
    )


# --------------------------------------------------------------- overview tab
def render_overview(df: pd.DataFrame, analysis: dict[str, Any]) -> None:
    city_opts = ["all"] + CITIES
    band_opts = list(BAND_OPTIONS.keys())
    week_opts = ["all"] + [str(w) for w in range(1, 17)]
    group_opts = list(GROUP_OPTIONS.keys())

    # Filter bar
    with st.container(key="filter_bar"):
        fc1, fc2, fc3, fc4, fc5 = st.columns([1.0, 1.15, 1.25, 1.2, 0.5], gap="small")
        with fc1:
            st.selectbox(
                "City",
                options=city_opts,
                format_func=lambda x: "All cities" if x == "all" else x,
                key="f_city",
            )
        with fc2:
            st.selectbox(
                "Hour band (IST)",
                options=band_opts,
                format_func=lambda x: BAND_OPTIONS[x],
                key="f_band",
            )
        with fc3:
            st.selectbox(
                "Week",
                options=week_opts,
                format_func=lambda x: "All 16 weeks" if x == "all" else week_label(int(x)),
                key="f_week",
            )
        with fc4:
            st.selectbox(
                "Experiment group",
                options=group_opts,
                format_func=lambda x: GROUP_OPTIONS[x],
                key="f_group",
            )
        with fc5:
            st.button("Reset", key="reset_filters", on_click=reset_filters, width="stretch")

    filtered = apply_filters(df)
    agg = aggregate_slice(filtered)
    buyer_bit = f" · {fmt_int(agg['buyers'])} customers" if agg["buyers"] else ""
    render_html(
        f"""
        <div class="filter-summary">
          <span class="slice-label">{esc(slice_label())}</span>
          <span class="dot">·</span>
          <span>{fmt_int(agg['orders'])} delivered orders{buyer_bit}</span>
          <span class="drill-hint">Drill down: click a week bar or a city bar, or open any order row.</span>
        </div>
        """
    )

    # 6 KPI cards
    cm_cls = "negative" if (is_finite(agg["cm_per_order"]) and agg["cm_per_order"] < 0) else "positive"
    orders_foot = (
        f"{fmt_pct(100 * agg['night_orders'] / agg['orders'], 1)} night · {fmt_int(agg['night_orders'])} night orders"
        if agg["orders"]
        else "No orders in this slice"
    )
    gmv_foot = (
        f"Net of refunds {fmt_compact_inr(agg['net_gmv'])} · refund rate {fmt_pct(agg['refund_rate'], 2)}"
        if agg["orders"]
        else "—"
    )
    aov_foot = f"Per order · net AOV {fmt_inr(agg['net_gmv_per_order'], 2)}" if agg["orders"] else "—"
    cm_foot = (
        f"Total {fmt_compact_inr(agg['cm'])} · after refunds, rider, packaging &amp; store fixed cost"
        if agg["orders"]
        else "—"
    )
    repeat_foot = (
        f"{fmt_int(agg['repeat_buyers'])} of {fmt_int(agg['buyers'])} customers placed ≥2 orders"
        if agg["buyers"]
        else "—"
    )
    ontime_foot = (
        f"{fmt_int(agg['on_time'])} orders delivered within promise" if agg["orders"] else "—"
    )
    render_html(
        f"""
        <div class="kpi-grid">
          <article class="kpi">
            <p class="kpi-label">Delivered orders</p>
            <p class="kpi-value">{fmt_int(agg['orders'])}</p>
            <p class="kpi-foot">{orders_foot}</p>
          </article>
          <article class="kpi">
            <p class="kpi-label">GMV <small>before refunds</small></p>
            <p class="kpi-value" title="{esc(fmt_inr(agg['gmv'], 2))}">{fmt_compact_inr(agg['gmv'])}</p>
            <p class="kpi-foot">{gmv_foot}</p>
          </article>
          <article class="kpi">
            <p class="kpi-label">AOV <small>GMV / order</small></p>
            <p class="kpi-value">{fmt_inr(agg['aov'], 2)}</p>
            <p class="kpi-foot">{aov_foot}</p>
          </article>
          <article class="kpi kpi-margin">
            <p class="kpi-label">Contribution margin <small>/ order</small></p>
            <p class="kpi-value {cm_cls}">{fmt_inr(agg['cm_per_order'], 2)}</p>
            <p class="kpi-foot">{cm_foot}</p>
          </article>
          <article class="kpi">
            <p class="kpi-label">Repeat rate <small>≥ 2 orders</small></p>
            <p class="kpi-value">{fmt_pct(agg['repeat_rate'], 1)}</p>
            <p class="kpi-foot">{repeat_foot}</p>
          </article>
          <article class="kpi">
            <p class="kpi-label">On-time</p>
            <p class="kpi-value">{fmt_pct(agg['on_time_pct'], 1)}</p>
            <p class="kpi-foot">{ontime_foot}</p>
          </article>
        </div>
        """
    )

    # Row 1: Weekly & City charts with click-to-filter
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        with st.container(key="card_weekly"):
            render_html(
                """
                <div class="card-head">
                  <div><p class="card-kicker">Demand vs unit economics</p><h3 class="card-title">Weekly pace &amp; margin per order</h3></div>
                  <div class="legend"><span><i class="swatch swatch-orders"></i>Orders</span><span><i class="swatch swatch-margin"></i>CM / order</span></div>
                </div>
                """
            )
            df_no_week = apply_filters(df, ignore="week")
            if len(df_no_week):
                fig_w = build_weekly_figure(df_no_week, st.session_state["f_week"])
                ev_w = st.plotly_chart(
                    fig_w,
                    width="stretch",
                    config={"displayModeBar": False},
                    on_select="rerun",
                    selection_mode="points",
                    key="weekly_plotly",
                )
                pts = ev_w.selection.points if ev_w and hasattr(ev_w, "selection") else []
                sig = tuple((p.get("curve_number"), p.get("point_index")) for p in pts) if pts else None
                if sig and sig != st.session_state["last_week_event"]:
                    p0 = pts[0]
                    w_clicked = p0.get("customdata")
                    if w_clicked is None and isinstance(p0.get("point_index"), int):
                        w_clicked = p0["point_index"] + 1
                    st.session_state["last_week_event"] = sig
                    if w_clicked is not None:
                        w_str = str(int(w_clicked))
                        st.session_state["f_week"] = "all" if st.session_state["f_week"] == w_str else w_str
                        st.session_state["page"] = 1
                        st.rerun()
                elif not sig and st.session_state["last_week_event"] is not None:
                    st.session_state["last_week_event"] = None
            else:
                render_html('<div style="min-height:260px;display:grid;place-items:center;color:#6c7580;font-size:13px">No delivered orders in this slice.</div>')
            render_html(
                '<p class="card-note">Bars: delivered orders. Line: fully-loaded contribution margin per order. Click a week to filter the whole page.</p>'
            )

    with c2:
        with st.container(key="card_city"):
            render_html(
                """
                <div class="card-head">
                  <div><p class="card-kicker">Where the money goes</p><h3 class="card-title">Contribution margin by city &amp; band</h3></div>
                  <div class="legend"><span><i class="swatch swatch-day"></i>Day</span><span><i class="swatch swatch-night"></i>Night</span></div>
                </div>
                """
            )
            df_no_city = apply_filters(df, ignore="city")
            if len(df_no_city):
                fig_c = build_city_figure(df_no_city, st.session_state["f_city"], st.session_state["f_band"])
                ev_c = st.plotly_chart(
                    fig_c,
                    width="stretch",
                    config={"displayModeBar": False},
                    on_select="rerun",
                    selection_mode="points",
                    key="city_plotly",
                )
                pts = ev_c.selection.points if ev_c and hasattr(ev_c, "selection") else []
                sig = tuple((p.get("curve_number"), p.get("point_index")) for p in pts) if pts else None
                if sig and sig != st.session_state["last_city_event"]:
                    p0 = pts[0]
                    c_clicked = p0.get("customdata") or p0.get("x")
                    st.session_state["last_city_event"] = sig
                    if c_clicked in CITIES:
                        st.session_state["f_city"] = "all" if st.session_state["f_city"] == c_clicked else c_clicked
                        st.session_state["page"] = 1
                        st.rerun()
                elif not sig and st.session_state["last_city_event"] is not None:
                    st.session_state["last_city_event"] = None
            else:
                render_html('<div style="min-height:260px;display:grid;place-items:center;color:#6c7580;font-size:13px">No delivered orders in this slice.</div>')
            render_html(
                '<p class="card-note">₹ per order after refunds, rider, packaging and allocated night-store fixed cost. Click a city to drill down.</p>'
            )

    # Row 2: Bridge & Experiment Snapshot
    l1, l2 = st.columns([1.06, 0.94], gap="medium")
    with l1:
        if agg["orders"]:
            gross_margin = 0.22 * (agg["gmv"] - agg["discount"] + agg["refund_gmv"])
            items = [
                ("GMV", "", agg["gmv"], ""),
                ("Less discounts", "promo discounts on delivered orders", -agg["discount"], "negative"),
                ("Less refunded GMV", "negative refund rows linked to the original order", agg["refund_gmv"], "negative"),
                ("Gross margin on goods", "22% of (GMV − discounts + refunds)", gross_margin, "positive"),
                ("Plus delivery fees", "fees retained after supplier-funded discounts", agg["delivery_fee"], "positive"),
                ("Net revenue", "the revenue base for contribution", agg["net_revenue"], "subtotal"),
                ("Less rider cost", "hour-of-order rate card", -agg["rider"], "negative"),
                ("Less packaging", "₹7 per delivered order", -agg["packaging"], "negative"),
                ("Less night-store fixed cost", "₹2,300 per enabled store-night", -agg["fixed"], "negative"),
                ("Contribution margin", "per delivered order", agg["cm"], "total"),
            ]
            max_abs = max((abs(x[2]) for x in items), default=1.0) or 1.0
            rows_html = "".join(
                f'<div class="bridge-row {cls}">'
                f'<div class="bridge-label">{esc(label)}{f"<small>{esc(sub)}</small>" if sub else ""}</div>'
                f'<div class="bridge-value">{fmt_inr(val / agg["orders"] if cls == "total" else val, 2 if cls == "total" else 0)}</div>'
                f'<div class="bridge-track"><div class="bridge-fill" style="width:{min(100.0, abs(val) / max_abs * 100.0):.2f}%"></div></div>'
                f"</div>"
                for label, sub, val, cls in items
            )
            bridge_body = f'<div class="bridge">{rows_html}</div>'
        else:
            bridge_body = '<div style="min-height:220px;display:grid;place-items:center;color:#6c7580;font-size:13px">No delivered orders in this slice.</div>'
        render_html(
            f"""
            <article class="card">
              <div class="card-head">
                <div><p class="card-kicker">Selected slice</p><h3 class="card-title">Per-order contribution bridge</h3></div>
              </div>
              {bridge_body}
            </article>
            """
        )

    with l2:
        effects = analysis["experiment"]["effects"]
        eff_map = {e["metric"]: e for e in effects}
        tiles = [
            ("Night orders / assigned user", eff_map["orders_per_assigned_user"], "orders", "+0.0966 · +14.9%", "up", "[0.0675, +0.1250]"),
            ("Night conversion", eff_map["conversion"], "pct", "+0.35 pp · n.s.", "neutral", "[−0.41, +1.11] pp"),
            ("AOV · GMV / night order", eff_map["aov_gmv"], "inr", "+₹0.99 · n.s.", "neutral", "[−₹4.10, +₹6.26]"),
            ("Variable CM / assigned user", eff_map["variable_cm_per_assigned_user"], "inr", "−₹12.73 · −33.1%", "down", "[−₹14.39, −₹11.17]"),
        ]

        def _fmt_arm(e: dict[str, Any], kind: str, key: str) -> str:
            v = float(e[key])
            if kind == "pct":
                return fmt_pct(v, 2)
            if kind == "orders":
                return f"{v:.3f}"
            return fmt_inr(v, 2)

        tiles_html = "".join(
            f'<div class="exp-tile">'
            f'<p class="label">{esc(lbl)}</p>'
            f'<div class="vals"><span>{_fmt_arm(e, kind, "control")}</span><span>→</span><strong>{_fmt_arm(e, kind, "free_delivery")}</strong></div>'
            f'<div class="delta {cls}">{esc(delta)}</div>'
            f'<div class="ci">95% CI {esc(ci)} · p {fmt_p(e["p_value"])}</div>'
            f"</div>"
            for lbl, e, kind, delta, cls, ci in tiles
        )
        with st.container(key="card_exp_snap"):
            hc1, hc2 = st.columns([3.2, 1.1])
            with hc1:
                render_html(
                    '<div><p class="card-kicker">Free-delivery experiment · since launch</p>'
                    '<h3 class="card-title">More orders, less contribution</h3></div>'
                )
            with hc2:
                st.button(
                    "Full readout →",
                    key="exp_snap_cta",
                    on_click=switch_tab,
                    args=("experiment",),
                )
            render_html(f'<div class="exp-snapshot">{tiles_html}</div>')

    # Order Explorer Card
    with st.container(key="card_orders"):
        render_html(
            f"""
            <div style="display:flex;justify-content:space-between;align-items:flex-end;gap:12px;flex-wrap:wrap;margin-bottom:6px">
              <div>
                <p class="card-kicker">Drill-down</p>
                <h3 class="card-title">Order explorer <span class="count-badge">{fmt_int(len(filtered))} orders</span></h3>
              </div>
            </div>
            """
        )

        # Search + Sort + Export bar
        with st.container(key="order_tools"):
            tc1, tc2, tc3, tc4 = st.columns([2.2, 1.15, 0.75, 1.05], gap="small")
            with tc1:
                search_val = st.text_input(
                    "Search",
                    placeholder="Search order, customer, store or rider ID",
                    key="search",
                )
            with tc2:
                sort_key = st.selectbox(
                    "Sort by",
                    options=list(SORT_OPTIONS.keys()),
                    format_func=lambda k: SORT_OPTIONS[k],
                    key="sort_key",
                )
            with tc3:
                dir_label = "Asc ↑" if st.session_state["sort_dir"] == "asc" else "Desc ↓"
                if st.button(dir_label, key="sort_dir_btn", width="stretch"):
                    st.session_state["sort_dir"] = "asc" if st.session_state["sort_dir"] == "desc" else "desc"
                    st.session_state["page"] = 1
                    st.rerun()
            with tc4:
                st.markdown('<div style="height:22px"></div>', unsafe_allow_html=True)

        # Apply search
        table_df = filtered
        q = (search_val or "").strip().lower()
        if q:
            m = (
                table_df["order_id"].str.lower().str.contains(q, regex=False, na=False)
                | table_df["customer_id"].str.lower().str.contains(q, regex=False, na=False)
                | table_df["store_id"].str.lower().str.contains(q, regex=False, na=False)
                | table_df["rider_id"].str.lower().str.contains(q, regex=False, na=False)
            )
            table_df = table_df.loc[m]

        total = len(table_df)
        pages = max(1, math.ceil(total / PAGE_SIZE))
        st.session_state["page"] = min(max(1, int(st.session_state["page"])), pages)
        page = st.session_state["page"]
        start = (page - 1) * PAGE_SIZE
        end = min(start + PAGE_SIZE, total)

        # Lazy CSV export button positioned neatly in toolbar row
        csv_filename = (
            f"zippto_orders_{st.session_state['f_city']}_{st.session_state['f_band']}_"
            f"{'all-weeks' if st.session_state['f_week'] == 'all' else 'week' + st.session_state['f_week']}_"
            f"{st.session_state['f_group']}.csv"
        )
        export_cols = [
            "order_id", "customer_id", "store_id", "rider_id", "city", "week", "week_start",
            "hour", "hour_band", "experiment_group", "gmv", "discount", "delivery_fee",
            "refund_gmv", "net_gmv", "net_revenue", "rider_cost", "packaging_cost", "fixed_cost",
            "variable_cm", "contribution_margin", "promised_minutes", "delivered_minutes",
            "on_time", "ts_ist", "since_launch",
        ]

        def _build_csv() -> bytes:
            return table_df[export_cols].to_csv(index=False).encode("utf-8-sig")

        with tc4:
            st.download_button(
                "Export filtered CSV",
                data=_build_csv,
                file_name=csv_filename,
                mime="text/csv",
                key="export_csv",
                disabled=(total == 0),
                width="stretch",
            )

        # Sort and slice current page only
        asc = st.session_state["sort_dir"] == "asc"
        if sort_key == "ts_ist":
            sort_cols = ["ts_ist", "order_id"]
            asc_flags = [asc, True]
        elif sort_key == "order_id":
            sort_cols = ["order_id"]
            asc_flags = [asc]
        else:
            sort_cols = [sort_key, "order_id"]
            asc_flags = [asc, True]

        page_df = table_df.sort_values(by=sort_cols, ascending=asc_flags, kind="mergesort").iloc[start:end]

        if total == 0:
            rows_html = '<tr><td colspan="9" class="empty-row">No delivered orders match these filters and search.</td></tr>'
        else:
            chunks = []
            for r in page_df.itertuples(index=False):
                band = str(r.hour_band)
                grp = str(r.experiment_group)
                cm_val = float(r.contribution_margin)
                on_t = int(r.on_time) == 1
                chunks.append(
                    f"<tr>"
                    f'<td><span class="order-id-strong">{esc(r.order_id)}</span>'
                    f'<span class="order-cust">{esc(r.customer_id)}</span></td>'
                    f"<td>{esc(r.ts_short)}</td>"
                    f"<td>{esc(r.city)}</td>"
                    f"<td>W{int(r.week)}</td>"
                    f'<td><span class="pill pill-{esc(band)}">{"Night" if band == "night" else "Day"}</span></td>'
                    f'<td><span class="pill {group_pill_class(grp)}">{esc(group_label(grp))}</span></td>'
                    f'<td class="num">{fmt_inr(r.gmv, 0)}</td>'
                    f'<td class="num {"negative" if cm_val < 0 else "positive"}">{fmt_inr(cm_val, 0)}</td>'
                    f'<td><span class="pill {"pill-on" if on_t else "pill-late"}">{"On time" if on_t else "Late"}</span></td>'
                    f"</tr>"
                )
            rows_html = "".join(chunks)

        render_html(
            f"""
            <div class="table-wrap">
              <table class="orders-table">
                <thead>
                  <tr>
                    <th>Order</th>
                    <th>Timestamp (IST){' ↑' if (sort_key == 'ts_ist' and asc) else (' ↓' if sort_key == 'ts_ist' else '')}</th>
                    <th>City</th>
                    <th>Week</th>
                    <th>Band</th>
                    <th>Group</th>
                    <th class="num">GMV</th>
                    <th class="num">CM</th>
                    <th>On-time</th>
                  </tr>
                </thead>
                <tbody>{rows_html}</tbody>
              </table>
            </div>
            """
        )

        # Pagination + Order P&L drill-down drawer
        pc1, pc2, pc3, pc4, pc5 = st.columns([2.2, 1.5, 0.75, 0.75, 0.75], gap="small")
        with pc1:
            info_txt = (
                f"Showing {fmt_int(start + 1)}–{fmt_int(end)} of {fmt_int(total)} matching orders"
                if total
                else "No matching orders"
            )
            render_html(f'<div class="page-info">{esc(info_txt)}</div>')
        with pc2:
            order_choices = page_df["order_id"].tolist() if total else []
            selected_oid = st.selectbox(
                "Inspect order P&L",
                options=order_choices if order_choices else ["—"],
                label_visibility="collapsed",
                disabled=(total == 0),
                key="inspect_oid",
            )
        with pc3:
            if st.button("View P&L →", key="open_order_btn", disabled=(total == 0), width="stretch"):
                row_match = page_df.loc[page_df["order_id"] == selected_oid]
                if len(row_match):
                    show_order_drawer(row_match.iloc[0])
        with pc4:
            if st.button("← Previous", key="prev_page", disabled=(page <= 1), width="stretch"):
                st.session_state["page"] = max(1, page - 1)
                st.rerun()
        with pc5:
            if st.button("Next →", key="next_page", disabled=(page >= pages), width="stretch"):
                st.session_state["page"] = min(pages, page + 1)
                st.rerun()


# ------------------------------------------------------------- experiment tab
def render_experiment(analysis: dict[str, Any]) -> None:
    exp = analysis["experiment"]
    effects = exp["effects"]
    eff = {e["metric"]: e for e in effects}
    freq = eff["orders_per_assigned_user"]
    profit = eff["variable_cm_per_assigned_user"]
    novelty = {n["outcome"]: n for n in exp["novelty"]}
    nf = novelty["weekly_night_orders_per_assigned_user"]
    nb = novelty["weekly_night_buyer_rate"]
    naov = novelty["night_aov_gmv"]
    nprofit = novelty["weekly_night_variable_cm_per_assigned_user_inr"]
    decay = exp["novelty_decay"]
    placebo = {p["metric"]: p for p in exp["placebo"]}
    day_freq = placebo["orders_per_assigned_user"]
    day_conv = placebo["conversion"]
    day_aov = placebo["aov_gmv"]
    balance = exp["balance"]
    bal_map = {b["covariate"]: b for b in balance}
    pre_orders = bal_map["pre_orders"]
    pre_gmv = bal_map["pre_gmv"]
    tenure = bal_map["tenure_days"]
    city_chi = next(b for b in balance if str(b.get("covariate", "")).startswith("city share:"))
    adj_map = {a["outcome"]: a for a in exp["adjusted"]}
    adj_freq = adj_map["night_orders_per_assigned_user"]
    adj_conv = adj_map["night_any_order_conversion"]
    adj_profit = adj_map["night_variable_cm_per_assigned_user"]
    weeks = exp["weekly"]
    w9c = next(w for w in weeks if w["week"] == 9 and w["experiment_group"] == "control")
    w9t = next(w for w in weeks if w["week"] == 9 and w["experiment_group"] == "free_delivery")
    w16c = next(w for w in weeks if w["week"] == 16 and w["experiment_group"] == "control")
    w16t = next(w for w in weeks if w["week"] == 16 and w["experiment_group"] == "free_delivery")

    e_orders = decay["orders_per_assigned_user"]
    e_conv = decay["conversion_pp"]
    e_aov = decay["aov_gmv_inr"]
    e_profit = decay["variable_cm_per_assigned_user_inr"]

    render_html(
        f"""
        <div class="section-intro">
          <p class="eyebrow">M4 · Experiment readout</p>
          <h2>Free delivery buys frequency. It does not buy profitable growth.</h2>
          <p>Customer-level ITT readout of the night free-delivery offer, 28 Sep–22 Nov 2026 (weeks 9–16), 42,000 assigned customers. Customer-bootstrap confidence intervals; seed 20261223.</p>
        </div>

        <div class="verdict-banner">
          <div class="verdict-main">
            <p class="eyebrow">The decision in one line</p>
            <h3>Frequency is real. Profit is not.</h3>
            <p>The free-delivery arm placed more night orders, but each was heavily loss-making. The volume response was concentrated in the first two weeks and disappeared by week 16. Do not roll it out.</p>
          </div>
          <div class="verdict-stat">
            <span>Orders / assigned user</span>
            <strong class="good">+{freq['difference']:.3f}</strong>
            <small>{freq['relative_lift_pct']:.1f}% lift · 95% CI [{freq['ci_low']:.3f}, {freq['ci_high']:.3f}] · p {fmt_p(freq['p_value'])}</small>
          </div>
          <div class="verdict-stat">
            <span>Variable CM / assigned user</span>
            <strong class="bad">{fmt_inr(profit['difference'], 2)}</strong>
            <small>95% CI [{fmt_signed_inr(profit['ci_low'])}, {fmt_signed_inr(profit['ci_high'])}] · p {fmt_p(profit['p_value'])} · {fmt_number(profit['relative_lift_pct'], 1)}%</small>
          </div>
          <div class="verdict-stat">
            <span>Frequency gap at week 16</span>
            <strong>{fmt_gap(w16t['orders_per_assigned_user'] - w16c['orders_per_assigned_user'])}</strong>
            <small>vs {fmt_gap(w9t['orders_per_assigned_user'] - w9c['orders_per_assigned_user'])} in week 9 · peak-to-end novelty fade</small>
          </div>
        </div>
        """
    )

    primary = [
        "conversion", "orders_per_assigned_user", "aov_gmv", "net_aov",
        "variable_cm_per_order", "variable_cm_per_assigned_user",
        "contribution_margin_per_order",
    ]
    highlighted = {"orders_per_assigned_user", "variable_cm_per_assigned_user", "conversion"}

    def _fmt_ev(e: dict[str, Any], val: float) -> str:
        if e["unit"] == "%":
            return fmt_pct(val, 2)
        if e["unit"] == "orders":
            return f"{val:.4f}"
        return fmt_inr(val, 2)

    def _fmt_ediff(e: dict[str, Any]) -> str:
        if e["unit"] == "%":
            return fmt_number(e["difference"], 2, True) + " pp"
        if e["unit"] == "orders":
            return fmt_number(e["difference"], 4, True)
        return fmt_signed_inr(e["difference"], 2)

    def _fmt_ci(e: dict[str, Any], which: str) -> str:
        v = e["ci_low"] if which == "low" else e["ci_high"]
        if e["unit"] == "%":
            return fmt_number(v, 2, True)
        if e["unit"] == "orders":
            return fmt_number(v, 4, True)
        return fmt_signed_inr(v, 2)

    eff_rows = []
    for m in primary:
        e = eff[m]
        sig_cls, sig_txt = (
            ("ns", "Not significant")
            if not (e["p_value"] < 0.05)
            else ("sig", "Significant increase" if e["difference"] >= 0 else "Significant decline")
        )
        lift_sub = ""
        if e["unit"] != "%" and e.get("relative_lift_pct") and is_finite(e["relative_lift_pct"]):
            lift_sub = f'<br><span style="font-size:10px;font-weight:600">{fmt_number(e["relative_lift_pct"], 1, True)}%</span>'
        eff_rows.append(
            f'<tr class="{"highlight" if m in highlighted else ""}">'
            f'<td><span class="metric-name">{esc(METRIC_LABELS[m])}</span><br>'
            f'<span style="font-size:10px;color:#8b8f94">{esc(e["definition"])}</span></td>'
            f'<td class="num">{_fmt_ev(e, e["control"])}</td>'
            f'<td class="num">{_fmt_ev(e, e["free_delivery"])}</td>'
            f'<td class="num effect {"neg" if e["difference"] < 0 else "pos"}">{_fmt_ediff(e)}{lift_sub}</td>'
            f'<td class="num">[{_fmt_ci(e, "low")}, {_fmt_ci(e, "high")}]</td>'
            f'<td class="num">{fmt_p(e["p_value"])}</td>'
            f'<td class="{sig_cls}">{sig_txt}</td>'
            f"</tr>"
        )
    render_html(
        f"""
        <article class="card table-card">
          <div class="card-head"><div><p class="card-kicker">Primary readout · ITT · since launch</p><h3 class="card-title">What changed?</h3></div></div>
          <div class="table-scroll">
            <table class="readout-table">
              <thead><tr><th>Outcome</th><th class="num">Control</th><th class="num">Free delivery</th><th class="num">Effect (free − control)</th><th class="num">95% CI</th><th class="num">p-value</th><th>Read</th></tr></thead>
              <tbody>{"".join(eff_rows)}</tbody>
            </table>
          </div>
          <p class="readout-note">Control n = 20,902; free delivery n = 21,098. CIs and two-sided p-values from 5,000 stratified customer-bootstrap resamples (seed 20261223). Conversion and frequency are per assigned user; AOV and margin per order use delivered night orders. “Fully loaded” subtracts the allocated ₹2,300 store-night cost. Variable CM excludes that fixed cost because it is unchanged by the offer.</p>
        </article>
        """
    )

    nc1, nc2 = st.columns([1.25, 0.75], gap="medium")
    with nc1:
        with st.container(key="card_novelty"):
            render_html(
                """
                <div class="card-head">
                  <div><p class="card-kicker">M4 · Novelty check</p><h3 class="card-title">The lift fades week by week</h3></div>
                  <div class="legend"><span><i class="swatch swatch-control"></i>Control</span><span><i class="swatch swatch-orders"></i>Free delivery</span></div>
                </div>
                """
            )
            st.plotly_chart(
                build_novelty_figure(weeks),
                width="stretch",
                config={"displayModeBar": False},
                key="novelty_plotly",
            )
            render_html(
                f'<p class="card-note">Top: night orders per assigned user (all 20,902 / 21,098 assigned users remain in the denominator each week). Bottom: free − control gap. The negative treated × week interaction is significant for frequency (−0.00337 orders/user/week, p {fmt_p(nf["p_value"])}) and weekly buyer rate (−{abs(nb["weekly_change_in_effect"]):.2f} pp/week, p {fmt_p(nb["p_value"])}), but not for AOV (p {fmt_p(naov["p_value"])}).</p>'
            )
    with nc2:
        w16_conv_gap = w16t["conversion_pct"] - w16c["conversion_pct"]
        render_html(
            f"""
            <article class="card">
              <div class="card-head"><div><p class="card-kicker">Early vs later</p><h3 class="card-title">How much was novelty?</h3></div></div>
              <div class="decay-list">
                <div class="decay-item"><p class="d-label">Night orders per assigned user</p><div class="decay-flow"><strong>+{e_orders['week_9_10_mean']:.4f}</strong><span>W9–10 →</span><b>+{e_orders['week_11_16_mean']:.4f}</b><span>W11–16</span></div><p>{abs(e_orders['fade_pct_of_early']):.0f}% of the early gap faded. By W16 the gap is {fmt_gap(w16t['orders_per_assigned_user'] - w16c['orders_per_assigned_user'])} orders/user.</p></div>
                <div class="decay-item"><p class="d-label">Weekly night buyer rate</p><div class="decay-flow"><strong>+{e_conv['week_9_10_mean']:.2f} pp</strong><span>→</span><b>+{e_conv['week_11_16_mean']:.2f} pp</b></div><p>{abs(e_conv['fade_pct_of_early']):.0f}% fade. W9 gap +{w9t['conversion_pct'] - w9c['conversion_pct']:.2f} pp; W16 {'+' if w16_conv_gap >= 0 else '−'}{abs(w16_conv_gap):.2f} pp.</p></div>
                <div class="decay-item"><p class="d-label">AOV · GMV / order</p><div class="decay-flow"><strong>{fmt_signed_inr(e_aov['week_9_10_mean'], 2)}</strong><span>→</span><b>{fmt_signed_inr(e_aov['week_11_16_mean'], 2)}</b></div><p>No meaningful basket response and no trend (weekly interaction p {fmt_p(naov['p_value'])}).</p></div>
                <div class="decay-item"><p class="d-label">Variable CM per assigned user</p><div class="decay-flow"><strong>{fmt_signed_inr(e_profit['week_9_10_mean'])}</strong><span>→</span><b>{fmt_signed_inr(e_profit['week_11_16_mean'])}</b></div><p>The profit gap worsens as the frequency lift fades: weekly interaction {fmt_signed_inr(nprofit['weekly_change_in_effect'], 3)}/week, p {fmt_p(nprofit['p_value'])}.</p></div>
              </div>
            </article>
            """
        )

    render_html(
        f"""
        <div style="height:10px"></div>
        <article class="card">
          <div class="card-head"><div><p class="card-kicker">M4 · Randomisation &amp; validity</p><h3 class="card-title">Can we believe the comparison?</h3></div></div>
          <div class="check-grid">
            <div class="check-item"><h4><span class="check-ok">✓</span>Randomisation is credible</h4><p>42,000 customers were assigned on 28-Sep: 20,902 control and 21,098 free delivery (50/50 split test p {fmt_p(balance[0]['p_value'])}). City mix is balanced (2×4 χ² p {fmt_p(city_chi['p_value'])}).</p></div>
            <div class="check-item"><h4><span class="check-ok">✓</span>Pre-launch outcomes are balanced</h4><p>Pre-period delivered orders {pre_orders['free_delivery_mean']:.3f} vs {pre_orders['control_mean']:.3f} per user (SMD {pre_orders['smd']:.3f}, p {fmt_p(pre_orders['p_value'])}); pre-period GMV {fmt_inr(pre_gmv['free_delivery_mean'], 0)} vs {fmt_inr(pre_gmv['control_mean'], 0)} (SMD {pre_gmv['smd']:.3f}). There were no night orders before launch.</p></div>
            <div class="check-item"><h4><span class="check-warn">△</span>One small, immaterial imbalance</h4><p>Tenure differs by 3.0 days (SMD {tenure['smd']:.3f}; p {fmt_p(tenure['p_value'])} — significant only because n = 42,000). Adjusting for tenure, pre-period orders, pre-period GMV and city leaves the frequency effect at +{adj_freq['effect']:.4f} (95% CI [{adj_freq['ci_low']:.4f}, {adj_freq['ci_high']:.4f}]) and profit at {fmt_signed_inr(adj_profit['effect'])}/user; conversion remains insignificant (p {fmt_p(adj_conv['p_value'])}).</p></div>
            <div class="check-item"><h4><span class="check-ok">✓</span>The offer was delivered as intended</h4><p>All 15,754 treated night orders paid ₹0 delivery, versus ₹25 on all 13,589 control night orders. Day orders paid ₹15 in both arms. So the contrast isolates the night delivery-fee waiver, not a broader discount or a delivery-cost change.</p></div>
            <div class="check-item"><h4><span class="check-ok">✓</span>Day outcomes are an unchanged placebo</h4><p>Day orders per assigned user 3.454 vs 3.421 (difference +{day_freq['difference']:.3f}, 95% CI [{day_freq['ci_low']:.3f}, {day_freq['ci_high']:.3f}]); day conversion difference +{day_conv['difference']:.2f} pp (p {fmt_p(day_conv['p_value'])}); day AOV difference {fmt_signed_inr(day_aov['difference'])} (p {fmt_p(day_aov['p_value'])}). No evidence of night-to-day spillover.</p></div>
            <div class="check-item"><h4><span class="check-ok">✓</span>Denominators resist the common traps</h4><p>All 42,000 assigned users stay in the ITT denominator, including zero-order users. Refunds are linked to the original order, not the refund timestamp. AOV and per-order margin use delivered night orders only; no pre-launch night orders exist.</p></div>
          </div>
        </article>

        <div style="height:10px"></div>
        <article class="card table-card">
          <div class="card-head"><div><p class="card-kicker">Robustness</p><h3 class="card-title">Adjusted estimates tell the same story</h3></div></div>
          <div class="table-scroll">
            <table class="readout-table">
              <thead><tr><th>Outcome</th><th>Level</th><th class="num">Adjusted effect</th><th class="num">95% CI</th><th class="num">p-value</th><th>Controls / covariance</th></tr></thead>
              <tbody>
                <tr><td><span class="metric-name">Night orders / assigned user</span></td><td>user</td><td class="num effect pos">+{adj_freq['effect']:.4f}</td><td class="num">[{adj_freq['ci_low']:.4f}, {adj_freq['ci_high']:.4f}]</td><td class="num">{fmt_p(adj_freq['p_value'])}</td><td>{esc(adj_freq['controls'])}; {esc(adj_freq['covariance'])}</td></tr>
                <tr><td><span class="metric-name">Night conversion</span></td><td>user</td><td class="num">+{adj_conv['effect']:.4f}</td><td class="num">[{adj_conv['ci_low']:.4f}, {adj_conv['ci_high']:.4f}]</td><td class="num">{fmt_p(adj_conv['p_value'])}</td><td>{esc(adj_conv['controls'])}; {esc(adj_conv['covariance'])}</td></tr>
                <tr><td><span class="metric-name">Variable CM / assigned user</span></td><td>user</td><td class="num effect neg">{fmt_signed_inr(adj_profit['effect'])}</td><td class="num">[{fmt_signed_inr(adj_profit['ci_low'])}, {fmt_signed_inr(adj_profit['ci_high'])}]</td><td class="num">{fmt_p(adj_profit['p_value'])}</td><td>{esc(adj_profit['controls'])}; {esc(adj_profit['covariance'])}</td></tr>
              </tbody>
            </table>
          </div>
          <p class="readout-note">Adjusted regressions control for pre-period delivered orders, pre-period GMV, customer tenure (days since sign-up) and city dummies. The unadjusted ITT remains the pre-specified primary readout.</p>
        </article>
        """
    )


# ---------------------------------------------------------------- answers tab
def render_answers(analysis: dict[str, Any]) -> None:
    cards = "".join(
        f"""
        <details class="answer-card">
          <summary>
            <span class="answer-num">{int(a['q'])}</span>
            <span>
              <span class="answer-q">{esc(a['question'])}</span>
              <span class="answer-text">{esc(a['answer'])}</span>
            </span>
          </summary>
          <div class="answer-body">
            <p>DuckDB query · run from the repository root after <code>python src/pipeline.py</code>.</p>
            <pre><code>{esc(a['sql'])}</code></pre>
          </div>
        </details>
        """
        for a in analysis["answers"]
    )
    render_html(
        f"""
        <div class="section-intro">
          <p class="eyebrow">M3 · Answer table</p>
          <h2>The 12 business questions, with the SQL that produced each answer.</h2>
          <p>Cleaned delivered orders only; refunds attributed to the original order; timestamps in IST. Expand any answer to inspect the exact query.</p>
        </div>
        <div class="answers-list">{cards}</div>
        """
    )


# ----------------------------------------------------------------- method tab
def render_method(analysis: dict[str, Any]) -> None:
    q_rows = "".join(
        f"<tr>"
        f"<td>{esc(r['issue'])}</td>"
        f'<td class="num">{fmt_int(r["rows_affected"])}</td>'
        f'<td>{fmt_int(r["before_count"])} → {fmt_int(r["after_count"])}<br>'
        f'<span style="font-size:10px;color:#8b8f94">{esc(r["unit"])}</span></td>'
        f"<td>{esc(r['fix'])}</td>"
        f"<td>{esc(r['validation'])}</td>"
        f"</tr>"
        for r in analysis["quality"]
    )
    map_rows = "".join(
        f"<tr><td><code>{esc(r['city_raw'])}</code></td><td>{esc(r['city_clean'])}</td>"
        f'<td class="num">{fmt_int(r["raw_rows"])}</td><td class="num">{fmt_int(r["delivered_orders"])}</td></tr>'
        for r in analysis["city_mapping"]
    )
    tz_rows = "".join(
        f'<tr><td>{esc(r["metric"])}</td><td class="num">{fmt_int(r["rows"])}</td></tr>'
        for r in analysis["timezone_impact"]
    )
    render_html(
        f"""
        <div class="section-intro">
          <p class="eyebrow">M1, M2, M7 · Method &amp; judgement</p>
          <h2>Definitions, data-quality trail and the AI audit.</h2>
          <p>Everything is reproducible from the raw extract with <code>python src/pipeline.py</code> then <code>python src/analysis.py</code>.</p>
        </div>

        <article class="card" style="margin-bottom:14px">
          <div class="card-head"><div><p class="card-kicker">Definitions used everywhere</p><h3 class="card-title">One set of rules, applied before any cut</h3></div></div>
          <div class="def-grid">
            <div class="def-card"><h4>Night vs day</h4><p>Night = order placed at <b>00:00:00–03:59:59 IST</b> (hours 0–3). Everything else is day. Band, week and launch are derived after timezone conversion, never before.</p></div>
            <div class="def-card"><h4>Launch &amp; weeks</h4><p>Since launch = <b>28-Sep-2026 00:00 IST</b>. Weeks start Monday: W1 = 3-Aug, W9 = 28-Sep, W16 = 16–22 Nov. All 316,981 delivered rows fall in W1–W16.</p></div>
            <div class="def-card"><h4>Unit of analysis</h4><p>Delivered orders only; duplicates, tests and cancellations excluded. <b>Refunds are not deleted</b>: the negative row is linked to its delivered original and attributed to that order’s city, band, week and group.</p></div>
            <div class="def-card"><h4>GMV, discounts, refunds</h4><p>GMV = gross value of delivered orders. <b>Net GMV = GMV + refund_gmv</b> where refund_gmv is negative. AOV = gross GMV / delivered orders. Refund rate = −refund_gmv / GMV.</p></div>
            <div class="def-card"><h4>Net revenue</h4><p><b>22% × (GMV − discount + refund_gmv) + delivery fee.</b> The 22% goods margin is reversed on refunded GMV; the original delivery fee is retained because the refund rows carry ₹0 fee.</p></div>
            <div class="def-card"><h4>Contribution margin</h4><p><b>Net revenue − hourly rider cost − ₹7 packaging − allocated night-store fixed cost.</b> Night-store cost = 16 stores × 56 nights × ₹2,300 = ₹20,60,800, spread over 29,343 night orders. 0 store-nights were empty.</p></div>
          </div>
          <div class="formula" style="margin-top:14px">
            <b>Net revenue / order</b> = 0.22 × (GMV − discount + refund_gmv) + delivery fee<br>
            <b>Variable contribution</b> = net revenue − rider_cost(hour) − ₹7 packaging<br>
            <b>Fully-loaded contribution</b> = variable contribution − allocated ₹2,300 store-night cost<br>
            <b>Experiment ITT</b> = difference in group mean across all assigned customers (free delivery − control); customer bootstrap preserves within-customer clustering.
          </div>
        </article>

        <article class="card table-card">
          <div class="card-head"><div><p class="card-kicker">M1 · Data-quality trail</p><h3 class="card-title">Every issue, rows affected and the fix</h3></div></div>
          <div class="table-scroll">
            <table class="quality-table">
              <thead><tr><th>Issue</th><th class="num">Rows affected</th><th>Before → after</th><th>Fix</th><th>Validation</th></tr></thead>
              <tbody>{q_rows}</tbody>
            </table>
          </div>
          <p class="readout-note">Reconciliation: 340,249 raw − 3,702 duplicate − 900 tests = 335,647 valid rows = 316,981 delivered + 10,005 refund rows + 8,661 cancelled. Missing delivered_minutes occurs only outside the delivered population; no imputation was used.</p>
        </article>

        <div class="grid-2-html">
          <article class="card table-card" style="margin-bottom:0">
            <div class="card-head"><div><p class="card-kicker">M1 · City map</p><h3 class="card-title">13 raw labels → 4 cities</h3></div></div>
            <div class="table-scroll">
              <table class="quality-table" style="min-width:500px">
                <thead><tr><th>Raw value</th><th>Canonical</th><th class="num">Raw rows</th><th class="num">Delivered rows (all variants)</th></tr></thead>
                <tbody>{map_rows}</tbody>
              </table>
            </div>
            <p class="readout-note">102,359 raw rows carried a non-canonical spelling, case or padding; 20,665 were padded with trailing whitespace. After cleaning, order city agrees with customer, store and rider dimensions for every delivered row.</p>
          </article>
          <article class="card table-card" style="margin-bottom:0">
            <div class="card-head"><div><p class="card-kicker">M1 · Timezone and attribution impact</p><h3 class="card-title">What the naive parse would have broken</h3></div></div>
            <div class="table-scroll">
              <table class="quality-table" style="min-width:440px">
                <thead><tr><th>Impact</th><th class="num">Rows</th></tr></thead>
                <tbody>{tz_rows}</tbody>
              </table>
            </div>
            <p class="readout-note">UTC is +05:30 behind IST. Converting legacy_pos before deriving hour/date prevents 15,602 delivered orders from being placed in the wrong band, 171 from the wrong side of launch and 4,303 refund rows from being attributed to the wrong band. Refund timestamps are always 6 hours after the original order, so refunds use the original order’s time.</p>
          </article>
        </div>

        <article class="card" style="margin-bottom:14px">
          <div class="card-head"><div><p class="card-kicker">M7 · AI judgement</p><h3 class="card-title">Where AI helped, how it was checked, and where it was wrong</h3></div></div>
          <div class="ai-grid">
            <div class="ai-card"><h4>Where AI helped</h4><p>AI profiled 340k raw rows, drafted the reproducible cleaning/cost pipeline, wrote the 12 DuckDB queries, the bootstrap and adjusted regressions, the dashboard and the first draft of this narrative. It accelerated implementation and helped spot the operational story: fixed store-night cost is the swing factor. Every number still comes from code in this repository.</p></div>
            <div class="ai-card"><h4>How I checked it</h4><p>Reconciled the raw-to-delivered waterfall; asserted every duplicate group agrees on all business fields after canonicalisation; checked 10,005/10,005 refunds link to delivered originals and sit exactly 6 hours later; tied fixed-cost allocation to 896 store-nights × ₹2,300; validated city against three dimensions; cross-checked SQL answers with pandas; compared bootstrap estimates with adjusted regressions and weekly sums; then exercised the filters and drill-downs interactively.</p></div>
            <div class="ai-card wrong"><h4>One place it was wrong</h4><p>The first placebo bootstrap compared all day orders, including pre-launch weeks, instead of only post-launch day orders. It reported 6.84 day orders per assigned user and 94.7% day conversion — mathematically inconsistent with the 20,902-user arm and the headline day table. I caught it by reconciling against the group table, added the <code>since_launch</code> filter to both arms of the bootstrap, and reran every output. Correct values: 3.42 vs 3.45 day orders per user and 86.5% day conversion. An earlier city audit also missed whitespace and falsely showed 21,532 mismatches; after trimming, the mismatch count is zero.</p></div>
          </div>
        </article>

        <article class="card">
          <div class="card-head"><div><p class="card-kicker">Reproduce &amp; inspect</p><h3 class="card-title">From raw files to every number on this page</h3></div></div>
          <div class="formula">python -m pip install -r requirements.txt<br>python src/pipeline.py&nbsp;&nbsp;&nbsp;# clean + audit + cost + experiments<br>python src/analysis.py&nbsp;&nbsp;&nbsp;# 12 SQL answers + bootstrap + novelty<br>python src/export_dashboard.py # dashboard data<br>streamlit run streamlit_app.py # launch Streamlit app</div>
          <div class="repo-links">
            <a href="{esc(REPO_URL)}" target="_blank" rel="noopener">GitHub repository ↗</a>
            <a href="{esc(SQL_URL)}" target="_blank" rel="noopener">SQL queries ↗</a>
            <a href="{esc(REPORT_URL)}" target="_blank" rel="noopener">Full report PDF</a>
            <a href="{esc(MEMO_URL)}" target="_blank" rel="noopener">One-page CFO memo</a>
          </div>
          <p class="card-note">Caveats: this is one 16-week extract and the experiment covers 8 weeks; the night launch has no pre-period night baseline, so we cannot run a night difference-in-differences. Fixed store cost is allocated per store-night order count, not causal per order. The margin excludes corporate overhead, payment fees and any delivery-cost externality not in the supplied cost sheet. The recommendation is to stop the blanket waiver pending a targeted, capped design with a contribution guardrail.</p>
        </article>
        """
    )
    if REPORT_PDF_PATH.exists() or MEMO_PDF_PATH.exists():
        d1, d2, _ = st.columns([1.2, 1.2, 5.0])
        if REPORT_PDF_PATH.exists():
            with d1:
                st.download_button(
                    "Download full report PDF",
                    data=lambda: REPORT_PDF_PATH.read_bytes(),
                    file_name=REPORT_PDF_PATH.name,
                    mime="application/pdf",
                    key="dl_report_pdf",
                )
        if MEMO_PDF_PATH.exists():
            with d2:
                st.download_button(
                    "Download CFO memo PDF",
                    data=lambda: MEMO_PDF_PATH.read_bytes(),
                    file_name=MEMO_PDF_PATH.name,
                    mime="application/pdf",
                    key="dl_memo_pdf",
                )


def render_footer() -> None:
    render_html(
        """
        <footer class="page-footer">
          <p><strong>Zippto Night Owl</strong> · analysis window 3 Aug–22 Nov 2026 · amounts in INR.</p>
          <p>Cleaned delivered rows: 316,981 · 12 executable queries · 5,000-replicate customer bootstrap · Streamlit Python dashboard.</p>
        </footer>
        """
    )


# ----------------------------------------------------------------------- main
def main() -> None:
    init_state()
    inject_css()
    render_header()

    try:
        analysis = load_analysis()
        orders_df = load_orders()
    except Exception as exc:
        render_html(
            f"""
            <div class="card" style="max-width:680px;margin:10vh auto;padding:36px">
              <h1 style="font-family:Georgia,serif;margin-top:0;color:#102a43">Could not load the dashboard data</h1>
              <p>{esc(exc)}</p>
              <p>Ensure <code>dashboard/data/analysis.json</code> and <code>dashboard/data/orders.csv</code> are present alongside <code>streamlit_app.py</code>.</p>
            </div>
            """
        )
        return

    render_hero()
    active_tab = render_tabs()

    if active_tab == "overview":
        render_overview(orders_df, analysis)
    elif active_tab == "experiment":
        render_experiment(analysis)
    elif active_tab == "answers":
        render_answers(analysis)
    elif active_tab == "method":
        render_method(analysis)

    render_footer()


if __name__ == "__main__":
    main()
